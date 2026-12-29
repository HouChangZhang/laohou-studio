# SPDX-License-Identifier: GPL-3.0-only
"""Small truthful connection indicators beside the selected capture devices."""
# HFET | WarmU.World | source-fingerprint: f48564a8182d4d21bf1830aa1aa9e08b
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | f48564a8182d4d21bf1830aa1aa9e08b"
import math
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QProgressBar, QSizePolicy


def activity_state(kind, last_packet, now, level=0):
    if not last_packet:
        return 'checking', '等待画面' if kind == 'video' else '等待音频数据'
    if now-last_packet > 2:
        return 'stalled', '暂未收到画面' if kind == 'video' else '暂未收到音频数据'
    return 'live', ('画面正在更新' if kind == 'video' else ('有声音' if level > 1 else '暂无声音，连接正常'))


def preview_content_rect(actual, width, height):
    if not actual:
        return 0,0,width,height
    scale = min(width/actual[0], height/actual[1])
    # FFmpeg scale rounds positive half pixels up, unlike Python's round().
    w = max(1, min(width, math.floor(actual[0]*scale + 0.5)))
    h = max(1, min(height, math.floor(actual[1]*scale + 0.5)))
    return (width-w)//2, (height-h)//2, w, h


class DeviceStatus(QWidget):
    def __init__(self, audio=False):
        super().__init__()
        self.state = 'missing'
        self.audio = audio
        self.setMinimumWidth(150)
        self.setMaximumWidth(230)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        box = QVBoxLayout(self)
        box.setContentsMargins(6, 2, 2, 2)
        box.setSpacing(2)
        self.title = QLabel()
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setStyleSheet('color: #718096; font-size: 11px;')
        box.addWidget(self.title)
        box.addWidget(self.detail)
        self.meter = QProgressBar()
        self.meter.setRange(0,100)
        self.meter.setValue(0)
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(5)
        self.meter.setStyleSheet('QProgressBar { background: #e4eaf3; border: none; border-radius: 2px; } '
                                'QProgressBar::chunk { background: #01b301; border-radius: 2px; }')
        box.addWidget(self.meter)
        self.set_state('missing', '连接后刷新设备')

    def set_state(self, state, detail=''):
        self.state = state
        label, color = {
            'missing':('未发现','#8592a5'), 'found':('已发现 · 未打开','#718096'),
            'checking':('正在连接','#ad6800'), 'ready':('检测通过 · 待采集','#ad6800'),
            'live':('已连接','#278b3d'), 'stalled':('暂时无数据','#ad6800'),
            'error':('连接异常','#c73546'), 'stopped':('已停止','#718096')
        }.get(state, ('状态待确认','#718096'))
        self.title.setText('● ' + label)
        self.title.setStyleSheet(f'color: {color}; font-size: 12px; font-weight: 600;')
        self.detail.setText(detail)
        self.setToolTip(detail)
        self.meter.setVisible(self.audio and state in ('live','stalled'))
        if state != 'live':
            self.meter.setValue(0)

    def set_level(self, value):
        self.meter.setValue(max(0,min(100,int(value))))
