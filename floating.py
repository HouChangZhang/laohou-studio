# SPDX-License-Identifier: GPL-3.0-only
"""Native, resizable top-level windows; no additional camera is opened."""
# HFET | WarmU.World | source-fingerprint: b88b5942eca1477f85332d2ba2fbd9da
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | b88b5942eca1477f85332d2ba2fbd9da"
from PySide6.QtCore import Qt, QRect, QSize, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QCheckBox, QSizePolicy
from brand import app_icon, WINDOW_STYLE
from app_identity import APP_NAME


def recover_geometry(saved, screens):
    # Keep negative coordinates on monitors left/above the primary monitor.
    target = max(screens, key=lambda area: (area & saved).width() * (area & saved).height())
    if not any(area.intersects(saved) for area in screens):
        target = screens[0]
    w, h = min(saved.width(), target.width()), min(saved.height(), target.height()-40)
    return QRect(max(target.left(), min(saved.x(), target.right() - w + 1)),
                 max(target.top() + 32, min(saved.y(), target.bottom() - h + 1)), w, h)


class FloatingWindow(QWidget):
    placement_changed = Signal()

    def __init__(self, title, *, topmost=True):
        flags = Qt.WindowType.Window
        if topmost:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags)
        self.setWindowTitle(title)
        self.setWindowIcon(app_icon())
        self.setObjectName('floatingPanel')
        self.setStyleSheet(WINDOW_STYLE)
        self.topmost = QCheckBox('置顶')
        self.topmost.setChecked(topmost)
        self.topmost.toggled.connect(self.set_topmost)

    def set_topmost(self, on):
        geometry = self.geometry()
        visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        self.setGeometry(geometry)
        if visible:
            self.show()
        self.placement_changed.emit()

    def moveEvent(self, event):
        super().moveEvent(event)
        self.placement_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.placement_changed.emit()

    def closeEvent(self, event):
        self.hide()
        event.ignore()


class VideoSurface(QLabel):
    def __init__(self, text='打开预览后，画面会显示在这里'):
        super().__init__(text)
        self.original = None
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(120, 72)
        self.setStyleSheet('background: #0b1423; color: #8ba0bc; border-radius: 10px;')

    def set_frame(self, pixmap):
        self.original = QPixmap(pixmap)
        if self.isVisible() and not self.window().isMinimized():
            self.update()

    def sizeHint(self):
        # Video pixels never become a layout constraint, even for portrait input.
        return QSize(320, 180)

    def minimumSizeHint(self):
        return QSize(120, 72)

    def paintEvent(self, event):
        if self.original is None or self.original.isNull():
            super().paintEvent(event)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.palette().window())
        painter.drawRoundedRect(self.rect(), 10, 10)
        size = self.original.size().scaled(self.contentsRect().size(), Qt.AspectRatioMode.KeepAspectRatio)
        target = QRect(0, 0, size.width(), size.height())
        target.moveCenter(self.contentsRect().center())
        painter.drawPixmap(target, self.original, self.original.rect())


class PreviewWindow(FloatingWindow):
    record_requested = Signal()

    def __init__(self):
        super().__init__(f'{APP_NAME} · 独立录像预览', topmost=False)
        self.setStyleSheet(self.styleSheet() + '''
            QPushButton#record { background: #9c27b0; color: white; border: none;
                                font-size: 14px; padding: 11px 20px; border-radius: 8px; }
            QPushButton#record:hover { background: #b23cc4; }
            QPushButton#record:disabled { color: #b9a7c0; background: #51305b; }
        ''')
        self.setMinimumSize(400, 300)
        self.resize(800, 540)
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 12, 16, 12)
        row = QHBoxLayout()
        heading = QLabel('录像预览')
        heading.setStyleSheet('font-size: 16px; font-weight: 600; color: #e7f1ff;')
        row.addWidget(heading, 1)
        row.addWidget(self.topmost)
        box.addLayout(row)
        self.status = QLabel('预览未打开')
        self.status.setWordWrap(True)
        self.status.setStyleSheet('color: #9db4d1; font-size: 12px;')
        box.addWidget(self.status)
        self.video = VideoSurface()
        box.addWidget(self.video, 1)
        actions = QHBoxLayout()
        self.clock = QLabel('00:00')
        self.clock.setStyleSheet('font-size: 26px; font-weight: 600; color: #ffad35;')
        actions.addWidget(self.clock)
        actions.addStretch()
        self.record_button = QPushButton('●  开始录制')
        self.record_button.setObjectName('record')
        self.record_button.clicked.connect(self.record_requested)
        actions.addWidget(self.record_button)
        box.addLayout(actions)
        hint = QLabel('拖动标题栏移动 · 拖动边框缩放 · 收起窗口不会停止录制')
        hint.setWordWrap(True)
        hint.setStyleSheet('color: #8ba0bc; font-size: 11px;')
        box.addWidget(hint)

    def set_frame(self, pixmap):
        self.video.set_frame(pixmap)
