# SPDX-License-Identifier: GPL-3.0-only
"""Console regressions use synthetic frames, never a camera or microphone."""
# HFET | WarmU.World | source-fingerprint: 89595bb12ecc46789f36fb0f9a98d0f3
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 89595bb12ecc46789f36fb0f9a98d0f3"
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import threading
import time
from unittest.mock import patch

from PySide6.QtCore import QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QPushButton

from app import MainWindow
from floating import VideoSurface
from media import CaptureEngine, CaptureOptions, Device, PREVIEW_WIDTH, PREVIEW_HEIGHT


class ConsoleLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])
        cls.qt.setQuitOnLastWindowClosed(False)
        cls.qt.setFont(QFont('Microsoft YaHei UI', 10))

    def spin(self, milliseconds=40):
        # exit() ends this bounded event-loop slice without QApplication.quit()
        # delivering close events to the windows being exercised.
        QTimer.singleShot(milliseconds, lambda: self.qt.exit(0))
        self.qt.exec()

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.no_model = patch('app.SpeechWorker.start')
        self.no_devices = patch('app.device_snapshot', return_value=([], 'Synthetic UI test'))
        self.no_model.start()
        self.no_devices.start()
        with patch.object(MainWindow, '_load_settings', new=lambda self: {}):
            self.window = MainWindow(Path(self.temp.name))
        self.window.show()
        self.spin()

    def tearDown(self):
        self.window.engine = None
        self.window.close()
        self.no_devices.stop()
        self.no_model.stop()
        self.spin(1)

    def test_portrait_frames_never_expand_preview_or_hide_record_actions(self):
        w = self.window
        w.resize(800, 480)
        self.spin()
        pix = QPixmap(360, 640)
        pix.fill(QColor('#2196f3'))
        heights = []
        feed = QTimer()

        def frame():
            w.preview.set_frame(pix)
            heights.append(w.preview.height())

        feed.timeout.connect(frame)
        feed.start(10)
        self.spin(450)
        feed.stop()
        self.assertLessEqual(w.width(), 800, 'The console must fit a small logical desktop')
        self.assertLessEqual(w.height(), 480)
        self.assertTrue(heights)
        self.assertLessEqual(max(heights), 360, heights)
        self.assertEqual(min(heights), max(heights), 'Incoming video must not grow the layout')
        for name in ('preview_button', 'record_button', 'detach_button', 'restore_button',
                     'prompt_button', 'clock'):
            control = getattr(w, name)
            rect = QRect(control.mapTo(w, QPoint()), control.size())
            self.assertTrue(w.rect().contains(rect), (name, rect, w.rect()))
            parent = control.parentWidget()
            while parent is not None:
                self.assertNotIsInstance(parent, QScrollArea, f'{name} must not scroll away')
                parent = parent.parentWidget()

    def test_preview_uses_extra_window_height_without_changing_frame_hints(self):
        w = self.window
        w.resize(900, 560)
        self.spin()
        compact = w.preview.height()
        w.resize(1180, 900)
        self.spin()
        self.assertGreater(w.preview.height(), compact + 80,
                           'The preview should use the previously empty left-panel space')
        self.assertLessEqual(w.preview.height(), 360)
        self.assertFalse(w.level.isVisible(), 'The duplicate non-adjustable meter should be hidden')

    def test_standard_console_gives_reclaimed_control_bar_height_to_preview(self):
        w = self.window
        w.resize(1180, 820)
        self.spin()
        self.assertGreaterEqual(w.preview.height(), 310,
                                'The standard preview was 266px before the compact control bar')
        first_button = w.preview_button.mapTo(w, QPoint()).x()
        info_right = w.name_hint.mapTo(w, QPoint(w.name_hint.width(), 0)).x()
        self.assertGreater(first_button, w.width() / 3,
                           'The action group belongs on the right of the file/status information')
        self.assertLess(info_right, first_button)

    def test_compact_controls_stay_visible_with_long_paths_and_statuses(self):
        w = self.window
        w.title.setText('需要较长口播标题时仍然保留所有操作按钮' * 4)
        w.output.setText(str(Path(self.temp.name)) + '/' + '长路径示意/' * 30)
        w.saved_status.setText('无法保存到当前文件夹，请选择一个可以写入的位置。' * 12)
        w.media_status.setText('设备暂时不可用，请检查摄像头、麦克风或其他软件的占用情况。' * 12)
        w.record_button.setText('■  停止并保存')
        w.clock.setText('123:45')
        names = ('preview_button', 'record_button', 'detach_button', 'restore_button',
                 'prompt_button', 'clock')
        for width, height in ((800, 480), (900, 560), (1180, 820), (800, 480)):
            w.resize(width, height)
            self.spin()
            self.assertEqual((w.width(), w.height()), (width, height))
            rectangles = []
            for name in names:
                control = getattr(w, name)
                rect = QRect(control.mapTo(w, QPoint()), control.size())
                self.assertTrue(w.rect().contains(rect), (width, height, name, rect))
                self.assertTrue(control.isVisible(), name)
                # The native 100%/150% probe also checks complete button text;
                # offscreen fonts have different metrics from Windows.
                for prior_name, prior_rect in rectangles:
                    self.assertFalse(rect.intersects(prior_rect), (name, prior_name))
                rectangles.append((name, rect))

    def test_frame_data_does_not_change_layout_hints(self):
        surface = VideoSurface()
        initial_hint, initial_minimum = surface.sizeHint(), surface.minimumSizeHint()
        for size in ((360, 640), (3840, 2160), (1080, 1920)):
            frame = QPixmap(*size)
            frame.fill(Qt.GlobalColor.blue)
            surface.set_frame(frame)
            self.assertEqual(surface.sizeHint(), initial_hint)
            self.assertEqual(surface.minimumSizeHint(), initial_minimum)

    def test_first_native_size_keeps_the_entire_window_on_its_screen(self):
        w = self.window
        w.move(4000, 4000)
        w._initial_window_size()
        self.spin()
        self.assertTrue(w.screen().availableGeometry().contains(w.frameGeometry()),
                        (w.screen().availableGeometry(), w.frameGeometry()))

    def test_hidden_preview_retains_latest_frame_without_rescaling(self):
        surface = self.window.preview_window.video
        surface.hide()
        scaled = QPixmap.scaled
        allocations = []

        def track_scaling(pixmap, *args):
            allocations.append(pixmap.cacheKey())
            return scaled(pixmap, *args)

        with patch.object(QPixmap, 'scaled', new=track_scaling):
            for color in (Qt.GlobalColor.blue, Qt.GlobalColor.green):
                frame = QPixmap(360, 640)
                frame.fill(color)
                surface.set_frame(frame)
            self.assertFalse(allocations, 'Hidden preview must not scale incoming frames')
        self.assertIsNotNone(surface.original)
        self.assertEqual(surface.original.toImage().pixelColor(0, 0), QColor(Qt.GlobalColor.green))
        self.window.preview_window.show()
        surface.show()
        self.spin()
        center = surface.grab().toImage()
        self.assertEqual(center.pixelColor(center.width() // 2, center.height() // 2),
                         QColor(Qt.GlobalColor.green), 'Showing the window must paint its latest frame')

    def test_capture_audio_reaches_recognizer_without_the_gui_event_loop(self):
        w = self.window
        options = CaptureOptions(Device('video', 'Synthetic', 'test-video'),
                                 Device('audio', 'Synthetic', 'test-audio'), recording=False)
        with patch.object(CaptureEngine, 'start'):
            w._start(options)
        self.assertTrue(callable(getattr(w.engine, 'audio_sink', None)), 'Audio must bypass the GUI queue')
        w.speech.set_enabled(True)
        block = b'\x12\x34' * 100
        captured_at = time.perf_counter()
        thread = threading.Thread(target=w.engine.audio_sink, args=(block, captured_at))
        thread.start()
        thread.join(timeout=1)
        self.assertFalse(thread.is_alive())
        self.assertEqual(w.speech.audio.get_nowait()[2], block)
        old_sink = w.engine.audio_sink
        w.engine = None
        old_sink(block, time.perf_counter())
        self.assertTrue(w.speech.audio.empty(), 'A previous capture must not feed a new session')

    def test_audio_meter_reads_latest_capture_level(self):
        w = self.window
        options = CaptureOptions(Device('video', 'Synthetic', 'test-video'),
                                 Device('audio', 'Synthetic', 'test-audio'), recording=False)
        with patch.object(CaptureEngine, 'start'):
            w._start(options)
        w.engine.audio_level = 37
        w.last_level = 0
        w._tick()
        self.assertEqual(w.level.value(), 37)
        self.assertEqual(w.microphone_status.meter.value(), 37)

    def test_latest_frames_arrive_between_the_slower_status_updates(self):
        w = self.window
        w.ui_timer.stop()
        frames = []
        for color in (Qt.GlobalColor.blue, Qt.GlobalColor.green):
            frame = QImage(PREVIEW_WIDTH, PREVIEW_HEIGHT, QImage.Format.Format_RGB888)
            frame.fill(color)
            frames.append(bytes(frame.constBits()))
        w.engine = SimpleNamespace(options=SimpleNamespace(recording=False), audio_level=10,
                                   last_frame_at=99.9, last_audio_at=99.9,
                                   actual_format=(1920, 1080, 60),
                                   take_frame=lambda: frames.pop(0) if frames else None)
        w.last_status_sync = 0
        w.last_level = 0
        w.media_status.setText('first status')
        with patch('app.time.monotonic', return_value=100.0):
            w._tick()
        w.engine.audio_level = 77
        w.media_status.setText('next status')
        with patch('app.time.monotonic', return_value=100.016):
            w._tick()
        self.assertEqual(w.preview_pix.toImage().pixelColor(0, 0), QColor(Qt.GlobalColor.green),
                         'Frame polling must not wait for the 100ms status refresh')
        self.assertEqual(w.preview_window.status.text(), 'first status')
        self.assertEqual(w.level.value(), 10)
        with patch('app.time.monotonic', return_value=100.112):
            w._tick()
        self.assertEqual(w.preview_window.status.text(), 'next status')
        self.assertEqual(w.level.value(), 77)

    def test_footer_opens_bundled_source_and_license_only_when_activated(self):
        w = self.window
        with patch('PySide6.QtGui.QDesktopServices.openUrl', return_value=True) as opener:
            link = w.source_link
            self.assertEqual(link.text(), '开源说明')
            self.spin(120)
            self.assertIsNone(link.dialog)
            QTest.mouseClick(link, Qt.MouseButton.LeftButton)
            self.assertTrue(link.dialog.isVisible())
            tabs = link.dialog.tabs
            self.assertIn('老侯的口播台', tabs.widget(0).toPlainText())
            self.assertIn('END OF TERMS AND CONDITIONS', tabs.widget(1).toPlainText())
            self.assertIn('sherpa-onnx', tabs.widget(2).toPlainText())
            self.assertTrue(tabs.widget(2).openExternalLinks())
            self.assertIn('https://huggingface.co/csukuangfj/sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30',
                          tabs.widget(2).toHtml())
            opener.assert_not_called()
            link.dialog.close()
            self.assertTrue(link.timer.isActive())
            link.hide()
            self.spin()
            self.assertFalse(link.timer.isActive(), 'Hidden brand animation must stop')
            link.show()
            self.spin()
            self.assertTrue(link.timer.isActive())

    def test_help_is_resizable_and_remembers_position_with_other_windows(self):
        w = self.window
        with patch('app.QMessageBox.information'):
            w.help()
        self.assertIsNotNone(getattr(w, 'help_window', None), 'Help needs a reusable native window')
        dialog = w.help_window
        dialog.resize(800, 480)
        dialog.move(15, 40)
        self.spin()
        self.assertFalse(dialog.windowFlags() & Qt.WindowType.FramelessWindowHint)
        for index in range(dialog.tabs.count()):
            dialog.tabs.setCurrentIndex(index)
            self.spin(10)
            close_rect = QRect(dialog.close_button.mapTo(dialog, QPoint()), dialog.close_button.size())
            self.assertTrue(dialog.rect().contains(close_rect))
            for area in dialog.tabs.currentWidget().findChildren(QScrollArea):
                self.assertEqual(area.horizontalScrollBar().maximum(), 0)
        w.show_preview_window()
        w.show_prompt()
        w.preview_window.setGeometry(20, 60, 600, 420)
        w.prompt.setGeometry(40, 70, 620, 460)
        self.spin()
        expected = {key: list(window.geometry().getRect()) for key, window in
                    (('help_geometry', dialog), ('preview_geometry', w.preview_window),
                     ('prompt_geometry', w.prompt))}
        w._save_settings()
        saved = w._load_settings()
        for key, value in expected.items():
            self.assertEqual(saved[key], value)
        dialog.close()
        w.help()
        self.spin()
        self.assertIs(w.help_window, dialog)
        self.assertEqual(list(dialog.geometry().getRect()), expected['help_geometry'])


    def test_blank_lines_one_edit_preserves_text_reading_point_and_undo(self):
        w = self.window
        button = w.findChild(QPushButton, 'removeBlankLines')
        self.assertIsNotNone(button, 'The script header needs a blank-line removal action')
        original = '\n\t\n  甲😀 \n\u3000\n\n　乙  丙\n丁\n  \n'
        clean = '  甲😀 \n　乙  丙\n丁'
        w.script.setPlainText(original)
        w._script_changed()
        w.seek(original.index('丙'))
        button.click()
        self.assertEqual(w.script.toPlainText(), clean)
        self.assertEqual(w.prompt.script, clean)
        self.assertEqual(w.follower.position, clean.index('丙'))
        self.spin(375)
        self.assertEqual(w.prompt.position, clean.index('丙'))
        button.click()
        self.assertEqual(w.follower.position, clean.index('丙'))
        w.script.undo()
        self.assertEqual(w.script.toPlainText(), original)
        w.script.setPlainText('\u3000\n\t\n')
        button.click()
        self.assertEqual(w.script.toPlainText(), '')
        w.script.setPlainText('留\n\n着')
        w._lock_controls(True, recording=True)
        self.assertFalse(button.isEnabled())
        button.click()
        self.assertEqual(w.script.toPlainText(), '留\n\n着')

    def test_prompt_transport_actions_and_shortcuts(self):
        w = self.window
        reset = w.prompt.findChild(QPushButton, 'promptHome')
        stop = w.prompt.findChild(QPushButton, 'promptRecord')
        self.assertIsNotNone(reset, 'The prompt needs rewind in the top bar')
        self.assertIsNotNone(stop, 'The prompt needs stop and save in the top bar')
        w.show_prompt()
        self.spin()
        before = w.following
        QTest.keyClick(w.prompt, Qt.Key.Key_F8)
        self.assertEqual(w.following, not before)
        QTest.keyClick(w.prompt, Qt.Key.Key_F8)
        self.assertEqual(w.following, before)
        w.seek(5)
        reset.click()
        self.assertEqual(w.follower.position, 0)
        w.seek(7)
        QTest.keyClick(w.prompt, Qt.Key.Key_F7)
        self.assertEqual((w.follower.position, w.prompt.position), (0, 0))
        self.assertFalse(stop.isEnabled())
        self.assertEqual(stop.text(), '开始录制')
        QTest.keyClick(w.prompt, Qt.Key.Key_F6)
        self.assertIsNone(w.engine)
        for use_button in (True, False):
            engine = CaptureEngine(CaptureOptions(Device('video','v','v'), Device('audio','a','a'), recording=True))
            w.engine = engine
            w._started(engine, '录制中')
            self.assertTrue(stop.isEnabled())
            self.assertEqual(stop.text(), '停止并保存')
            if use_button:
                stop.click()
            else:
                QTest.keyClick(w.prompt, Qt.Key.Key_F6)
            self.assertTrue(engine.stop_requested.is_set())
            self.assertFalse(w.record_button.isEnabled())
            self.assertFalse(stop.isEnabled())
            self.assertIn('保存', stop.text())
            w._finished(engine, {'ok':True,'recording':True,'path':'take.mp4'})
            QTest.keyClick(w.prompt, Qt.Key.Key_F6)
            self.assertIsNone(w.engine)

    def test_prompt_packet_level_recording_clock_and_narrow_geometry(self):
        w = self.window
        p = w.prompt
        self.assertTrue(hasattr(p, 'mic_meter') and hasattr(p, 'clock'), 'Prompt needs actual audio and recording time')
        w.show_prompt()
        p.resize(480, 320)
        self.spin()
        stop = p.findChild(QPushButton, 'promptRecord')
        home = p.findChild(QPushButton, 'promptHome')
        self.assertIsNotNone(stop)
        self.assertEqual(p.width(), 480)
        self.assertFalse(any('暂停' in b.text() for b in p.findChildren(QPushButton)))
        right = 0
        for control in (p.clock, p.state, p.mic_meter, p.topmost, home, stop):
            self.assertTrue(control.isVisible())
            pos = control.mapTo(p, QPoint())
            pin = p.topmost.mapTo(p, QPoint())
            self.assertGreaterEqual(pos.x(), right)
            right = pos.x() + control.width()
            self.assertLess(pos.y(), pin.y()+p.topmost.height())
            self.assertGreaterEqual(pos.y()+control.height(), pin.y())
        self.assertLessEqual(right, p.width())
        self.assertGreaterEqual(p.state.width(), p.state.fontMetrics().horizontalAdvance(p.state.text()))
        button_positions = [control.mapTo(p, QPoint()).x() for control in (p.topmost, home, stop)]
        engine = CaptureEngine(CaptureOptions(Device('video','v','v'), Device('audio','a','a'), recording=True))
        w.engine = engine
        w._started(engine, '录制中')
        self.spin(5)
        self.assertEqual([control.mapTo(p, QPoint()).x() for control in (p.topmost, home, stop)], button_positions)
        w.started_at = time.monotonic()-65
        engine.last_audio_at = time.monotonic()
        engine.audio_level = 73
        w.last_status_sync = 0
        w._tick()
        self.assertEqual(w.clock.text(), '01:05')
        self.assertIn(w.clock.text(), p.clock.text())
        self.assertEqual(p.mic_meter.value(), 73)
        engine.last_audio_at -= 5
        w.last_status_sync = 0
        w._tick()
        self.assertEqual(p.mic_meter.value(), 0, 'Do not keep showing stale audio')
        w._finished(engine, {'recording':True, 'ok':True, 'path':'take.mp4'})
        self.assertFalse(stop.isEnabled())
        self.assertEqual(p.mic_meter.value(), 0)

    def test_prompt_can_start_and_finish_successive_takes_only_when_ready(self):
        w = self.window
        button = next((b for b in w.prompt.findChildren(QPushButton) if b.text() == '开始录制'), None)
        self.assertIsNotNone(button, 'A new take must be available in the prompt itself')
        devices = [Device('video', 'test camera', 'video0'), Device('audio', 'test microphone', 'audio0')]
        self.assertFalse(button.isEnabled())
        w._devices_result(devices, '')
        with patch.object(CaptureEngine, 'start'):
            for _ in range(2):
                self.assertTrue(button.isEnabled())
                button.click()
                current = w.engine
                self.assertIsNotNone(current)
                self.assertTrue(current.options.recording)
                self.assertFalse(button.isEnabled())
                self.assertIn('准备', button.text())
                button.click()
                self.assertFalse(current.stop_requested.is_set())
                w._started(current, '录制中')
                self.assertEqual(button.text(), '停止并保存')
                self.assertTrue(button.isEnabled())
                button.click()
                self.assertTrue(current.stop_requested.is_set())
                self.assertFalse(button.isEnabled())
                button.click()
                self.assertIs(w.engine, current)
                w._finished(current, {'ok': True, 'recording': True, 'path': 'take.mp4'})
                self.assertEqual(button.text(), '开始录制')
        w._devices_result([], '')
        self.assertFalse(button.isEnabled())

    def test_start_from_prompt_with_live_preview_waits_for_previous_capture(self):
        w = self.window
        devices = [Device('video', 'test camera', 'video0'), Device('audio', 'test microphone', 'audio0')]
        w._devices_result(devices, '')
        action = next((b for b in w.prompt.findChildren(QPushButton) if b.text() == '开始录制'), None)
        self.assertIsNotNone(action)
        with patch.object(CaptureEngine, 'start'):
            w.toggle_preview()
            preview = w.engine
            w._started(preview, '预览中')
            action.click()
            self.assertTrue(preview.stop_requested.is_set())
            self.assertFalse(action.isEnabled())
            self.assertIn('准备', action.text())
            action.click()
            w._finished(preview, {'recording': False, 'ok': True})
            self.assertIsNot(w.engine, preview)
            self.assertTrue(w.engine.options.recording)
            self.assertFalse(action.isEnabled())
            w._started(w.engine, '录制中')
            self.assertTrue(action.isEnabled())
            self.assertEqual(action.text(), '停止并保存')

    def test_updated_preview_pin_default_and_saved_overrides_survive_reopening(self):
        import tempfile
        w = self.window
        flags = Qt.WindowType.WindowStaysOnTopHint
        def check_pins(prompt_on, preview_on):
            for window, enabled in ((w.prompt, prompt_on), (w.preview_window, preview_on)):
                self.assertEqual(window.topmost.isChecked(), enabled)
                self.assertEqual(bool(window.windowFlags() & flags), enabled)
        check_pins(True, False)
        saved_rect = [-900, 100, 800, 550]
        w.config = {'preview_topmost': True, 'prompt_topmost': True, 'preview_geometry': saved_rect}
        w._apply_settings()
        check_pins(True, False)
        w.data_root = Path(tempfile.mkdtemp(prefix='pin-settings-', dir=w.data_root.parent))
        w.preview_window.topmost.setChecked(True)
        w.prompt.topmost.setChecked(False)
        w._save_settings()
        saved = w._load_settings()
        self.assertEqual(saved['preview_geometry'], saved_rect)
        w.config = {}
        w._apply_settings()
        check_pins(True, False)
        w.config = saved
        w._apply_settings()
        check_pins(False, True)

if __name__ == '__main__':
    unittest.main()
