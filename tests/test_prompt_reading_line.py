# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 273347b1f5f84cbebfb3c840f170dc07
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 273347b1f5f84cbebfb3c840f170dc07"
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import subprocess
import sys
import unittest
from PySide6.QtCore import QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from prompt_canvas import PromptCanvas


class CountingCanvas(PromptCanvas):
    def __init__(self):
        self.paints = 0
        super().__init__()

    def paintEvent(self, event):
        self.paints += 1
        super().paintEvent(event)


class ReadingLineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        self.canvas = CountingCanvas()
        palette = self.canvas.palette()
        palette.setColor(QPalette.ColorRole.Window, QColor('#101d2c'))
        self.canvas.setPalette(palette)
        self.canvas.setAutoFillBackground(True)
        self.canvas.resize(720, 720)
        self.canvas.show()
        self.canvas.set_script(('田田田田田田。\n' * 200))
        self.qt.processEvents()

    def tearDown(self):
        self.canvas.close()

    def next_row(self):
        return next(s['start'] for s in self.canvas.visible_spans() if s['rect'].top() > 216)

    def assert_timer_running(self):
        self.assertTrue(any(timer.isActive() for timer in self.canvas.findChildren(QTimer)))

    def assert_timers_stopped(self):
        self.assertFalse(any(timer.isActive() for timer in self.canvas.findChildren(QTimer)))

    def test_same_word_progress_has_identical_pixels_and_no_repaint(self):
        self.canvas.set_script('朗读自然清楚。\n' * 100)
        self.qt.processEvents()
        before = self.canvas.grab().toImage()
        paints = self.canvas.paints
        self.canvas.highlight(1)
        self.qt.processEvents()
        self.assertEqual(self.canvas.paints, paints)
        self.assertEqual(self.canvas.grab().toImage(), before)
        self.assertEqual(self.canvas.position, 1)

    def test_current_row_already_spoken_letters_are_as_clear_as_future_text(self):
        self.canvas.highlight(3)
        image = self.canvas.grab().toImage()
        current = next(s for s in self.canvas.visible_spans() if s['rect'].top() == 216)
        future = next(s for s in self.canvas.visible_spans() if s['rect'].top() > 216)

        def brightest_neutral_glyph_pixel(span):
            # The fixture uses identical glyphs; sample their interiors, not the line band.
            width = span['line'].naturalTextWidth()/7
            area = QRect(round(span['rect'].left()+1), round(span['rect'].top()+1),
                         round(width-2), round(span['line'].height()-2))
            return max(min(image.pixelColor(x, y).getRgb()[:3])
                       for y in range(area.top(), area.bottom())
                       for x in range(area.left(), area.right()))

        current_brightness = brightest_neutral_glyph_pixel(current)
        future_brightness = brightest_neutral_glyph_pixel(future)
        self.assertGreater(current_brightness, 220)
        self.assertEqual(current_brightness, future_brightness)

    def test_crossing_row_immediately_reanchors_text_and_finishes_short_transition(self):
        target = self.next_row()
        self.canvas.highlight(target)
        self.assert_timer_running()
        current = next(s for s in self.canvas.visible_spans() if s['start'] <= target < s['end'])
        self.assertEqual(current['rect'].top(), 216)
        positions = [(s['start'], s['end'], s['rect']) for s in self.canvas.visible_spans()]
        QTest.qWait(200)
        self.assert_timers_stopped()
        self.assertEqual([(s['start'], s['end'], s['rect']) for s in self.canvas.visible_spans()], positions)

    def test_manual_layout_changes_stop_transition_and_keep_hit_coordinates(self):
        for change in ('seek', 'font', 'hole', 'resize', 'script', 'click'):
            with self.subTest(change=change):
                self.canvas.set_avoidance(False)
                self.canvas.resize(720, 720)
                self.canvas.set_font_size(32)
                self.canvas.set_script('田田田田田田。\n' * 200)
                self.qt.processEvents()
                self.canvas.highlight(self.next_row())
                self.assert_timer_running()
                if change == 'seek':
                    self.canvas.highlight(100, animate=False)
                elif change == 'font':
                    self.canvas.set_font_size(36)
                elif change == 'hole':
                    self.canvas.set_avoidance(True, [.34, .12, .3, .7])
                elif change == 'resize':
                    self.canvas.resize(760, 740)
                elif change == 'script':
                    self.canvas.set_script('新稿😀。\n' * 40, 24)
                else:
                    span = self.canvas.visible_spans()[-1]
                    found = []
                    self.canvas.sought.connect(found.append)
                    QTest.mouseClick(self.canvas, Qt.MouseButton.LeftButton,
                                     pos=span['rect'].topLeft().toPoint()+QPoint(2, 3))
                    self.canvas.sought.disconnect(found.append)
                    self.assertEqual(found, [span['start']])
                self.qt.processEvents()
                self.assert_timers_stopped()

    def test_hidden_canvas_stops_transition_and_does_not_start_another(self):
        self.canvas.highlight(self.next_row())
        self.assert_timer_running()
        self.canvas.hide()
        self.assert_timers_stopped()
        self.canvas.highlight(100)
        self.assert_timers_stopped()

    @unittest.skipUnless(sys.platform == 'win32', 'Native Windows minimize regression')
    def test_native_minimized_window_never_runs_row_transition(self):
        environment = os.environ.copy()
        environment.update(QT_QPA_PLATFORM='windows', PYTHONUTF8='1')
        probe = Path(__file__).with_name('native_minimize_probe.py')
        process = subprocess.run([sys.executable, str(probe)], env=environment,
                                 capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(process.returncode, 0, process.stdout+process.stderr)

    def test_transition_never_moves_text_into_fixed_camera_hole(self):
        self.canvas.set_script('甲😀乙👨‍👩‍👧‍👦丙丁。\n' * 200)
        self.canvas.set_avoidance(True, [.34, .12, .3, .7])
        hole = self.canvas.avoidance_rect()
        self.canvas.highlight(self.next_row())
        self.assert_timer_running()
        for delay in (0, 40, 80):
            if delay:
                QTest.qWait(delay)
            for span in self.canvas.visible_spans():
                self.assertFalse(span['rect'].intersects(hole))
                self.assertLessEqual(span['line'].naturalTextWidth()*span['scale_x'], span['rect'].width()+.001)
            self.assertEqual(self.canvas.avoidance_rect(), hole)


if __name__ == '__main__':
    unittest.main()
