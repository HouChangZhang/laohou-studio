# SPDX-License-Identifier: GPL-3.0-only
"""Hot-plug discovery uses simulated Windows messages and device snapshots."""
# HFET | WarmU.World | source-fingerprint: 48bdc048c7484875a8d62c926bd2205a
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 48bdc048c7484875a8d62c926bd2205a"
import ctypes
from ctypes import wintypes
import json
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PySide6.QtCore import QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMainWindow, QMessageBox
from app import MainWindow
from media import Device


class DeviceDiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.qt.setQuitOnLastWindowClosed(False)

    def spin(self, milliseconds):
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self.qt.exit(0))
        timer.start(milliseconds)
        self.qt.exec()

    def until(self, predicate, timeout=2500):
        check, deadline = QTimer(), QTimer()
        check.timeout.connect(lambda: self.qt.exit(0) if predicate() else None)
        deadline.setSingleShot(True)
        deadline.timeout.connect(lambda: self.qt.exit(0))
        check.start(10)
        deadline.start(timeout)
        self.qt.exec()
        check.stop()
        deadline.stop()
        self.assertTrue(predicate(), 'Device discovery did not reach the requested state')

    def snapshot(self):
        self.calls += 1
        self.inflight += 1
        self.max_inflight = max(self.max_inflight, self.inflight)
        devices = list(self.devices)
        self.entered.set()
        try:
            if self.gate is not None:
                self.gate.wait(4)
            return devices, 'simulated DirectShow inventory'
        finally:
            self.inflight -= 1

    def setUp(self):
        self.devices = [Device('video', 'USB Camera', 'usb-camera'),
                        Device('video', 'Unknown Brand Capture Card', 'capture-card'),
                        Device('audio', 'Built-in Microphone', 'built-in-mic'),
                        Device('audio', 'USB Audio', 'usb-mic')]
        self.calls = self.inflight = self.max_inflight = 0
        self.gate = None
        self.entered = threading.Event()
        self.patches = [patch('app.device_snapshot', new=self.snapshot),
                        patch('app.SpeechWorker.start'),
                        patch('app.CaptureEngine.start'),
                        patch.object(MainWindow, '_load_settings', new=lambda self: {})]
        for replacement in self.patches:
            replacement.start()
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.window = MainWindow(Path(self.temp.name))
        self.window.show()
        self.window.ui_timer.stop()
        self.until(lambda: self.window.refresh_button.isEnabled())

    def tearDown(self):
        if self.gate:
            self.gate.set()
        self.window.engine = None
        self.window.close()
        self.until(lambda: self.inflight == 0)
        for replacement in reversed(self.patches):
            replacement.stop()

    def notify(self):
        self.assertTrue(hasattr(self.window, '_notify_device_change'),
                        'Device changes need a deferred refresh handler')
        self.window._notify_device_change()

    def test_unknown_brands_are_listed_without_opening_any_capture(self):
        w = self.window
        self.assertEqual([w.camera.itemData(i).identifier for i in range(w.camera.count())],
                         ['usb-camera', 'capture-card'])
        self.assertEqual([w.microphone.itemData(i).identifier for i in range(w.microphone.count())],
                         ['built-in-mic', 'usb-mic'])
        self.assertIsNone(w.engine)
        w.refresh_devices()
        self.until(lambda: w.refresh_button.isEnabled())
        self.assertIsNone(w.engine)
        self.assertFalse(self.patches[2].target.start.called)

    def test_refresh_and_save_keep_current_choices_when_devices_are_added_or_removed(self):
        w = self.window
        w.config.update(camera='usb-camera', microphone='built-in-mic')
        w.camera.setCurrentIndex(1)
        w.microphone.setCurrentIndex(1)
        self.devices = [Device('video', 'New Camera', 'new-camera'), *reversed(self.devices)]
        w.refresh_devices()
        self.until(lambda: w.refresh_button.isEnabled())
        self.assertEqual(w.camera.currentData().identifier, 'capture-card')
        self.assertEqual(w.microphone.currentData().identifier, 'usb-mic')
        self.devices = [device for device in self.devices if device.identifier != 'usb-camera']
        w.refresh_devices()
        self.until(lambda: w.refresh_button.isEnabled())
        self.assertEqual(w.camera.currentData().identifier, 'capture-card')
        w._save_settings()
        saved = json.loads((w.data_root / 'settings.json').read_text(encoding='utf-8'))
        self.assertEqual((saved['camera'], saved['microphone']), ('capture-card', 'usb-mic'))

    def test_disconnected_devices_do_not_erase_saved_preferences(self):
        w = self.window
        w.camera.setCurrentIndex(1)
        w.microphone.setCurrentIndex(1)
        w._save_settings()
        self.devices = []
        w.refresh_devices()
        self.until(lambda: w.refresh_button.isEnabled())
        w._save_settings()
        saved = json.loads((w.data_root / 'settings.json').read_text(encoding='utf-8'))
        self.assertEqual((saved['camera'], saved['microphone']), ('capture-card', 'usb-mic'))

    def test_replug_restores_explicit_device_unless_user_chooses_a_replacement(self):
        w = self.window
        w.camera.setCurrentIndex(1)
        w.microphone.setCurrentIndex(1)
        original = list(self.devices)
        self.devices = [device for device in original if device.identifier not in ('capture-card', 'usb-mic')]
        w.refresh_devices()
        self.until(lambda: w.refresh_button.isEnabled())
        self.assertEqual(w.camera.currentData().identifier, 'usb-camera')
        w._save_settings()
        saved = json.loads((w.data_root / 'settings.json').read_text(encoding='utf-8'))
        self.assertEqual((saved['camera'], saved['microphone']), ('capture-card', 'usb-mic'),
                         'Automatic fallback must not replace the explicit preference')
        self.devices = original
        w.refresh_devices()
        self.until(lambda: w.refresh_button.isEnabled())
        self.assertEqual(w.camera.currentData().identifier, 'capture-card')
        self.assertEqual(w.microphone.currentData().identifier, 'usb-mic')
        self.devices = [device for device in original if device.identifier not in ('capture-card', 'usb-mic')]
        w.refresh_devices()
        self.until(lambda: w.refresh_button.isEnabled())
        # Selecting the already displayed fallback is still an explicit choice.
        w.camera.activated.emit(w.camera.currentIndex())
        self.devices = original
        w.refresh_devices()
        self.until(lambda: w.refresh_button.isEnabled())
        self.assertEqual(w.camera.currentData().identifier, 'usb-camera')
        self.assertEqual(w.microphone.currentData().identifier, 'usb-mic',
                         'Choosing a camera must not overwrite the missing microphone preference')

    def test_bursts_of_device_changes_are_debounced_once_without_polling(self):
        start = self.calls
        for _ in range(5):
            self.notify()
        self.spin(400)
        self.assertEqual(self.calls, start)
        self.notify()
        self.spin(400)
        self.assertEqual(self.calls, start)
        self.until(lambda: self.calls == start + 1)
        self.spin(1000)
        self.assertEqual(self.calls, start + 1, 'No background polling is allowed')
        self.assertIsNone(self.window.engine)

    def test_preview_and_recording_defer_refresh_until_capture_finishes(self):
        w = self.window
        for recording in (False, True):
            with self.subTest(recording=recording):
                start = self.calls
                engine = SimpleNamespace(options=SimpleNamespace(recording=recording))
                w.engine = engine
                self.notify()
                self.spin(900)
                self.assertEqual(self.calls, start)
                self.assertIs(w.engine, engine)
                w._finished(engine, {'ok': True, 'recording': recording})
                self.until(lambda: self.calls == start + 1 and w.refresh_button.isEnabled())
                self.assertIsNone(w.engine)

    def test_change_during_scan_causes_one_followup_and_never_parallel_scans(self):
        w = self.window
        self.gate = threading.Event()
        self.entered.clear()
        start = self.calls
        w.refresh_devices()
        self.until(self.entered.is_set)
        self.devices.append(Device('video', 'New HDMI Input', 'new-hdmi'))
        self.notify()
        self.notify()
        self.spin(900)
        self.assertEqual(self.calls, start + 1)
        self.gate.set()
        self.until(lambda: self.calls == start + 2 and w.refresh_button.isEnabled())
        self.assertEqual(self.max_inflight, 1)
        self.assertIn('new-hdmi', [w.camera.itemData(i).identifier for i in range(w.camera.count())])
        self.assertIsNone(w.engine)

    def test_late_scan_result_cannot_overwrite_a_newer_inventory(self):
        w = self.window
        self.assertTrue(hasattr(w, '_device_scan_finished'), 'Scan results need session identity')
        old_scan = w._device_scan_id
        self.devices.append(Device('video', 'New Camera', 'new-camera'))
        w.refresh_devices()
        self.until(lambda: w.refresh_button.isEnabled())
        w._device_scan_finished(old_scan, [], '', 'stale')
        self.assertEqual(w.camera.count(), 3)

    def test_close_cancels_pending_refresh_and_ignores_inflight_result(self):
        w = self.window
        self.gate = threading.Event()
        self.entered.clear()
        w.refresh_devices()
        self.until(self.entered.is_set)
        self.notify()
        w.close()
        start = self.calls
        self.gate.set()
        self.notify()
        w.refresh_devices()
        self.spin(1000)
        self.assertEqual(self.calls, start)
        self.assertFalse(w.isVisible())

    def test_native_device_change_messages_use_the_same_debounce_and_preserve_super_return(self):
        w = self.window
        received = []
        with patch.object(w, '_notify_device_change', new=lambda: received.append(True), create=True), \
                patch.object(QMainWindow, 'nativeEvent', new=lambda *args: (False, 42)):
            for code in (0x0007, 0x8000, 0x8004):
                message = wintypes.MSG()
                message.message, message.wParam = 0x0219, code
                self.assertEqual(w.nativeEvent(b'windows_generic_MSG', ctypes.addressof(message)), (False, 42))
            other = wintypes.MSG()
            other.message, other.wParam = 0x0219, 0x1234
            w.nativeEvent(b'windows_generic_MSG', ctypes.addressof(other))
        self.assertEqual(len(received), 3)

    def test_probe_locks_capture_and_defers_discovery_until_it_finishes(self):
        w = self.window
        entered, release = threading.Event(), threading.Event()

        def probe(camera):
            entered.set()
            release.wait(4)
            return '1920x1080 60fps'

        with patch('app.device_formats', new=probe), patch('app.choose_encoder', return_value='libx264'), \
                patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Ok) as dialog:
            w.check_capability()
            self.until(entered.is_set)
            start = self.calls
            try:
                for control in (w.preview_button, w.record_button, w.prompt.record_button, w.preview_window.record_button,
                                w.camera, w.microphone, w.formats, w.encoders):
                    self.assertFalse(control.isEnabled(), 'Capability probe must own exclusive device access')
                w.activateWindow()
                QTest.keyClick(w, Qt.Key.Key_F9)
                w.toggle_preview()
                w.toggle_record()
                w._start(w._get_options(False))
                self.assertIsNone(w.engine, 'Action methods must guard independently of disabled buttons')
                w.refresh_devices()
                self.notify()
                self.spin(900)
                self.assertEqual(self.calls, start, 'Discovery must wait while a format probe uses the camera')
            finally:
                release.set()
                self.spin(100)
            self.until(lambda: self.calls == start + 1 and w.refresh_button.isEnabled())
            self.assertEqual(dialog.call_count, 0, 'Hot-plug invalidates the old format report')
            self.assertTrue(w.record_button.isEnabled())
            self.assertTrue(w.camera.isEnabled())

    def test_device_scan_blocks_probe_and_capture_actions(self):
        w = self.window
        self.gate = threading.Event()
        self.entered.clear()
        with patch('app.device_formats', return_value='1920x1080 60fps') as probe, \
                patch('app.choose_encoder', return_value='libx264'), \
                patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Ok):
            w.refresh_devices()
            self.until(self.entered.is_set)
            try:
                w.check_capability()
                w.toggle_preview()
                w.toggle_record()
                w._start(w._get_options(False))
                self.spin(50)
                self.assertEqual(probe.call_count, 0, 'Format probing must wait for discovery to finish')
                self.assertIsNone(w.engine, 'No capture may start against an in-progress inventory')
            finally:
                self.gate.set()
                self.spin(100)

    def test_late_probe_results_do_not_overwrite_active_or_closed_windows(self):
        w = self.window
        self.assertTrue(hasattr(w, '_capability_finished'), 'Format probes need session identity')
        entered, release = threading.Event(), threading.Event()

        def probe(camera):
            entered.set()
            release.wait(4)
            return 'old formats'

        with patch('app.device_formats', new=probe), patch('app.choose_encoder', return_value='libx264'), \
                patch.object(QMessageBox, 'exec', return_value=QMessageBox.StandardButton.Ok) as dialog:
            w.check_capability()
            self.until(entered.is_set)
            try:
                w._capability_finished(w._capability_id - 1, 'stale report')
                self.assertTrue(w._capability_busy)
                self.assertFalse(w.record_button.isEnabled())
                w.engine = SimpleNamespace(options=SimpleNamespace(recording=True))
                w.media_status.setText('active recording')
                w._capability_result('untagged old report')
                self.assertEqual(w.media_status.text(), 'active recording')
                self.assertFalse(w.capability_button.isEnabled())
                self.assertEqual(dialog.call_count, 0)
                w.engine = None
                w.close()
            finally:
                release.set()
                self.spin(100)
            self.assertFalse(w.isVisible())
            self.assertEqual(dialog.call_count, 0)


if __name__ == '__main__':
    unittest.main()
