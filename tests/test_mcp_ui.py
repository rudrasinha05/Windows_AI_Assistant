"""Offscreen desktop confirmation/text routing, without starting voice or agents."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QWidget
from baba5.desktop import App
from baba5.dashboard import Dashboard


class DesktopMCPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.baba = SimpleNamespace(resolve_mcp_confirmation=Mock())
        self.state = SimpleNamespace(engine=SimpleNamespace(baba=self.baba), dashboard=None)

    def prompt(self):
        App.on_event(self.state, 'mcp_confirmation', {'request_id':'test-id',
            'request':{'server':'fixture', 'tool':'mock_checkout', 'arguments':{'cart_id':'<b>untrusted</b>'}}})
        return self.state._mcp_dialogs['test-id']

    def test_empty_confirmation_denied(self):
        dialog = self.prompt()
        dialog.accept()
        self.baba.resolve_mcp_confirmation.assert_called_once_with('test-id', False)

    def test_exact_confirmation_and_plain_text(self):
        dialog = self.prompt()
        self.assertTrue(all(x.textFormat() == Qt.TextFormat.PlainText for x in dialog.findChildren(QLabel)))
        dialog.setTextValue('CONFIRM')
        dialog.accept()
        self.baba.resolve_mcp_confirmation.assert_called_once_with('test-id', True)

    def test_expired_confirmation_closes(self):
        self.prompt()
        App.on_event(self.state, 'mcp_confirmation_closed', {'request_id':'test-id'})
        self.assertEqual(self.state._mcp_dialogs, {})
        self.baba.resolve_mcp_confirmation.assert_called_once_with('test-id', False)

    def test_conversation_routes_text_separately_from_hermes(self):
        dashboard = Dashboard.__new__(Dashboard)
        QWidget.__init__(dashboard)
        page = dashboard._conversation()
        text, jobs = [], []
        dashboard.submit_text.connect(text.append)
        dashboard.submit_job.connect(lambda *args: jobs.append(args))
        dashboard.chat_input.setText('Zomato restaurants dikhao')
        dashboard.chat_input.returnPressed.emit()
        self.assertEqual(text, ['Zomato restaurants dikhao'])
        self.assertEqual(jobs, [])
        self.assertEqual(dashboard.chat_input.text(), '')
        page.deleteLater()
        dashboard.deleteLater()


if __name__ == '__main__':
    unittest.main()
