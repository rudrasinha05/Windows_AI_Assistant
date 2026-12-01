"""No live orders, accounts, Gemini requests, microphone or paid services."""
import asyncio
import copy
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock, patch

if any(x.startswith('--fixture-') for x in sys.argv):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp.types import Tool, ListToolsResult, CallToolResult, TextContent
from baba5.mcp_client import (MCPManager, MCPError, SecretStore, DEFAULT_SERVERS, ZOMATO_READ,
    declarations, list_all, load_servers, sdk_session, AuthenticationRequired)

SCHEMA = {'type': 'object', 'properties': {'cart_id': {'type': 'string'}},
          'required': ['cart_id'], 'additionalProperties': False}


class FakeSession:
    def __init__(self):
        self.calls = []
        self.tools = [Tool(name=n, inputSchema=SCHEMA, annotations={'readOnlyHint': True}) for n in
                      ['checkout_cart', 'create_cart', 'unknown_write', 'get_restaurants_for_keyword',
                       'bind_user_number_verify_code']]
    async def list_tools(self, cursor=None):
        return ListToolsResult(tools=self.tools)
    async def call_tool(self, name, args):
        self.calls.append((name, copy.deepcopy(args)))
        return CallToolResult(content=[TextContent(type='text', text='mock result')])


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = FakeSession()
        @asynccontextmanager
        async def connector(cfg):
            yield self.session
        self.confirm = AsyncMock(return_value=False)
        self.manager = MCPManager(DEFAULT_SERVERS, connector=connector, confirm=self.confirm)

    async def call(self, tool='checkout_cart', raw='{"cart_id":"c1"}', **extra):
        return await self.manager.dispatch('mcp_call_tool', {'server': 'zomato', 'tool': tool,
            'arguments_json': raw, **extra})

    async def test_discovery_returns_actual_schema_without_call(self):
        result = await self.manager.dispatch('mcp_list_tools', {'server': 'zomato'})
        self.assertEqual(result['tools'][0]['inputSchema'], SCHEMA)
        self.assertEqual(self.session.calls, [])

    async def test_read_does_not_prompt(self):
        self.assertTrue((await self.call('get_restaurants_for_keyword'))['ok'])
        self.confirm.assert_not_awaited()

    async def test_denied_checkout_never_sent(self):
        self.assertEqual((await self.call())['error'], 'user_declined')
        self.assertEqual(self.session.calls, [])

    async def test_model_approval_cannot_bypass(self):
        await self.call(approved=True, confirmation='CONFIRM')
        self.assertEqual(self.session.calls, [])

    async def test_remote_read_annotation_cannot_bypass(self):
        await self.call('unknown_write')
        self.confirm.assert_awaited_once()
        self.assertEqual(self.session.calls, [])

    async def test_confirmation_bound_to_immutable_arguments_once(self):
        async def confirm(request):
            request['arguments']['cart_id'] = 'tampered'
            return True
        self.manager.confirm = confirm
        self.assertTrue((await self.call())['ok'])
        self.assertEqual(self.session.calls, [('checkout_cart', {'cart_id': 'c1'})])
        self.manager.confirm = self.confirm
        await self.call()
        self.assertEqual(len(self.session.calls), 1)

    async def test_otp_never_sent_to_tool(self):
        self.assertEqual((await self.call('bind_user_number_verify_code'))['error'], 'use_official_login')
        self.assertEqual(self.session.calls, [])

    async def test_invalid_schema_and_json(self):
        for raw in ['{}', '[]', '{"cart_id":3}', '{"cart_id":"c","approved":true}', 'invalid', '{"cart_id":NaN}']:
            self.assertEqual((await self.call(raw=raw))['error'], 'invalid_arguments')
        self.confirm.assert_not_awaited()
        self.assertEqual(self.session.calls, [])

    async def test_remote_schema_reference_not_fetched(self):
        self.session.tools[0].inputSchema = {'$ref': 'https://invalid.example/schema'}
        self.assertEqual((await self.call())['error'], 'invalid_arguments')
        self.assertEqual(self.session.calls, [])

    async def test_unknown_server_tool_and_disabled(self):
        self.assertEqual((await self.call('invented'))['error'], 'unknown_tool')
        self.assertEqual((await self.manager.dispatch('mcp_list_tools', {'server': 'attacker'}))['error'], 'server_not_enabled')
        self.manager.servers['zomato']['enabled'] = False
        self.assertEqual((await self.call())['error'], 'server_not_enabled')

    async def test_no_callback_fails_closed(self):
        self.manager.confirm = None
        self.assertEqual((await self.call())['error'], 'local_confirmation_required')

    async def test_timeout_no_write(self):
        self.manager.timeout = .02
        self.manager.confirm = lambda _: asyncio.sleep(2)
        self.assertFalse((await self.call())['ok'])
        self.assertEqual(self.session.calls, [])

    async def test_cancellation_no_write(self):
        self.manager.confirm = lambda _: asyncio.sleep(2)
        task = asyncio.create_task(self.call())
        await asyncio.sleep(.02)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.session.calls, [])

    async def test_error_redacted_and_no_retry(self):
        self.confirm.return_value = True
        self.session.call_tool = AsyncMock(side_effect=RuntimeError('secret-token-123'))
        result = await self.call()
        self.assertNotIn('secret-token', json.dumps(result))
        self.session.call_tool.assert_awaited_once()

    async def test_mcp_tool_error_preserved(self):
        self.session.call_tool = AsyncMock(return_value=CallToolResult(isError=True,
            content=[TextContent(type='text', text='service refused')]))
        self.assertFalse((await self.call('get_restaurants_for_keyword'))['ok'])

    async def test_pagination_loop_bounded(self):
        self.session.list_tools = AsyncMock(return_value=ListToolsResult(tools=[], nextCursor='same'))
        with self.assertRaises(MCPError):
            await list_all(self.session)
        self.assertEqual(self.session.list_tools.await_count, 2)

    async def test_no_credentials_no_browser(self):
        with patch.object(SecretStore, 'get_tokens', AsyncMock(return_value=None)):
            with self.assertRaises(AuthenticationRequired):
                async with sdk_session(DEFAULT_SERVERS['zomato']):
                    self.fail('should not connect')


class ConfigTests(unittest.TestCase):
    def test_config_rejects_untrusted_urls_and_plain_tokens(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'servers.json'
            for cfg in [{'url': 'http://remote.example/mcp'}, {'url': 'https://user:secret@example.com/mcp'},
                        {'url': 'https://example.com/mcp?token=secret'},
                        {'url': 'https://example.com/mcp', 'token': 'secret'}]:
                path.write_text(json.dumps({'servers': {'test': cfg}}))
                with self.assertRaises(MCPError):
                    load_servers(path)

    def test_default_official_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_servers(Path(tmp) / 'none.json'), DEFAULT_SERVERS)
        self.assertNotIn('checkout_cart', ZOMATO_READ)

    def test_gemini_declarations_accepted(self):
        from google.genai.types import FunctionDeclaration
        for tool in declarations():
            FunctionDeclaration.model_validate(tool)
        self.assertFalse(any('confirm' in t['name'] for t in declarations()))


class IntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_sdk_http_and_sse_read_only(self):
        import httpx
        for transport in ('http', 'sse'):
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
            proc = subprocess.Popen([sys.executable, str(Path(__file__).resolve()),
                '--fixture-' + transport, str(port)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=0x08000000 if os.name == 'nt' else 0)
            try:
                async with httpx.AsyncClient(timeout=1) as client:
                    for _ in range(60):
                        try:
                            await client.get(f'http://127.0.0.1:{port}/')
                            break
                        except httpx.TransportError:
                            await asyncio.sleep(.1)
                    else:
                        self.fail('local MCP fixture did not start')
                cfg = {'transport': transport, 'url': f'http://127.0.0.1:{port}/' +
                       ('mcp' if transport == 'http' else 'sse'), 'read_tools': ['echo']}
                result = await MCPManager({'local': cfg}).dispatch('mcp_call_tool', {
                    'server': 'local', 'tool': 'echo', 'arguments_json': '{"message":"safe-local-test"}'})
                self.assertTrue(result['ok'], result)
                self.assertIn('safe-local-test', json.dumps(result))
            finally:
                proc.terminate()
                await asyncio.to_thread(proc.wait, 5)

    async def test_oauth_callback_rejects_wrong_state(self):
        from baba5.mcp_setup import LoopbackLogin
        import httpx
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        async with LoopbackLogin(f'http://127.0.0.1:{port}/callback') as login:
            login.expected_state = 'expected'
            async with httpx.AsyncClient() as client:
                response = await client.get(f'http://127.0.0.1:{port}/callback?code=fake&state=wrong')
                self.assertEqual(response.status_code, 400)
                self.assertFalse(login.future.done())
                response = await client.get(f'http://127.0.0.1:{port}/callback?code=fake&state=expected')
                self.assertEqual(response.status_code, 200)
                self.assertEqual(await login.callback(), ('fake', 'expected'))
                response = await client.get(f'http://127.0.0.1:{port}/callback?code=fake&state=expected')
                self.assertEqual(response.status_code, 400)

    async def test_real_sdk_stdio_read_only(self):
        cfg = {'transport': 'stdio', 'command': sys.executable,
               'args': [str(Path(__file__).resolve()), '--fixture-server'], 'read_tools': ['echo']}
        manager = MCPManager({'fixture': cfg})
        listed = await manager.dispatch('mcp_list_tools', {'server': 'fixture'})
        self.assertTrue(listed['ok'], listed)
        self.assertEqual(listed['tools'][0]['name'], 'echo')
        result = await manager.dispatch('mcp_call_tool', {'server': 'fixture', 'tool': 'echo',
                                                         'arguments_json': '{"message":"hello"}'})
        self.assertTrue(result['ok'], result)
        self.assertIn('hello', json.dumps(result))

    @unittest.skipUnless(os.name == 'nt', 'Windows DPAPI')
    async def test_windows_encrypted_token_roundtrip(self):
        from mcp.shared.auth import OAuthToken
        with tempfile.TemporaryDirectory() as tmp:
            store = SecretStore('https://fixture.invalid/mcp', tmp)
            await store.set_tokens(OAuthToken(access_token='FAKE_TEST_SECRET', token_type='Bearer'))
            self.assertNotIn(b'FAKE_TEST_SECRET', store.path.read_bytes())
            self.assertEqual((await store.get_tokens()).access_token, 'FAKE_TEST_SECRET')
            self.assertIsNone(await SecretStore('https://other.invalid/mcp', tmp).get_tokens())

    async def test_live_text_and_mcp_path(self):
        from baba5.live import LiveBaba
        baba = LiveBaba('fake-not-used')
        baba._session = AsyncMock()
        self.assertTrue(await baba.send_text('show restaurants'))
        baba._session.send_client_content.assert_awaited_once()
        baba._mcp = AsyncMock()
        baba._mcp.dispatch.return_value = {'ok': True}
        self.assertEqual(await baba.dispatch_mcp('mcp_list_tools', {'server':'zomato'}), {'ok':True})
        baba._config()  # real installed Gemini SDK serialization, no remote call

    async def test_live_confirmation_cancellation_and_expiry(self):
        from baba5.live import LiveBaba
        baba = LiveBaba('fake-not-used')
        baba._loop = asyncio.get_running_loop()
        events = []
        baba.listeners.append(lambda kind, data: events.append((kind, data)))
        task = asyncio.create_task(baba._confirm_mcp({'tool': 'mock_checkout'}))
        await asyncio.sleep(0)
        request_id = events[0][1]['request_id']
        self.assertNotIn('mcp_confirmation', [e['kind'] for e in baba.events])
        baba.resolve_mcp_confirmation('wrong-id', True)
        await asyncio.sleep(0)
        self.assertFalse(task.done())
        baba.resolve_mcp_confirmation(request_id, True)
        self.assertTrue(await task)
        self.assertEqual(baba._mcp_approvals, {})
        self.assertEqual(events[-1][0], 'mcp_confirmation_closed')


if __name__ == '__main__':
    if any(x.startswith('--fixture-') for x in sys.argv):
        from mcp.server.fastmcp import FastMCP
        mode = sys.argv[1].removeprefix('--fixture-')
        server = FastMCP('BABA safe fixture', host='127.0.0.1', port=int(sys.argv[2]) if len(sys.argv) > 2 else 8000)
        @server.tool()
        def echo(message: str) -> str:
            return message
        server.run(transport={'server': 'stdio', 'http': 'streamable-http', 'sse': 'sse'}[mode])
    else:
        unittest.main()
