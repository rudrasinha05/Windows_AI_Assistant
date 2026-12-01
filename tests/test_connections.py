import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import asyncio
import copy
import json
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch, AsyncMock
from PySide6.QtWidgets import QApplication, QLabel, QPushButton
from baba5.connections import ConnectionsPage, mcp_status, set_enabled, disconnect, probe
from baba5.mcp_client import DEFAULT_SERVERS, SecretStore, MCPManager


class ConnectionTests(unittest.TestCase):
    def test_credentials_are_not_verified_connection(self):
        cfg=DEFAULT_SERVERS['zomato']
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(mcp_status('zomato',cfg,secret_folder=tmp)[0],'Login required')
            SecretStore(cfg['url'],tmp).path.write_bytes(b'not-a-real-token')
            self.assertEqual(mcp_status('zomato',cfg,secret_folder=tmp)[0],'Not verified')

    def test_disabled_and_stale_status(self):
        cfg=copy.deepcopy(DEFAULT_SERVERS['zomato'])
        checked={'config':dict(cfg),'time':time.monotonic(),'status':'Connected','detail':'verified'}
        self.assertEqual(mcp_status('zomato',cfg,checked)[0],'Connected')
        cfg['enabled']=False
        self.assertEqual(mcp_status('zomato',cfg,checked)[0],'Disabled')
        cfg['enabled']=True
        checked['time']-=121
        self.assertNotEqual(mcp_status('zomato',cfg,checked)[0],'Connected')

    def test_toggle_preserves_other_servers_disconnect_removes_only_own_secret(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'servers.json'
            servers=copy.deepcopy(DEFAULT_SERVERS)
            servers['other']={'url':'https://example.com/mcp','enabled':True}
            p.write_text(json.dumps({'servers':servers}))
            own=SecretStore(servers['zomato']['url'],tmp).path
            other=SecretStore(servers['other']['url'],tmp).path
            own.write_bytes(b'fake'); other.write_bytes(b'keep')
            set_enabled('zomato',False,p)
            self.assertTrue(json.loads(p.read_text())['servers']['other']['enabled'])
            set_enabled('zomato',True,p)
            disconnect('zomato',p,tmp)
            self.assertFalse(own.exists())
            self.assertTrue(other.exists())
            self.assertFalse(json.loads(p.read_text())['servers']['zomato']['enabled'])

    def test_bad_config_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'config.json'; p.write_text('broken')
            with self.assertRaises(Exception):
                set_enabled('zomato',False,p)
            self.assertEqual(p.read_text(),'broken')


class AsyncConnectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_probe_discovers_only(self):
        with patch('baba5.connections.MCPManager') as manager:
            manager.return_value.dispatch=AsyncMock(return_value={'ok':True,'tools':[{'name':'read'}]})
            status,_,names=await probe('zomato',DEFAULT_SERVERS['zomato'])
            self.assertEqual(status,'Connected'); self.assertEqual(names,['read'])
            manager.return_value.dispatch.assert_awaited_once_with('mcp_list_tools',{'server':'zomato'})

    async def test_live_cancels_only_selected_server(self):
        from baba5.live import LiveBaba
        baba=LiveBaba('unused')
        baba._mcp=SimpleNamespace(dispatch=AsyncMock(side_effect=lambda *_: None))
        async def slow(*_):
            await asyncio.sleep(10)
        baba._mcp.dispatch=slow
        task=asyncio.create_task(baba.dispatch_mcp('mcp_call_tool',{'server':'zomato'}))
        await asyncio.sleep(0)
        await baba.cancel_mcp('other')
        self.assertFalse(task.done())
        await baba.cancel_mcp('zomato')
        self.assertTrue(task.cancelled()); self.assertEqual(baba._mcp_tasks,{})

    async def test_disable_blocks_loaded_manager(self):
        cfg=copy.deepcopy(DEFAULT_SERVERS)
        with patch('baba5.mcp_client.load_servers',return_value=cfg):
            manager=MCPManager()
        cfg['zomato']['enabled']=False
        with patch('baba5.mcp_client.load_servers',return_value=cfg):
            result=await manager.dispatch('mcp_list_tools',{'server':'zomato'})
        self.assertEqual(result['error'],'server_not_enabled')


class ConnectionUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def test_filters_truthful_status_and_controls(self):
        with patch('baba5.connections.load_servers',return_value=copy.deepcopy(DEFAULT_SERVERS)), \
             patch('baba5.connections.shutil.which',return_value='fixture'), \
             patch('baba5.live.find_hermes',return_value='fixture'):
            w=ConnectionsPage(SimpleNamespace(status={'connected':False}))
            w.filter.setCurrentText('MCPs')
            texts=[x.text() for x in w.findChildren(QLabel) if not x.parent().isHidden()]
            # Inspect current cards (old cards await deferred deletion).
            current=w.cards.itemAt(0).widget()
            texts=[x.text() for x in current.findChildren(QLabel)]
            self.assertIn('Zomato',texts)
            self.assertFalse(any('MCP  ·  Connected'==x for x in texts))
            buttons=[x.text() for x in current.findChildren(QPushButton)]
            self.assertIn('Test connection',buttons); self.assertIn('Disconnect',buttons)
            w.filter.setCurrentText('Plugins')
            self.assertIn('No BABA plugin loader',w.cards.itemAt(0).widget().text())
            w.timer.stop(); w.deleteLater()


if __name__=='__main__': unittest.main()
