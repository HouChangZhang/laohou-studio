# SPDX-License-Identifier: GPL-3.0-only
"""Reflow visible script around a fixed screen-space rectangle; never mask text."""
# HFET | WarmU.World | source-fingerprint: 0371a08f8de047c4bc11e455b17b4773
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 0371a08f8de047c4bc11e455b17b4773"
import math
from bisect import bisect_left, bisect_right
from collections import OrderedDict
from PySide6.QtCore import Qt, QRectF, QPointF, Signal, QTextBoundaryFinder, QElapsedTimer, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen, QRegion, QTextLayout, QTextOption
from PySide6.QtWidgets import QWidget
from word_ranges import ScriptWordRanges


def to_qt_position(text, index):
    return len(text[:index].encode('utf-16-le')) // 2


def from_qt_position(text, position):
    return len(text.encode('utf-16-le')[:position * 2].decode('utf-16-le', errors='ignore'))


class PromptCanvas(QWidget):
    sought = Signal(int)
    avoidance_changed = Signal()
    layout_warning = Signal(str)

    def __init__(self):
        super().__init__()
        self.script = ''
        self.position = self.start = 0
        self.avoidance_enabled = False
        self.avoidance = [.36, .18, .28, .78]
        self.editing = False
        self._drag = None
        self._pressed = None
        self._hover = ''
        self._spans = []
        self._boundaries = [0]
        self._words = ScriptWordRanges('', self._boundaries)
        self._word_range = None
        self._word_segments = []
        self._word_source = 'seek'
        self._shape_cache = OrderedDict()
        self._dirty = True
        self._focus_position = 0
        self._transition_progress = 1.
        self._transition_clock = QElapsedTimer()
        self._transition_timer = QTimer(self)
        self._transition_timer.setInterval(16)
        self._transition_timer.timeout.connect(self._advance_transition)
        self.warning = ''
        self._font = QFont('Microsoft YaHei', 32)
        self._measure_font()
        self.setMouseTracking(True)

    def set_script(self, text, position=0):
        self._stop_transition()
        if text != self.script:
            self.script, self.start = text, 0
            self._spans = []
            self._shape_cache.clear()
            self._dirty = True
            # Qt indexes UTF-16 units; the follower indexes Python characters.
            # Keep graphemes intact when a seek lands inside a joined emoji.
            finder = QTextBoundaryFinder(QTextBoundaryFinder.BoundaryType.Grapheme, text)
            self._boundaries = [0]
            py_pos = qt_pos = 0
            while (boundary := finder.toNextBoundary()) >= 0:
                while qt_pos < boundary:
                    qt_pos += 2 if ord(text[py_pos]) > 0xffff else 1
                    py_pos += 1
                self._boundaries.append(py_pos)
            self._words = ScriptWordRanges(text, self._boundaries)
        self.highlight(position, animate=False)

    def set_font_size(self, value):
        self._stop_transition()
        value = max(6, min(80, value))
        if value != self._font.pointSize():
            self._font = QFont('Microsoft YaHei', value)
            self._measure_font()
            self._shape_cache.clear()
            self._dirty = True
        self.refresh_highlight(self.position)

    def _measure_font(self):
        metrics = QFontMetricsF(self._font)
        self._row_height = math.ceil(metrics.height()*1.3)
        self._min_width = metrics.horizontalAdvance('国')*1.15
        # Leave enough room below the 30% line even at 80 pt in a short window.
        self.setMinimumHeight(max(120, math.ceil((self._row_height+11)/.70)))

    def set_avoidance(self, enabled, rectangle=None):
        self._stop_transition()
        previous = self.avoidance_enabled, self.avoidance[:]
        self.avoidance_enabled = bool(enabled)
        if rectangle is not None:
            x, y, w, h = [float(v) for v in rectangle]
            w, h = max(.08, min(.72, w)), max(.08, min(.98, h))
            self.avoidance = [max(0., min(1.-w, x)), max(0., min(1.-h, y)), w, h]
        changed = previous != (self.avoidance_enabled, self.avoidance)
        self._dirty = changed or self._dirty
        self.refresh_highlight(self.position)
        readable = any(right-left >= self._min_width
                       for left, right in self._regions(self._anchor_y(), self._row_height))
        if self.script.strip() and (not self._focus_on_anchor() or (changed and not readable)):
            self.avoidance_enabled, self.avoidance = previous
            self._dirty = True
            self.refresh_highlight(self.position)
            self._warn('避让区过宽，未应用这次调整。请减小字号、避让区宽度，或放大窗口。')

    def _warn(self, text):
        if text != self.warning:
            self.warning = text
            self.layout_warning.emit(text)

    def avoidance_rect(self):
        if not self.avoidance_enabled:
            return QRectF()
        x, y, w, h = self.avoidance
        return QRectF(x*self.width(), y*self.height(), w*self.width(), h*self.height())

    def _regions(self, y, row_height):
        margin = 14
        left, right = margin, self.width()-margin
        hole = self.avoidance_rect()
        if hole.isEmpty() or y+row_height <= hole.top()-12 or y >= hole.bottom()+12:
            return [(left, right)]
        # A saved hole can leave narrower gutters after a window resize. Scale
        # only the padding there, keeping a drawable column outside the camera.
        left_room = max(0., hole.left())
        right_room = max(0., self.width() - hole.right())
        return [(min(margin, left_room / 4), hole.left() - min(12, left_room / 4)),
                (hole.right() + min(12, right_room / 4), self.width() - min(margin, right_room / 4))]

    def _usable_regions(self, y):
        regions = self._regions(y, self._row_height)
        readable = [(left, right) for left, right in regions if right-left >= self._min_width]
        if readable:
            return readable
        # A later font/window change can make a previously accepted hole too wide.
        # Keep the current glyph visible in the widest column, with a clear warning;
        # explicit hole edits that create this state are still rejected above.
        widest = max(regions, key=lambda region: region[1]-region[0])
        return [widest] if widest[1] > widest[0] else []

    def _layout(self):
        p, y = self._focus_position, self._anchor_y()
        current = next((s for s in self._spans if s['start'] <= p < s['end']), None)
        start = min((s['start'] for s in self._spans
                     if current and s['rect'].top() == current['rect'].top()), default=p)
        anchor, after = self._row_forward(start, y)
        if not any(s['start'] <= p < s['end'] for s in anchor):
            start = self._cluster_start(p)
            anchor, after = self._row_forward(start, y)
        spans = anchor[:]
        before = start
        row_y = y-self._row_height
        while before > 0 and row_y >= 14:
            row, before = self._row_backward(before, row_y)
            spans[0:0] = row
            row_y -= self._row_height
        row_y = y+self._row_height
        while after < len(self.script) and row_y+self._row_height <= self.height()-10:
            row, after = self._row_forward(after, row_y)
            spans.extend(row)
            row_y += self._row_height
        self._spans = spans
        self.start = spans[0]['start'] if spans else start
        self._dirty = False

    def _anchor_y(self):
        return max(14, min(round(self.height()*.30), self.height()-10-self._row_height))

    def _cluster_start(self, position):
        return self._boundaries[max(0, bisect_right(self._boundaries, position)-1)]

    def _shape(self, start, width, stop=None):
        stop = len(self.script) if stop is None else stop
        end = min(stop, start+600)
        end = self._cluster_start(end)
        if end <= start and start < stop:
            end = self._boundaries[bisect_right(self._boundaries, start)]
        newline = self.script.find('\n', start, end)
        if newline >= 0:
            end = newline
        key = (start, end, round(width, 4))
        if key in self._shape_cache:
            self._shape_cache.move_to_end(key)
            return self._shape_cache[key]
        fragment = self.script[start:end]
        if not fragment:
            return None
        layout = QTextLayout(fragment, self._font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAnywhere)
        layout.setTextOption(option)
        layout.beginLayout()
        line = layout.createLine()
        line.setLineWidth(width)
        layout.endLayout()
        length = from_qt_position(fragment, line.textLength())
        shaped = {'start': start, 'end': start+length, 'layout': layout, 'line': line,
                  'text': fragment, 'scale_x': min(1., width/max(1., line.naturalTextWidth()))}
        self._shape_cache[key] = shaped
        if len(self._shape_cache) > 512:
            self._shape_cache.popitem(last=False)
        return shaped

    def _row_forward(self, position, y):
        spans = []
        for left, right in self._usable_regions(y):
            if position >= len(self.script):
                break
            if self.script[position] == '\n':
                position += 1
                break
            shaped = self._shape(position, right-left)
            if shaped is None:
                continue
            spans.append(dict(shaped, rect=QRectF(left, y, right-left, self._row_height)))
            position = shaped['end']
            if position < len(self.script) and self.script[position] == '\n':
                position += 1
                break
        return spans, position

    def _row_backward(self, end, y):
        # Consume a paragraph break only once; consecutive newlines retain blank rows.
        position = end-1 if end and self.script[end-1] == '\n' else end
        paragraph_start = self.script.rfind('\n', 0, position)+1
        spans = []
        for left, right in reversed(self._usable_regions(y)):
            if position <= paragraph_start:
                continue
            low = bisect_left(self._boundaries, max(paragraph_start, position-600))
            high = bisect_left(self._boundaries, position)-1
            # Find the earliest grapheme whose suffix fits this screen-space column.
            while low < high:
                middle = (low+high)//2
                shaped = self._shape(self._boundaries[middle], right-left, position)
                if shaped and shaped['end'] == position:
                    high = middle
                else:
                    low = middle+1
            shaped = self._shape(self._boundaries[low], right-left, position)
            if shaped is not None:
                spans.insert(0, dict(shaped, rect=QRectF(left, y, right-left, self._row_height)))
                position = shaped['start']
        return spans, position

    def _focus_on_anchor(self):
        return any(s['start'] <= self._focus_position < s['end']
                   and s['rect'].top() == self._anchor_y() for s in self._spans)

    def highlight(self, position, animate=True):
        self._word_source = 'seek'
        self._highlight(position, animate)

    def highlight_spoken(self, end, animate=True):
        # The follower reports the exclusive raw end. Keep its progress value but
        # anchor the last actually recognized character, not the next unread one.
        self._word_source = 'spoken'
        self._highlight(end, animate)

    def refresh_highlight(self, position):
        if position != self.position:
            self._word_source = 'seek'
        self._highlight(position, animate=False)

    def _highlight(self, position, animate=True):
        old_position = self.position
        old_word = self._word_range
        geometry_changed = self._dirty
        had_text = bool(self._spans)
        self.position = max(0, min(len(self.script), position))
        spoken = self._word_source == 'spoken'
        self._word_range = self._words.at(self.position, spoken=spoken)
        p = min(self.position-(1 if spoken and self.position else 0), max(0, len(self.script)-1))
        if spoken and self._word_range:
            p = min(p, self._word_range[1]-1)
        while p < len(self.script)-1 and self.script[p].isspace():
            p += 1
        while p > 0 and self.script[p].isspace():
            p -= 1
        self._focus_position = self._cluster_start(p)
        changed_row = self._dirty or not self._focus_on_anchor()
        if changed_row:
            self._layout()
            if (animate and not geometry_changed and had_text and self.position > old_position
                    and self.isVisible() and not self.window().isMinimized()):
                self._transition_progress = 0.
                self._transition_clock.start()
                self._transition_timer.start()
            else:
                self._stop_transition()
        elif not animate:
            self._stop_transition()
        warning = ''
        if self.script.strip():
            if not self._focus_on_anchor():
                warning = '当前字号和避让区留不下文字。请减小字号、缩窄避让区，或放大窗口。'
            elif not any(right-left >= self._min_width for left, right in
                         self._regions(self._anchor_y(), self._row_height)):
                warning = '避让区两侧过窄，文字已临时压缩。请缩窄避让区或放大窗口。'
        self._warn(warning)
        if changed_row or old_word != self._word_range:
            self._refresh_word_segments(repaint=not changed_row)
        if changed_row and self.isVisible():
            self.update()

    def _refresh_word_segments(self, repaint):
        previous = self._word_segments
        segments = []
        if self._word_range is not None:
            for span in self._spans:
                start = max(span['start'], self._word_range[0])
                end = min(span['end'], self._word_range[1])
                if start >= end:
                    continue
                first = span['line'].cursorToX(to_qt_position(span['text'], start-span['start']))[0]
                last = span['line'].cursorToX(to_qt_position(span['text'], end-span['start']))[0]
                left = span['rect'].left()+min(first, last)*span['scale_x']
                right = span['rect'].left()+max(first, last)*span['scale_x']
                inset = min(1.5, (right-left)/5)
                y = span['rect'].top()+min(span['rect'].height()-2, span['line'].height()+1.5)
                segments.append(QRectF(left+inset, y-1.2, max(0., right-left-2*inset), 2.4))
        self._word_segments = segments
        if repaint and previous != segments and self.isVisible() and not self.window().isMinimized():
            region = QRegion()
            for rect in previous+segments:
                region |= QRegion(rect.adjusted(-3, -2, 3, 2).toAlignedRect())
            self.update(region)

    def _stop_transition(self):
        active = self._transition_timer.isActive()
        self._transition_timer.stop()
        self._transition_progress = 1.
        if active and self.isVisible():
            self.update(self._marker_rect())

    def _marker_rect(self):
        return QRectF(0, self._anchor_y()-3, self.width(), self._row_height+3).toAlignedRect()

    def _advance_transition(self):
        if not self.isVisible() or self.window().isMinimized():
            self._stop_transition()
            return
        fraction = min(1., self._transition_clock.elapsed()/140.)
        self._transition_progress = 1.-(1.-fraction)**2
        if fraction == 1.:
            self._transition_timer.stop()
        self.update(self._marker_rect())

    def visible_spans(self):
        return self._spans

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        anchor_y = self._anchor_y()
        if self._focus_on_anchor():
            # Text takes its new screen-space layout immediately. Only this subtle
            # marker fades in; moving glyphs would cross the fixed camera hole.
            band = QColor('#75b5e8')
            band.setAlpha(round(12+8*self._transition_progress))
            line = QColor('#7db9e9')
            line.setAlpha(round(90+50*self._transition_progress))
            for left, right in self._usable_regions(anchor_y):
                rect = QRectF(left-3, anchor_y-2, right-left+6, self._row_height-4)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(band)
                painter.drawRoundedRect(rect, 5, 5)
                painter.setPen(QPen(line, 1.))
                painter.drawLine(QPointF(left, rect.bottom()), QPointF(right, rect.bottom()))
        for span in self._spans:
            # All of the current row and every future row use the same bright text.
            # Only completed rows soften, once per row, never character by character.
            painter.setPen(QColor('#a9b8cc' if span['rect'].top() < anchor_y else '#f4f7fb'))
            painter.save()
            painter.translate(span['rect'].topLeft())
            # A joined emoji is one indivisible glyph, sometimes wider than a column.
            # Fit that glyph inside its region instead of painting under the camera.
            painter.scale(span['scale_x'], 1.)
            span['layout'].draw(painter, QPointF())
            painter.restore()
        word_pen = QPen(QColor('#dfc38b'), 2.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(word_pen)
        for rect in self._word_segments:
            painter.drawLine(QPointF(rect.left(), rect.center().y()), QPointF(rect.right(), rect.center().y()))
        hole = self.avoidance_rect()
        if not hole.isEmpty():
            # All text has already flowed around it. This is only a positioning guide.
            active = bool(self._hover or self._drag)
            painter.setPen(QPen(QColor('#9c27b0' if active else '#52627b'), 2,
                                Qt.PenStyle.DashLine if active else Qt.PenStyle.SolidLine))
            painter.setBrush(QColor('#0b1423'))
            painter.drawRoundedRect(hole.adjusted(1, 1, -1, -1), 8, 8)
            if active:
                painter.setPen(QColor('#b6c5dc'))
                painter.setFont(QFont('Microsoft YaHei UI', 10))
                painter.drawText(hole.adjusted(8, 8, -8, -8), Qt.AlignmentFlag.AlignCenter,
                                 '摄像头避让区\n拖动移动 · 边角缩放')
                for point in (hole.topLeft(), hole.topRight(), hole.bottomLeft(), hole.bottomRight()):
                    painter.fillRect(QRectF(point.x()-4, point.y()-4, 8, 8), QColor('#ff9800'))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._stop_transition()
        self._dirty = True
        self.refresh_highlight(self.position)

    def hideEvent(self, event):
        self._stop_transition()
        super().hideEvent(event)

    def _hole_hit(self, point):
        hole = self.avoidance_rect()
        if hole.isEmpty() or not hole.adjusted(-8, -8, 8, 8).contains(point):
            return ''
        horizontal = 'left' if abs(point.x()-hole.left()) <= 8 else 'right' if abs(point.x()-hole.right()) <= 8 else ''
        vertical = 'top' if abs(point.y()-hole.top()) <= 8 else 'bottom' if abs(point.y()-hole.bottom()) <= 8 else ''
        return '_'.join(part for part in (vertical, horizontal) if part) or 'move'

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._stop_transition()
        point = event.position()
        self._pressed = point
        hit = self._hole_hit(point)
        if hit:
            self._drag = (hit, point, self.avoidance[:])
        event.accept()

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            kind, began, old = self._drag
            delta = event.position()-began
            x, y, w, h = old
            if kind == 'move':
                x, y = x+delta.x()/self.width(), y+delta.y()/self.height()
            else:
                right, bottom = x+w, y+h
                if 'left' in kind:
                    x = max(0., right-.72, min(right-.08, x+delta.x()/self.width()))
                if 'right' in kind:
                    right = min(1., x+.72, max(x+.08, right+delta.x()/self.width()))
                if 'top' in kind:
                    y = max(0., bottom-.98, min(bottom-.08, y+delta.y()/self.height()))
                if 'bottom' in kind:
                    bottom = min(1., y+.98, max(y+.08, bottom+delta.y()/self.height()))
                w, h = right-x, bottom-y
            self.set_avoidance(True, [x, y, w, h])
        else:
            self._hover = self._hole_hit(event.position())
            cursor = {'move': Qt.CursorShape.SizeAllCursor,
                      'left': Qt.CursorShape.SizeHorCursor, 'right': Qt.CursorShape.SizeHorCursor,
                      'top': Qt.CursorShape.SizeVerCursor, 'bottom': Qt.CursorShape.SizeVerCursor,
                      'top_left': Qt.CursorShape.SizeFDiagCursor, 'bottom_right': Qt.CursorShape.SizeFDiagCursor,
                      'top_right': Qt.CursorShape.SizeBDiagCursor, 'bottom_left': Qt.CursorShape.SizeBDiagCursor}
            self.setCursor(cursor.get(self._hover, Qt.CursorShape.PointingHandCursor))
        self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        pressed, self._pressed = self._pressed, None
        if self._drag is not None:
            self._drag = None
            self.avoidance_changed.emit()
            self.update()
            return
        if pressed is None or (event.position()-pressed).manhattanLength() > 8 or self._hole_hit(event.position()):
            return
        for span in self._spans:
            if span['rect'].contains(event.position()):
                x = (event.position().x()-span['rect'].left())/span['scale_x']
                offset = from_qt_position(span['text'], span['line'].xToCursor(x))
                self.sought.emit(self._cluster_start(min(span['end'], span['start']+offset)))
                break

    def leaveEvent(self, event):
        self._hover = ''
        self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event):
        if not self._spans:
            return
        position = max(0, min(len(self.script)-1, self.position + (-20 if event.angleDelta().y() > 0 else 20)))
        self.highlight(position, animate=False)
        self.sought.emit(position)
        event.accept()
