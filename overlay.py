# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 8036534c61854d62a14784e2eeb9c1d5
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 8036534c61854d62a14784e2eeb9c1d5"
from PySide6.QtCore import Qt, Signal, QRect, QSize, QEvent
from PySide6.QtWidgets import QLayout, QVBoxLayout, QLabel, QPushButton, QProgressBar, QWidget
from app_identity import APP_NAME
from floating import FloatingWindow
from prompt_canvas import PromptCanvas, to_qt_position, from_qt_position


class _WrappingRow(QLayout):
    """Keep native controls at their natural size and wrap at control boundaries."""
    def __init__(self, spacing, right_group=None):
        super().__init__()
        self._items = []
        self._right_group = right_group
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < self.count() else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < self.count() else None

    def sizeHint(self):
        sizes = [item.sizeHint() for item in self._items]
        return QSize(sum(s.width() for s in sizes) + self.spacing() * max(0, len(sizes)-1),
                     max((s.height() for s in sizes), default=0))

    def minimumSize(self):
        size = QSize(0, 0)
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(width)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect.width(), rect)

    def _arrange(self, width, rect=None):
        sizes = [item.sizeHint().expandedTo(item.minimumSize()) for item in self._items]
        gap = self.spacing()
        y, start = 0, 0
        while start < len(sizes):
            end, used, height = start, 0, 0
            while end < len(sizes):
                step = sizes[end].width() + (gap if end > start else 0)
                if end > start and used + step > width:
                    break
                if end == self._right_group and start < end:
                    group = sum(s.width() + gap for s in sizes[end:])
                    if used + group > width:
                        break
                used += step
                height = max(height, sizes[end].height())
                end += 1
            if rect is not None:
                x = rect.x()
                for i in range(start, end):
                    if self._right_group is not None and i == max(start, self._right_group):
                        x += max(0, width - used)
                    size = sizes[i]
                    self._items[i].setGeometry(QRect(x, rect.y()+y+(height-size.height())//2,
                                                     size.width(), size.height()))
                    x += size.width() + gap
            y += height + (gap if end < len(sizes) else 0)
            start = end
        return y


class PromptWindow(FloatingWindow):
    sought = Signal(int)
    record_requested = Signal()
    size_changed = Signal(int)
    avoidance_changed = Signal()

    def __init__(self):
        super().__init__(f'{APP_NAME} · 独立语音提词')
        self.setMinimumHeight(300)
        self.resize(820, 650)
        self.script, self.position, self.font_size = '', 0, 32
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 12, 12, 10)
        bar = _WrappingRow(5, right_group=3)
        self.clock = QLabel('00:00')
        self.clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.clock.setAccessibleName('录制时长')
        bar.addWidget(self.clock)
        self.state = QLabel('○ 跟随已暂停')
        self.state.setToolTip('按 F8 暂停或继续语音跟随')
        self.following = False
        bar.addWidget(self.state)
        mic = QWidget()
        audio = QVBoxLayout(mic)
        audio.setContentsMargins(0, 0, 0, 0)
        audio.setSpacing(1)
        audio.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.mic_label = QLabel()
        self.mic_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mic_label.setFixedHeight(13)
        self.mic_label.setStyleSheet('color: #c2d1e3; font-size: 10px;')
        self.mic_meter = QProgressBar()
        self.mic_meter.setRange(0, 100)
        self.mic_meter.setFixedSize(36, 5)
        self.mic_meter.setTextVisible(False)
        self.mic_meter.setAccessibleName('麦克风输入电平')
        self.mic_meter.setStyleSheet('QProgressBar { background: #3b4d64; border: none; border-radius: 2px; }'
                                    'QProgressBar::chunk { background: #66db90; border-radius: 2px; }')
        audio.addWidget(self.mic_label)
        audio.addWidget(self.mic_meter, 0, Qt.AlignmentFlag.AlignHCenter)
        bar.addWidget(mic)
        bar.addWidget(self.topmost)
        home = QPushButton('回到开头')
        home.setObjectName('promptHome')
        home.setToolTip('回到稿首（F7）')
        home.setStyleSheet('QPushButton { color: #ffe0a2; padding: 5px 6px; }')
        home.clicked.connect(lambda: self.sought.emit(0))
        bar.addWidget(home)
        self.record_button = QPushButton('停止并保存')
        self.record_button.setObjectName('promptRecord')
        self.record_button.setEnabled(False)
        self.record_button.setStyleSheet('QPushButton { background: #87369b; color: white; padding: 5px 6px; }'
                                        'QPushButton:hover { background: #9c42af; }'
                                        'QPushButton:disabled { background: #273548; color: #94a4ba; }')
        self.record_button.clicked.connect(self.record_requested)
        bar.addWidget(self.record_button)
        box.addLayout(bar)
        actions = _WrappingRow(6)
        for label, fn in [('A−', lambda: self.change_font(-2)), ('A＋', lambda: self.change_font(2))]:
            button = QPushButton(label)
            button.clicked.connect(fn)
            actions.addWidget(button)
        self.avoid_button = QPushButton('摄像头避让')
        self.avoid_button.setCheckable(True)
        self.avoid_button.toggled.connect(self._toggle_avoidance)
        actions.addWidget(self.avoid_button)
        box.addLayout(actions)
        self.canvas = PromptCanvas()
        self.canvas.sought.connect(self.sought)
        self.canvas.avoidance_changed.connect(self.avoidance_changed)
        self.canvas.layout_warning.connect(self.show_layout_warning)
        box.addWidget(self.canvas, 1)
        hint = QLabel('标题栏移动 · 边框缩放 · 点击文字定位 · 避让区可直接拖动、拖边角缩放')
        self.hint = hint
        hint.setWordWrap(True)
        hint.setStyleSheet('color: #8ba0bc; font-size: 11px;')
        box.addWidget(hint)
        # Reserve the longer active label so the controls stay under the pointer.
        self.record_button.ensurePolished()
        self.record_button.setMinimumWidth(self.record_button.sizeHint().width())
        self.set_recording_state('idle', '00:00')
        self.set_audio_level('stopped', 0)
        self.set_background(90)

    def show_layout_warning(self, text):
        self.hint.setText(text or '标题栏移动 · 边框缩放 · 点击文字定位 · 避让区可直接拖动、拖边角缩放')
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet('color: #ffb44d; font-size: 11px;' if text else 'color: #8ba0bc; font-size: 11px;')

    def set_background(self, value):
        # Keep native title bar and normal mouse hit testing at every opacity.
        self.setWindowOpacity(max(.35, min(1., value/100.)))

    def change_font(self, delta):
        self.set_font_size(self.font_size+delta)
        self.size_changed.emit(self.font_size)

    def set_font_size(self, value):
        self.font_size = max(6, min(80, value))
        self.canvas.set_font_size(self.font_size)

    def set_script(self, text, position=0):
        self.script = text
        self.position = max(0, min(len(text), position))
        self.canvas.set_script(text, position)

    def set_following(self, on):
        self.following = on
        self._set_follow_label()
        self.state.setStyleSheet('color: #62d968;' if on else 'color: #b6c5dc;')

    def _set_follow_label(self):
        if self.width() < 575:
            self.state.setText('● 跟随中' if self.following else '○ 已暂停')
        else:
            self.state.setText('● 正在听你说话' if self.following else '○ 跟随已暂停')

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._set_follow_label()
        self._fit_wrapped_height()

    def event(self, event):
        handled = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest and self.isVisible():
            self._fit_wrapped_height()
        return handled

    def _fit_wrapped_height(self):
        # Width belongs to the user. Ask for extra height only if the controls,
        # selected type size and footer would otherwise overlap.
        minimum = max(300, self.layout().minimumHeightForWidth(self.width()))
        if minimum != self.minimumHeight():
            self.setMinimumHeight(minimum)

    def set_recording_state(self, state, elapsed):
        self.recording_state = state
        label, hint, description, color = {
            'idle': ('开始录制', '开始录制（F9）', '录制时长', '#a9b9cc'),
            'preparing': ('准备录制…', '正在准备画面和声音', '正在准备录制', '#f1c177'),
            'recording': ('停止并保存', '停止本次录制并保存视频（F6 或 F9）', '正在录制', '#ffb5aa'),
            'saving': ('正在保存…', '正在保存本次录像', '正在保存视频', '#f1c177'),
        }[state]
        self.record_button.setText(label)
        self.record_button.setToolTip(hint)
        self.clock.setToolTip(description)
        self.clock.setStyleSheet(f'color: {color}; font-weight: 700; padding: 0 2px;')
        self.set_elapsed(elapsed)

    def set_elapsed(self, elapsed):
        text = ('● ' if self.recording_state == 'recording' else '') + elapsed
        if text != self.clock.text():
            self.clock.setText(text)

    def set_audio_level(self, state, level):
        if state == 'live':
            label, detail = ('收音', '已收到麦克风声音') if level > 1 else ('安静', '麦克风已连接，当前声音很小')
        elif state == 'stalled':
            label, detail = '无信号', '暂未收到麦克风音频数据'
        else:
            label, detail = '待收音', '正在等待麦克风音频' if state == 'checking' else '麦克风采集已关闭'
        if self.mic_label.toolTip() != detail:
            self.mic_label.setText(label)
            self.mic_label.setToolTip(detail)
            self.mic_meter.setToolTip(detail)
        self.mic_meter.setValue(level if state == 'live' else 0)

    def highlight(self, position, animate=True):
        self.position = max(0, min(len(self.script), position))
        self.canvas.highlight(self.position, animate=animate)

    def highlight_spoken(self, end, animate=True):
        self.position = max(0, min(len(self.script), end))
        self.canvas.highlight_spoken(self.position, animate=animate)

    def refresh_highlight(self, position):
        self.position = max(0, min(len(self.script), position))
        self.canvas.refresh_highlight(self.position)

    def set_avoidance(self, enabled, rectangle=None):
        self.canvas.set_avoidance(enabled, rectangle)
        self.avoid_button.blockSignals(True)
        self.avoid_button.setChecked(self.canvas.avoidance_enabled)
        self.avoid_button.blockSignals(False)

    def _toggle_avoidance(self, enabled):
        self.set_avoidance(enabled)
        self.avoidance_changed.emit()


