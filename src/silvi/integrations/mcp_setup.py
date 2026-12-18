"""Local-only MCP setup: python -m baba5.mcp_setup [status|login|tools|logout] zomato."""
from __future__ import annotations
import argparse
import asyncio
import json
import logging
import webbrowser
from urllib.parse import parse_qs, urlsplit

from silvi.integrations.mcp_client import (MCPError, SecretStore, load_servers, sdk_session, list_all, REDIRECT_URI)


class LoopbackLogin:
    def __init__(self, uri):
        self.uri = urlsplit(uri)
        if self.uri.scheme != 'http' or self.uri.hostname != '127.0.0.1' or not self.uri.port or self.uri.query:
            raise MCPError('Use an approved http://127.0.0.1:PORT/callback redirect')
        self.future = None
        self.expected_state = None

    async def __aenter__(self):
        self.future = asyncio.get_running_loop().create_future()
        self.server = await asyncio.start_server(self.handle, '127.0.0.1', self.uri.port, limit=8192)
        return self

    async def __aexit__(self, *_):
        self.server.close()
        await self.server.wait_closed()
        if not self.future.done():
            self.future.cancel()

    async def redirect(self, url):
        parsed = urlsplit(url)
        if parsed.scheme != 'https':
            raise MCPError('OAuth authorization requires HTTPS')
        self.expected_state = parse_qs(parsed.query).get('state', [None])[0]
        if not self.expected_state:
            raise MCPError('OAuth state missing')
        print('Complete sign-in in your browser. Never paste your OTP/token into SILVI chat.')
        if not await asyncio.to_thread(webbrowser.open, url):
            raise MCPError('Could not open browser')

    async def handle(self, reader, writer):
        ok = False
        try:
            header = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 5)
            method, target, _ = header.split(b'\r\n', 1)[0].decode('ascii').split(' ', 2)
            parsed = urlsplit(target)
            params = parse_qs(parsed.query)
            code, state = params.get('code', [''])[0], params.get('state', [''])[0]
            ok = bool(method == 'GET' and parsed.path == self.uri.path and code and state
                      and state == self.expected_state and not self.future.done())
            if ok:
                self.future.set_result((code, state))
        except Exception:
            pass
        message = b'Login received. You can close this window.' if ok else b'Invalid or expired login callback.'
        writer.write(b'HTTP/1.1 ' + (b'200 OK' if ok else b'400 Bad Request') +
                     b'\r\nContent-Type: text/plain\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n' + message)
        try:
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async def callback(self):
        return await asyncio.wait_for(asyncio.shield(self.future), 300)


async def run(command, name):
    cfg = load_servers()[name]
    if not cfg.get('enabled', True):
        raise MCPError('Server is disabled')
    if command == 'status':
        print(json.dumps({'server': name, 'transport': cfg.get('transport', 'http'),
                          'credential_saved': SecretStore(cfg.get('url', name)).path.exists()}))
    elif command == 'logout':
        SecretStore(cfg.get('url', name)).path.unlink(missing_ok=True)
        print('Local credentials removed. Revoke access in the service too if needed.')
    elif command == 'login':
        if cfg.get('auth') != 'oauth':
            raise MCPError('This server does not use OAuth')
        async with LoopbackLogin(cfg.get('redirect_uri', REDIRECT_URI)) as login:
            async with asyncio.timeout(360):
                async with sdk_session(cfg, interactive=login) as session:
                    tools = await list_all(session)
                    print(f'Authenticated; {len(tools)} actual tool schemas discovered. No tool was executed.')
    else:
        async with asyncio.timeout(45):
            async with sdk_session(cfg) as session:
                tools = await list_all(session)
                print(json.dumps([{'name': t.name, 'inputSchema': t.inputSchema} for t in tools.values()], indent=2))


def main():
    # SDK debug/HTTP logs can contain OAuth callback query strings.
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['status', 'login', 'tools', 'logout'])
    parser.add_argument('server', nargs='?', default='zomato')
    args = parser.parse_args()
    try:
        asyncio.run(run(args.command, args.server))
    except (Exception, KeyboardInterrupt):
        print('MCP setup did not complete. Check connectivity, approved client/redirect access, and local config. '
              'No tool was executed. See MCP_SETUP.md.')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
