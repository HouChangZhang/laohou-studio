# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 0739dc55095b4f4d8fb5a9fbcf089ea7
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 0739dc55095b4f4d8fb5a9fbcf089ea7"
import unittest
from follow import ScriptFollower


class FollowingTests(unittest.TestCase):
    def test_plain_progress_and_original_punctuation(self):
        f = ScriptFollower('大家好，欢迎来到惠风。今天介绍新产品。')
        r = f.feed('大家好欢迎来到惠风', segment_id=1)
        self.assertEqual(r.position, 10)

    def test_misread_word_does_not_block_later_matching(self):
        f = ScriptFollower('今天给大家介绍一款新的产品，它可以帮助我们提高工作效率。')
        f.feed('今天给大家介错一款心的产平', segment_id=1)
        r = f.feed('它可以帮助我们提高工作效率', segment_id=2)
        self.assertEqual(r.position, 27)

    def test_skip_words_then_continue(self):
        f = ScriptFollower('今天我们先简单介绍一下产品功能，然后看看实际使用效果。')
        r = f.feed('今天我们介绍产品功能', segment_id=1)
        self.assertGreaterEqual(r.position, 15)
        r = f.feed('然后看看实际使用效果', segment_id=2)
        self.assertEqual(r.position, 26)

    def test_repeated_partial_does_not_jump_to_duplicate_sentence(self):
        f = ScriptFollower('欢迎来到惠风。欢迎来到惠风。感谢您的观看。')
        first = f.feed('欢迎来到惠风', segment_id=1).position
        for _ in range(8):
            self.assertEqual(f.feed('欢迎来到惠风', segment_id=1).position, first)
        self.assertEqual(first, 6)

    def test_repeat_sentence_in_new_segment_does_advance(self):
        f = ScriptFollower('欢迎来到惠风。欢迎来到惠风。感谢您的观看。')
        f.feed('欢迎来到惠风', final=True, segment_id=1)
        self.assertEqual(f.feed('欢迎来到惠风', segment_id=2).position, 13)

    def test_partial_revision_never_moves_back(self):
        f = ScriptFollower('欢迎来到惠风，今天我们介绍产品的使用方法。')
        a = f.feed('欢迎来到惠风今天我们介绍', segment_id=1).position
        self.assertGreater(a, 8)
        self.assertEqual(f.feed('欢迎来到惠风今天', segment_id=1).position, a)

    def test_unrelated_speech_and_silence_do_not_move(self):
        f = ScriptFollower('今天给大家介绍产品的使用方法，然后进行操作演示。')
        for s in ['', '啊', '现在天气晴朗我要出门吃饭', '今天到底几点去买菜']:
            self.assertEqual(f.feed(s, segment_id=1).position, 0)

    def test_homophones(self):
        f = ScriptFollower('欢迎来到惠风，我们今天一起学习。')
        self.assertEqual(f.feed('欢迎来到汇丰', segment_id=1).position, 6)

    def test_seek_starts_fresh_segment(self):
        f = ScriptFollower('欢迎来到惠风。接下来进行操作演示。最后感谢大家。')
        f.feed('接下来进行操作演示', segment_id=1)
        f.seek(0)
        self.assertEqual(f.feed('欢迎来到惠风', segment_id=1).position, 6)

    def test_empty_script_safe(self):
        self.assertEqual(ScriptFollower('').feed('欢迎大家', segment_id=1).position, 0)

    def test_arabic_number_spoken_chinese(self):
        f = ScriptFollower('售价是128元，欢迎大家选购。')
        self.assertEqual(f.feed('售价是一百二十八元', segment_id=1).position, 7)

    def test_complete_garbage_does_not_snap_to_end(self):
        f = ScriptFollower('这是第一段内容。第二段我们介绍产品功能。最后感谢大家观看。')
        for n in range(15):
            f.feed('呃那个什么这怎么回事', segment_id=n)
        self.assertEqual(f.position, 0)

    def test_provisional_mistake_does_not_skip_similar_next_sentence(self):
        f = ScriptFollower('今天介绍惠风，明天介绍家宝。')
        self.assertLessEqual(f.feed('今天介绍家宝', segment_id=1).position, 6)
        self.assertEqual(f.feed('今天介绍惠风', segment_id=1).position, 6)

    def test_two_exact_starting_characters_respond_without_waiting_for_third(self):
        f = ScriptFollower('欢迎来到惠风。')
        result = f.feed('欢迎', segment_id=1)
        self.assertEqual(result.position, 2)
        self.assertTrue(result.advanced)
        self.assertEqual(f.feed('欢迎来到惠风', segment_id=1).position, 6)

    def test_short_exact_words_respect_punctuation_and_seek_position(self):
        f = ScriptFollower('开场结束。今天，我们介绍产品。')
        f.seek(5)
        self.assertEqual(f.feed('今天', segment_id=2).position, 7)

    def test_short_words_do_not_search_ahead_or_accept_homophones(self):
        for script, heard in [('大家好，欢迎来到惠风。', '欢迎'), ('惠风口播现在开始。', '汇丰'),
                              ('欢迎来到惠风。', '欢送'), ('欢迎来到惠风。', '欢')]:
            with self.subTest(script=script, heard=heard):
                self.assertEqual(ScriptFollower(script).feed(heard, segment_id=1).position, 0)

    def test_two_character_partial_is_not_replayed_after_longer_result(self):
        f = ScriptFollower('欢迎欢迎来到惠风。')
        self.assertEqual(f.feed('欢迎', segment_id=1).position, 2)
        for _ in range(5):
            self.assertEqual(f.feed('欢迎', segment_id=1).position, 2)
        self.assertEqual(f.feed('欢迎欢迎来到惠风', segment_id=1).position, 8)
        self.assertEqual(f.feed('欢迎', segment_id=1).position, 8)

    def test_new_utterance_can_match_next_exact_short_phrase(self):
        f = ScriptFollower('欢迎，欢迎来到惠风。')
        self.assertEqual(f.feed('欢迎', final=True, segment_id=1).position, 2)
        self.assertEqual(f.feed('欢迎', segment_id=2).position, 5)

    def test_final_two_character_utterance_can_finish_short_script(self):
        f = ScriptFollower('谢谢。')
        self.assertEqual(f.feed('谢谢', final=True, segment_id=1).position, 2)


if __name__ == '__main__':
    unittest.main()
