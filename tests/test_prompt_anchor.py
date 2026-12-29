# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 3e9c0642ac074fdf936fb7d1b16997ad
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 3e9c0642ac074fdf936fb7d1b16997ad"
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from overlay import PromptWindow
from prompt_canvas import PromptCanvas


class PromptAnchorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        self.canvas = PromptCanvas()
        self.canvas.resize(720, 720)
        self.canvas.show()
        self.qt.processEvents()

    def tearDown(self):
        self.canvas.close()

    def assert_focus_at_anchor(self, position, expected_y=216):
        spans = self.canvas.visible_spans()
        current = next((s for s in spans if s['start'] <= position < s['end']), None)
        self.assertIsNotNone(current, f'current character {position} is absent')
        self.assertAlmostEqual(current['rect'].top(), expected_y, delta=1)
        for previous, following in zip(spans, spans[1:]):
            self.assertEqual(self.canvas.script[previous['end']:following['start']].strip(), '')
        for span in spans:
            self.assertFalse(span['rect'].intersects(self.canvas.avoidance_rect()))
            self.assertGreaterEqual(span['rect'].top(), 0)
            self.assertLessEqual(span['rect'].bottom(), self.canvas.height())

    def test_beginning_middle_and_last_character_stay_on_one_reading_line(self):
        text = '甲乙丙丁戊己庚辛壬癸' * 500
        self.canvas.set_script(text)
        for position in (0, 1, 14, 37, 101, 947, len(text)-1, 3):
            with self.subTest(position=position):
                self.canvas.highlight(position)
                self.assert_focus_at_anchor(position)

    def test_fixed_hole_keeps_text_continuous_at_each_reading_position(self):
        text = ('甲😀乙👨‍👩‍👧‍👦丙。\n\n接着读下一段。' * 100)
        self.canvas.set_script(text)
        for rectangle in ([.32, .12, .34, .66], [.03, .43, .48, .4], [.45, .02, .45, .22]):
            self.canvas.set_avoidance(True, rectangle)
            hole = self.canvas.avoidance_rect()
            for position in (0, 5, 43, 170, len(text)-1):
                with self.subTest(rectangle=rectangle, position=position):
                    self.canvas.highlight(position)
                    self.assertEqual(self.canvas.avoidance_rect(), hole)
                    self.assert_focus_at_anchor(position)
                    for span in self.canvas.visible_spans():
                        fragment = text[span['start']:span['end']]
                        self.assertFalse(fragment.startswith('\u200d'))
                        self.assertFalse(fragment.endswith('\u200d'))

    def test_newline_and_eof_use_nearest_readable_character(self):
        text = '第一句。\n\n😀最后一句。\n'
        self.canvas.set_script(text, 4)
        self.assert_focus_at_anchor(6)
        self.canvas.highlight(len(text))
        self.assert_focus_at_anchor(len(text)-2)

    def test_resize_font_and_avoidance_changes_keep_current_line_anchored(self):
        self.canvas.set_script('中文😀内容。' * 1000, 301)
        for width, height, font in ((900, 1000, 80), (480, 600, 6), (900, 800, 36)):
            self.canvas.resize(width, height)
            self.canvas.set_font_size(font)
            self.canvas.set_avoidance(True, [.34, .15, .3, .65])
            self.qt.processEvents()
            self.assert_focus_at_anchor(301, round(height*.30))

    def test_highlighting_within_current_row_reuses_shaped_text(self):
        self.canvas.set_script('国' * 50000)
        before = [span['layout'] for span in self.canvas.visible_spans()]
        for position in (1, 2, 3):
            self.canvas.highlight(position)
            self.assertEqual([span['layout'] for span in self.canvas.visible_spans()], before)

    def test_large_font_expands_minimum_height_instead_of_moving_reading_line(self):
        self.canvas.resize(480, 120)
        self.canvas.set_script('中文提词内容。' * 100, 100)
        self.canvas.set_font_size(80)
        self.qt.processEvents()
        self.assert_focus_at_anchor(100, round(self.canvas.height()*.30))

    def test_font_increase_with_existing_hole_never_hides_current_character(self):
        self.canvas.resize(480, 720)
        self.canvas.set_font_size(6)
        self.canvas.set_script('中文提词内容。' * 100, 100)
        self.canvas.set_avoidance(True, [.14, 0, .72, .98])
        hole = self.canvas.avoidance_rect()
        self.canvas.set_font_size(80)
        self.assert_focus_at_anchor(100)
        self.assertEqual(self.canvas.avoidance_rect(), hole)
        for span in self.canvas.visible_spans():
            self.assertLessEqual(span['line'].naturalTextWidth()*span['scale_x'], span['rect'].width()+.001)

    def test_drag_started_on_text_cannot_resize_hole_or_seek_on_release(self):
        self.canvas.set_script('中文提词内容。' * 100, 100)
        self.canvas.set_avoidance(True, [.32, .12, .34, .66])
        hole = self.canvas.avoidance_rect()
        span = self.canvas.visible_spans()[0]
        found = []
        self.canvas.sought.connect(found.append)
        start = span['rect'].topLeft().toPoint()+QPoint(2, 3)
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(self.canvas, hole.center().toPoint())
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=hole.center().toPoint())
        self.assertEqual(self.canvas.avoidance_rect(), hole)
        self.assertEqual(found, [])

    def test_hole_moves_immediately_and_never_seeks_text(self):
        self.canvas.set_script('中文提词内容。' * 100, 100)
        self.canvas.set_avoidance(True, [.32, .12, .34, .66])
        original = self.canvas.avoidance_rect()
        sought, changed = [], []
        self.canvas.sought.connect(sought.append)
        self.canvas.avoidance_changed.connect(lambda: changed.append(True))
        start = original.center().toPoint()
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(self.canvas, start+QPoint(30, 20))
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=start+QPoint(30, 20))
        moved = self.canvas.avoidance_rect()
        self.assertAlmostEqual(moved.left(), original.left()+30, delta=1)
        self.assertAlmostEqual(moved.top(), original.top()+20, delta=1)
        self.assertEqual(sought, [])
        self.assertEqual(changed, [True])
        self.assert_focus_at_anchor(100)

    def test_every_edge_and_corner_resizes_without_adjustment_mode(self):
        self.canvas.set_script('中文提词内容。' * 100, 100)
        for side in ('left', 'right', 'top', 'bottom', 'top_left', 'top_right', 'bottom_left', 'bottom_right'):
            with self.subTest(side=side):
                self.canvas.set_avoidance(True, [.32, .12, .34, .66])
                old = self.canvas.avoidance_rect()
                x = old.left() if 'left' in side else old.right() if 'right' in side else old.center().x()
                y = old.top() if 'top' in side else old.bottom() if 'bottom' in side else old.center().y()
                start = QPoint(round(x), round(y))
                delta = QPoint(-12 if 'left' in side else 12 if 'right' in side else 0,
                               -12 if 'top' in side else 12 if 'bottom' in side else 0)
                QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=start)
                QTest.mouseMove(self.canvas, start+delta)
                QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=start+delta)
                current = self.canvas.avoidance_rect()
                self.assertGreater(current.width() if delta.x() else current.height(),
                                   old.width() if delta.x() else old.height())
                self.assert_focus_at_anchor(100)

    def test_text_click_after_hole_still_seeks_unicode_position(self):
        self.canvas.set_script('甲😀乙。' * 100, 80)
        self.canvas.set_avoidance(True, [.32, .12, .34, .66])
        span = next(s for s in self.canvas.visible_spans()
                    if s['rect'].left() > self.canvas.avoidance_rect().right())
        found = []
        self.canvas.sought.connect(found.append)
        QTest.mouseClick(self.canvas, Qt.MouseButton.LeftButton,
                         pos=span['rect'].topLeft().toPoint()+QPoint(2, 3))
        self.assertEqual(found, [span['start']])

    def test_prompt_font_accepts_six_and_direct_controls_have_no_adjust_step(self):
        window = PromptWindow()
        self.addCleanup(window.close)
        window.set_font_size(6)
        self.assertEqual(window.font_size, 6)
        self.assertEqual(window.canvas._font.pointSize(), 6)
        window.change_font(-2)
        self.assertEqual(window.font_size, 6)
        window.set_font_size(100)
        self.assertEqual(window.font_size, 80)
        self.assertFalse(any('调整避让' in button.text() for button in window.findChildren(QPushButton)))


if __name__ == '__main__':
    unittest.main()
