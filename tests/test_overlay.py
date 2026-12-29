# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: f8ad8da305614790abb3f9252d850687
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | f8ad8da305614790abb3f9252d850687"
import unittest
from overlay import to_qt_position, from_qt_position


class UnicodePromptTests(unittest.TestCase):
    def test_emoji_does_not_shift_highlight_or_click(self):
        self.assertEqual(to_qt_position('甲😀乙', 2), 3)
        self.assertEqual(from_qt_position('甲😀乙', 3), 2)


if __name__ == '__main__':
    unittest.main()
