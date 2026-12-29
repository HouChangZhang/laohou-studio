# SPDX-License-Identifier: GPL-3.0-only
"""Forward-only, error-tolerant alignment of Chinese ASR hypotheses to a script."""
# HFET | WarmU.World | source-fingerprint: f5d978b5188247a4bcbc5a849fa4d73d
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | f5d978b5188247a4bcbc5a849fa4d73d"
from dataclasses import dataclass
import bisect
import re
import unicodedata
from pypinyin import lazy_pinyin


def chinese_number(digits: str) -> str:
    if len(digits) > 4 or (len(digits) > 1 and digits[0] == '0'):
        return ''.join('零一二三四五六七八九'[int(c)] for c in digits)
    n = int(digits)
    if n == 0:
        return '零'
    s = ''
    pending_zero = False
    for divisor, unit in ((1000, '千'), (100, '百'), (10, '十'), (1, '')):
        v, n = divmod(n, divisor)
        if v:
            if pending_zero:
                s += '零'
            s += '零一二三四五六七八九'[v] + unit
            pending_zero = False
        elif s and n:
            pending_zero = True
    return s[1:] if s.startswith('一十') else s


def normalize(text: str):
    chars, positions = [], []
    for m in re.finditer(r'[0-9]+|.', text, re.S):
        token = m.group()
        if token.isascii() and token.isdigit():
            for c in chinese_number(token):
                chars.append(c)
                positions.append(m.end())
        else:
            for c in unicodedata.normalize('NFKC', token).lower():
                if c.isalnum():
                    chars.append(c)
                    positions.append(m.end())
    norm = ''.join(chars)
    return norm, positions, lazy_pinyin(norm, errors=lambda s: list(s))


@dataclass(frozen=True)
class FollowResult:
    position: int
    confidence: float
    advanced: bool


class ScriptFollower:
    def __init__(self, script: str):
        self.script = script
        self.text, self.raw_ends, self.sounds = normalize(script)
        self.cursor = 0
        self.position = 0
        self.segment = None
        self.anchor = 0
        self.last = None

    def seek(self, raw_position: int):
        self.position = max(0, min(len(self.script), raw_position))
        self.cursor = bisect.bisect_right(self.raw_ends, self.position)
        self.anchor = self.cursor
        self.segment = None
        self.last = None

    def feed(self, hypothesis: str, final: bool = False, segment_id=None) -> FollowResult:
        spoken, _, sounds = normalize(hypothesis)
        if not self.text or len(spoken) < 2:
            return FollowResult(self.position, 0.0, False)
        sid = segment_id if segment_id is not None else 0
        if self.segment != sid:
            self.segment = sid
            self.anchor = self.cursor
            self.last = None
        if spoken == self.last:
            return FollowResult(self.position, 1.0, False)
        self.last = spoken
        if len(spoken) == 2:
            # An exact prefix at this utterance's fixed anchor is already enough
            # evidence to follow. Never search ahead or fuzzily match short words.
            end = self.anchor + 2
            if self.text[self.anchor:end] != spoken:
                return FollowResult(self.position, 0.0, False)
            old = self.position
            if end > self.cursor:
                self.cursor = end
                self.position = self.raw_ends[end - 1]
            return FollowResult(self.position, 1.0, self.position > old)
        # The anchor is fixed for the entire ASR segment, including revisions.
        # Only a recognizer segment boundary establishes a fresh forward search.
        trim = max(0, len(spoken) - 70)
        spoken, sounds = spoken[trim:], sounds[trim:]
        left = max(0, self.anchor + trim - 4)
        right = min(len(self.text), max(self.cursor + 140, self.anchor + trim + len(spoken) + 100))
        target, target_sounds = self.text[left:right], self.sounds[left:right]
        if not target:
            return FollowResult(self.position, 0.0, False)
        # Semi-global edit distance: no cost for unmatched script before speech.
        previous = [0.0] * (len(target) + 1)
        starts = list(range(len(target) + 1))
        for i, c in enumerate(spoken, 1):
            row, row_starts = [float(i)], [0]
            for j, t in enumerate(target, 1):
                cost = 0.0 if c == t else (0.18 if sounds[i - 1] == target_sounds[j - 1] else 1.0)
                options = (
                    (previous[j - 1] + cost, starts[j - 1]),
                    (previous[j] + 0.9, starts[j]),
                    (row[j - 1] + 0.45, row_starts[j - 1]),
                )
                best, start = min(options, key=lambda x: x[0])
                row.append(best)
                row_starts.append(start)
            previous, starts = row, row_starts
        candidates = []
        for j in range(1, len(target) + 1):
            end, start = left + j, left + starts[j]
            if end <= self.anchor:
                continue
            confidence = max(0.0, 1.0 - previous[j] / len(spoken))
            distance = abs(start - (self.anchor + trim))
            # Distant coincidences require a longer and substantially better match.
            threshold = 0.64 if distance < 35 else 0.78
            if len(spoken) <= 4:
                threshold = 0.88
            if confidence < threshold or (distance > 35 and len(spoken) < 6):
                continue
            # A short provisional hypothesis often substitutes the name in a
            # repeated sentence. Prefer a plausible nearby match until the
            # segment becomes longer or final, rather than irreversibly skipping.
            weight = 0.035 if not final and len(spoken) <= 12 else 0.0025
            score = confidence - min(distance * weight, 0.5 if weight > 0.01 else 0.23)
            candidates.append((score, -distance, -end, end, confidence))
        if not candidates:
            return FollowResult(self.position, 0.0, False)
        *_, end, confidence = max(candidates)
        old = self.position
        if end > self.cursor:
            self.cursor = end
            self.position = self.raw_ends[end - 1]
        return FollowResult(self.position, confidence, self.position > old)
