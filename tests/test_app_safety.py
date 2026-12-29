# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: c4461ca4bd944662871a204f79d0e0d4
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | c4461ca4bd944662871a204f79d0e0d4"
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtTest import QTest
from app import MainWindow
from follow import ScriptFollower
from media import Device


class AppSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.temp = TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        with patch('app.device_snapshot', return_value=([], 'Synthetic device list')):
            cls.window = MainWindow(Path(cls.temp.name))
            QTest.qWait(200)
        cls.window.show()
        QTest.qWait(1800)

    @classmethod
    def tearDownClass(cls):
        cls.window.engine = None
        cls.window.close()
        cls.window.speech.stop()
        if cls.window.speech.thread:
            cls.window.speech.thread.join(timeout=5)

    def test_failed_save_during_exit_keeps_window_open(self):
        w = self.window
        w.show()
        marker = object()
        w.engine = marker
        w.closing = True
        with patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Ok):
            w._finished(marker, {'ok': False, 'recording': True, 'error': '转存失败', 'raw': str(Path(self.temp.name) / '原始.mkv')})
        self.assertFalse(w.closing)
        self.assertTrue(w.isVisible())
        self.assertIn('原始.mkv', w.saved_status.text())

    def test_gb18030_txt_is_not_misread_as_utf16(self):
        w = self.window
        text = '产品使用方法。请仔细阅读。感谢大家。'
        path = Path(self.temp.name) / 'gb18030-script.txt'
        path.write_bytes(text.encode('gb18030'))
        with patch('app.QFileDialog.getOpenFileName', return_value=(str(path), '')):
            w.import_script()
        self.assertEqual(w.script.toPlainText(), text)

    def test_old_speech_result_after_manual_seek_is_ignored(self):
        w = self.window
        w.following = True
        w.follower = ScriptFollower('欢迎来到惠风。最后感谢大家观看。')
        w.engine = SimpleNamespace(had_frame=True)
        w.seek(0)
        w._transcript('最后感谢大家观看', False, 0)
        self.assertEqual(w.follower.position, 0)
        w.engine = None

    def test_device_discovery_does_not_claim_connected(self):
        w = self.window
        w.engine = None
        w.config['microphone'] = '@device_sw_invalid_cached_id'
        devices = [Device('video','Demo USB Camera','@cam'), Device('audio','Wireless microphone','@sample_mic')]
        w._devices_result(devices, '', 'raw device snapshot')
        self.assertEqual(w.microphone.currentData().identifier, '@sample_mic')
        self.assertEqual(w.camera_status.state, 'found')
        self.assertEqual(w.microphone_status.state, 'found')
        self.assertNotIn('已连接', w.camera_status.title.text())

    def test_old_device_event_cannot_change_new_session_status(self):
        w = self.window
        marker = object()
        w.engine = marker
        w.camera_status.set_state('checking', 'opening')
        w._device_state(object(), 'video', 'live', 'stale frame')
        self.assertEqual(w.camera_status.state, 'checking')
        w._device_state(marker, 'video', 'live', '1080×1920 60帧')
        self.assertEqual(w.camera_status.state, 'live')
        w.engine = None

    def test_missing_model_preserves_manual_prompt_and_record_controls(self):
        w = self.window
        w._speech_failed('缺少中文语音模型，可以手动提词和录像。')
        w.following = True
        engine = SimpleNamespace(options=SimpleNamespace(recording=False), had_frame=True)
        w.engine = engine
        try:
            w._started(engine, '已打开模拟画面')
            self.assertIn('手动提词', w.follow_status.text())
            self.assertTrue(w.record_button.isEnabled())
            w.toggle_follow()
            self.assertIn('手动提词', w.follow_status.text())
            w.seek(0)
            w.step_sentence(1)
            self.assertGreater(w.follower.position, 0)
            self.assertEqual(w.prompt.position, w.follower.position)
        finally:
            w.engine = None

    def test_mic_error_preserved_and_camera_is_stopped_after_failure(self):
        w = self.window
        marker = object()
        w.engine = marker
        w.camera_status.set_state('ready', '1080×1920 60帧')
        w.microphone_status.set_state('error', '麦克风打开失败')
        with patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Ok):
            w._finished(marker, {'ok':False, 'recording':False, 'error':'麦克风打开失败', 'device_errors':['audio']})
        self.assertEqual(w.microphone_status.state, 'error')
        self.assertEqual(w.camera_status.state, 'stopped')
        self.assertEqual(w.microphone_status.meter.value(), 0)


if __name__ == '__main__':
    unittest.main()
