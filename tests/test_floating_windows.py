# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: af6b78d7cae84937b592f08451304b9c
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | af6b78d7cae84937b592f08451304b9c"
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from PySide6.QtCore import Qt, QRect, QPoint
from PySide6.QtWidgets import QApplication, QPushButton
from PySide6.QtTest import QTest
from overlay import PromptWindow
from floating import PreviewWindow, recover_geometry


class FloatingWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def test_native_window_frame_and_independent_preview(self):
        prompt, preview = PromptWindow(), PreviewWindow()
        for window in (prompt, preview):
            self.assertTrue(window.isWindow())
            self.assertFalse(window.windowFlags() & Qt.WindowType.FramelessWindowHint)
            window.show()
            window.move(140, 170)
            window.resize(720, 600)
            QTest.qWait(20)
            self.assertEqual(window.size().width(), 720)
            window.hide()
            window.show()
            self.assertGreater(window.pos().x(), 100)
            window.hide()

    def test_saved_negative_monitor_coordinates_are_retained(self):
        screens = [QRect(0, 0, 1920, 1080), QRect(-1080, 0, 1080, 1920)]
        saved = QRect(-1000, 100, 900, 1500)
        self.assertEqual(recover_geometry(saved, screens), saved)
        lost = recover_geometry(QRect(4000, 200, 900, 600), screens)
        self.assertTrue(screens[0].contains(lost.topLeft()))

    def test_prompt_controls_fit_when_dragged_narrow_and_wide_again(self):
        prompt = PromptWindow()
        self.addCleanup(prompt.close)
        prompt.show()
        prompt.set_recording_state('recording', '123:45')
        prompt.set_following(True)
        prompt.set_audio_level('live', 34)
        controls = [prompt.clock, prompt.state, prompt.mic_label, prompt.mic_meter, prompt.topmost,
                    *prompt.findChildren(QPushButton), prompt.canvas, prompt.hint]
        for width in (820, 480, 320, 240, 180, 160, 144, 480, 820):
            prompt.resize(width, 650)
            QTest.qWait(12)
            self.assertEqual(prompt.width(), width)
            rectangles = [QRect(widget.mapTo(prompt, QPoint()), widget.size()) for widget in controls]
            for i, rect in enumerate(rectangles):
                self.assertTrue(rect.isValid() and prompt.rect().contains(rect), (width, i, rect))
                self.assertTrue(all(not rect.intersects(other) for other in rectangles[i+1:]), (width, i, rect))
            if width >= 480:
                home = prompt.findChild(QPushButton, 'promptHome')
                header = [prompt.clock, prompt.state, prompt.mic_label, prompt.topmost, home, prompt.record_button]
                lefts = [button.mapTo(prompt, QPoint()).x() for button in header]
                self.assertEqual(sorted(lefts), lefts)
                self.assertEqual(prompt.topmost.geometry().center().y(), prompt.record_button.geometry().center().y())

    def test_shrinking_with_a_saved_camera_hole_keeps_the_spoken_word_visible(self):
        prompt = PromptWindow()
        self.addCleanup(prompt.close)
        prompt.resize(820, 650)
        prompt.show()
        prompt.set_font_size(18)
        prompt.set_script('镜头前的这一行会跟随我朗读的位置。' * 40)
        hole = [.14, .10, .72, .80]
        prompt.set_avoidance(True, hole)
        self.assertTrue(prompt.canvas.avoidance_enabled)
        for width in (240, 160, 144, 820):
            prompt.resize(width, 650)
            QTest.qWait(15)
            self.assertEqual(prompt.width(), width)
            prompt.highlight_spoken(49, animate=False)
            self.assertEqual(prompt.canvas.avoidance, hole)
            self.assertTrue(prompt.canvas._focus_on_anchor(), width)
            for span in prompt.canvas.visible_spans():
                self.assertFalse(span['rect'].intersects(prompt.canvas.avoidance_rect()), (width, span['rect']))

    def test_short_narrow_window_keeps_large_type_and_wrapped_controls_apart(self):
        prompt = PromptWindow()
        self.addCleanup(prompt.close)
        prompt.show()
        prompt.set_script('窄窗也要看得清。' * 30)
        prompt.resize(160, 300)
        prompt.set_font_size(80)
        QTest.qWait(30)
        self.assertEqual(prompt.width(), 160)
        self.assertTrue(prompt.canvas._focus_on_anchor())
        self.assertLess(prompt.avoid_button.mapTo(prompt, QPoint(0, prompt.avoid_button.height()-1)).y(),
                        prompt.canvas.geometry().top())
        self.assertLess(prompt.canvas.geometry().bottom(), prompt.hint.geometry().top())
        self.assertTrue(prompt.rect().contains(prompt.hint.geometry()))

    def test_hole_reflows_every_character_without_masking(self):
        window = PromptWindow()
        window.resize(740, 1050)
        window.show()
        text = ('大家好😀欢迎来到惠风。ABC123，读错以后继续向下跟随。\n' * 60)
        window.set_script(text)
        window.set_avoidance(True, [.36, .18, .28, .78])
        QTest.qWait(40)
        canvas = window.canvas
        spans = canvas.visible_spans()
        self.assertGreater(len(spans), 10)
        self.assertEqual(spans[0]['start'], 0)
        for previous, following in zip(spans, spans[1:]):
            self.assertEqual(text[previous['end']:following['start']].strip(), '')
        for span in spans:
            self.assertFalse(span['rect'].intersects(canvas.avoidance_rect()))
        for pos in (1, 5, 50, 150, 900):
            window.highlight(pos)
            self.assertTrue(any(s['start'] <= pos < s['end'] for s in canvas.visible_spans()))
        window.hide()

    def test_unreadable_avoidance_change_is_rejected_with_explanation(self):
        window = PromptWindow()
        window.resize(480, 650)
        window.show()
        window.set_script('大家好欢迎来到惠风' * 100)
        QTest.qWait(10)
        window.set_avoidance(True, [.14, 0, .72, .98])
        self.assertTrue(window.canvas.visible_spans())
        self.assertIn('未应用', window.canvas.warning)
        self.assertEqual(window.avoid_button.isChecked(), window.canvas.avoidance_enabled)
        window.hide()

    def test_joined_emoji_does_not_paint_under_the_camera(self):
        window = PromptWindow()
        window.resize(480, 900)
        window.show()
        window.set_script('👨‍👩‍👧‍👦' * 100)
        window.set_avoidance(True)
        QTest.qWait(10)
        for span in window.canvas.visible_spans():
            self.assertLessEqual(span['line'].naturalTextWidth()*span['scale_x'], span['rect'].width()+.001)
        window.hide()

    def test_click_maps_unicode_after_hole(self):
        window = PromptWindow()
        window.resize(720, 800)
        window.set_script('甲😀乙。' * 150)
        window.set_avoidance(True, [.32, .05, .34, .9])
        window.show()
        QTest.qWait(30)
        spans = window.canvas.visible_spans()
        right = next(s for s in spans if s['rect'].left() > window.canvas.avoidance_rect().right())
        found = []
        window.sought.connect(found.append)
        QTest.mouseClick(window.canvas, Qt.MouseButton.LeftButton, pos=right['rect'].topLeft().toPoint() + QPoint(1, 3))
        self.assertTrue(found)
        self.assertEqual(found[-1], right['start'])
        window.hide()

    def test_current_word_is_visible_in_narrow_windows_and_large_type(self):
        window = PromptWindow()
        window.show()
        text = '甲乙丙丁戊己庚辛壬癸' * 100
        window.set_script(text)
        for width, height, font, avoidance in ((480, 300, 32, False), (480, 650, 80, False), (480, 1000, 80, True)):
            window.resize(width, height)
            window.set_font_size(font)
            window.set_avoidance(avoidance)
            QTest.qWait(10)
            window.highlight(100)
            self.assertTrue(any(s['start'] <= 100 < s['end'] for s in window.canvas.visible_spans()),
                            (width, height, font, avoidance))
        window.hide()


if __name__ == '__main__':
    unittest.main()
