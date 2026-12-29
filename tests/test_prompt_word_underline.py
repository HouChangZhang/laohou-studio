# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 458fce6a827d45c7816e73dd9adfff71
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 458fce6a827d45c7816e73dd9adfff71"
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from prompt_canvas import PromptCanvas


class CountedWordCanvas(PromptCanvas):
    def __init__(self):
        self.paint_regions = []
        super().__init__()

    def paintEvent(self, event):
        self.paint_regions.append(event.region().boundingRect())
        super().paintEvent(event)


class WordUnderlineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def setUp(self):
        self.canvas = CountedWordCanvas()
        self.canvas.resize(720, 720)
        self.canvas.show()
        self.text = '欢迎来到窗口，自然跟随。\n' * 100
        self.canvas.set_script(self.text)
        self.qt.processEvents()

    def tearDown(self):
        self.canvas.close()

    def spoken(self, end):
        method = getattr(self.canvas, 'highlight_spoken', None)
        self.assertTrue(callable(method), 'ASR exclusive-end needs an explicit visual API')
        method(end, animate=False)

    def selected_text(self):
        word = getattr(self.canvas, '_word_range', None)
        self.assertIsNotNone(word, 'A readable word needs an underline range')
        return self.canvas.script[word[0]:word[1]]

    def test_chinese_words_are_cached_and_punctuation_is_not_a_word(self):
        self.assertEqual(self.selected_text(), '欢迎')
        self.canvas.highlight(4, animate=False)
        self.assertEqual(self.selected_text(), '窗口')
        self.canvas.highlight(6, animate=False)
        self.assertEqual(self.selected_text(), '自然')
        index = self.canvas._words
        self.canvas.set_script(self.text, 7)
        self.assertIs(self.canvas._words, index)

    def test_same_spoken_word_is_stable_and_cross_word_only_repaints_short_line(self):
        self.spoken(1)
        self.qt.processEvents()
        before = self.canvas.grab().toImage()
        count = len(self.canvas.paint_regions)
        self.spoken(2)
        self.qt.processEvents()
        self.assertEqual(len(self.canvas.paint_regions), count)
        self.assertEqual(self.canvas.grab().toImage(), before)
        self.assertEqual(self.selected_text(), '欢迎')
        count = len(self.canvas.paint_regions)
        self.spoken(3)
        self.qt.processEvents()
        self.assertEqual(self.selected_text(), '来到')
        self.assertGreater(len(self.canvas.paint_regions), count)
        self.assertLessEqual(self.canvas.paint_regions[-1].height(), 10)
        after = self.canvas.grab().toImage()
        glyph_height = int(self.canvas.visible_spans()[0]['line'].height())
        self.assertEqual(before.copy(0, 216, 720, glyph_height), after.copy(0, 216, 720, glyph_height))

    def test_spoken_end_keeps_last_read_character_on_anchor_and_manual_seek_is_distinct(self):
        self.canvas.set_script('自然' * 1000)
        following_row = next(span['start'] for span in self.canvas.visible_spans() if span['rect'].top() > 216)
        self.spoken(following_row)
        self.assertEqual(self.canvas.position, following_row)
        self.assertEqual(self.canvas._focus_position, following_row-1)
        span = next(s for s in self.canvas.visible_spans() if s['start'] <= following_row-1 < s['end'])
        self.assertEqual(span['rect'].top(), 216)
        self.canvas.highlight(following_row, animate=False)
        self.assertEqual(self.canvas._focus_position, following_row)
        self.assertEqual(self.canvas._word_range[0], following_row)

    def test_spoken_mode_survives_font_resize_hole_and_window_refresh(self):
        self.spoken(2)
        self.canvas.set_font_size(26)
        self.canvas.resize(600, 900)
        self.canvas.set_avoidance(True, [.36, .12, .28, .74])
        self.canvas.refresh_highlight(2)
        self.assertEqual(self.selected_text(), '欢迎')
        self.assertEqual(self.canvas._focus_position, 1)
        self.assertEqual(self.canvas.position, 2)
        self.canvas.highlight(2, animate=False)
        self.assertEqual(self.selected_text(), '来到')
        self.canvas.refresh_highlight(2)
        self.assertEqual(self.selected_text(), '来到')

    def test_long_word_underlines_split_across_camera_columns_and_rows(self):
        self.canvas.resize(480, 720)
        self.canvas.set_font_size(42)
        self.canvas.set_script('中华人民共和国，自然跟随。' * 100)
        self.canvas.set_avoidance(True, [.36, .12, .28, .74])
        segments = getattr(self.canvas, '_word_segments', [])
        self.assertGreater(len(segments), 2)
        self.assertGreater(len({round(rect.center().y()) for rect in segments}), 1)
        hole = self.canvas.avoidance_rect()
        for rect in segments:
            self.assertFalse(rect.intersects(hole))
            self.assertTrue(any(span['rect'].contains(rect) for span in self.canvas.visible_spans()))

    def test_emoji_utf16_and_ascii_words_have_intact_ranges(self):
        text = '😀朗读👨‍👩‍👧‍👦，AI1080p 自然。'
        self.canvas.set_script(text)
        for position, expected in ((0, '😀'), (1, '朗读'), (5, '👨‍👩‍👧‍👦'), (11, 'AI1080p')):
            with self.subTest(position=position):
                self.canvas.highlight(position, animate=False)
                self.assertEqual(self.selected_text(), expected)
                self.assertTrue(self.canvas._word_segments)
        self.spoken(3)
        self.assertEqual(self.selected_text(), '朗读')
        self.spoken(0)
        self.assertEqual(self.canvas._word_segments, [])

    def test_hidden_word_changes_do_not_start_animation_and_new_script_resets_range(self):
        self.spoken(2)
        self.canvas.hide()
        self.spoken(5)
        self.assertFalse(any(timer.isActive() for timer in self.canvas.findChildren(QTimer)))
        self.canvas.set_script('清楚表达。')
        self.assertEqual(self.selected_text(), '清楚')

    def test_spoken_start_and_eof_keep_last_word_at_anchor_without_punctuation(self):
        for end, expected in ((1, '欢迎'), (len(self.text), '跟随')):
            with self.subTest(end=end):
                self.spoken(end)
                self.assertEqual(self.selected_text(), expected)
                focus = self.canvas._focus_position
                current = next(s for s in self.canvas.visible_spans() if s['start'] <= focus < s['end'])
                self.assertEqual(current['rect'].top(), 216)
                self.assertTrue(self.canvas._word_segments)


if __name__ == '__main__':
    unittest.main()
