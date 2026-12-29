# SPDX-License-Identifier: GPL-3.0-only
"""Cached local dictionary word ranges for visual guidance, never ASR matching."""
# HFET | WarmU.World | source-fingerprint: 84c2718ef1cc4ca9add00f2f1e4edd12
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 84c2718ef1cc4ca9add00f2f1e4edd12"
from bisect import bisect_left, bisect_right
from functools import lru_cache
import logging
import tempfile
import unicodedata

import jieba


@lru_cache(maxsize=1)
def _tokenizer():
    jieba.setLogLevel(logging.WARNING)
    tokenizer = jieba.Tokenizer()
    tokenizer.tmp_dir = tempfile.gettempdir()
    tokenizer.initialize()
    for word in ('口播', '提词'):
        tokenizer.add_word(word)
    return tokenizer


class ScriptWordRanges:
    def __init__(self, text, grapheme_boundaries):
        self.length = len(text)
        self.ranges = []
        if text:
            for token, start, end in _tokenizer().tokenize(text, HMM=False):
                if not any(char.isalnum() or unicodedata.category(char).startswith('S') for char in token):
                    continue
                start = grapheme_boundaries[max(0, bisect_right(grapheme_boundaries, start)-1)]
                end = grapheme_boundaries[bisect_left(grapheme_boundaries, end)]
                if self.ranges and start < self.ranges[-1][1]:
                    # Jieba sees emoji code points separately; Qt knows the full
                    # joined grapheme. Merge only overlap, not adjacent real words.
                    self.ranges[-1] = (self.ranges[-1][0], max(end, self.ranges[-1][1]))
                else:
                    self.ranges.append((start, end))
        self.starts = [start for start, _ in self.ranges]

    def at(self, position, spoken=False):
        if not self.ranges or (spoken and position <= 0):
            return None
        position = max(0, min(self.length, position))-(1 if spoken else 0)
        index = bisect_right(self.starts, position)-1
        if spoken:
            return self.ranges[index] if index >= 0 else None
        if index >= 0 and position < self.ranges[index][1]:
            return self.ranges[index]
        return self.ranges[min(index+1, len(self.ranges)-1)]
