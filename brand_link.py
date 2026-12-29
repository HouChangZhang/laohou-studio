# SPDX-License-Identifier: GPL-3.0-only
"""Four-color footer and offline source information."""
# HFET | WarmU.World | source-fingerprint: 997a96ad4b04400886fd84cd2f736d5b
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 997a96ad4b04400886fd84cd2f736d5b"
import math
from pathlib import Path
import sys

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QDialog, QDialogButtonBox, QSizePolicy,
                               QTabWidget, QTextBrowser, QVBoxLayout)

from brand import GREEN, BLUE, ORANGE, PURPLE


class SourceDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('老侯的口播台 · 开源说明')
        self.resize(760, 560)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        # PyInstaller places read-only resources in _internal. Source checkouts
        # keep the same files beside this module.
        root = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
        for label, name in (('项目说明', 'README.md'), ('开源许可', 'LICENSE'),
                            ('第三方组件', 'THIRD_PARTY.md')):
            view = QTextBrowser()
            view.setOpenLinks(name == 'THIRD_PARTY.md')
            view.setOpenExternalLinks(name == 'THIRD_PARTY.md')
            try:
                content = (root / name).read_text(encoding='utf-8')
            except (OSError, UnicodeError):
                content = (f'此副本缺少可读取的 {name}。请重新完整解压下载的源码或重新构建应用。\n\n'
                           '项目自有程序源码采用 GNU GPL 第 3 版（GPL-3.0-only）。'
                           '依赖、模型和品牌标识的范围见完整源码包说明。')
                view.setPlainText(content)
            else:
                if name.endswith('.md'):
                    view.setMarkdown(content)
                else:
                    view.setPlainText(content)
            self.tabs.addTab(view, label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText('关闭')
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)


class SourceLink(QAbstractButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setText('开源说明')
        self.setAccessibleName('开源说明')
        self.setToolTip('查看本地项目说明和开源许可证')
        self.dialog = None
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.phase = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(80)
        self.timer.timeout.connect(self._animate)
        self.clicked.connect(self.open_source_notes)

    def open_source_notes(self):
        if self.dialog is None:
            self.dialog = SourceDialog(self.window())
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def sizeHint(self):
        return QSize(170, 30)

    def _animate(self):
        self.phase = (self.phase + 0.16) % math.tau
        self.update()

    def _sync_animation(self):
        if self.isVisible() and not self.window().isMinimized():
            self.timer.start()
        else:
            self.timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        self.window().installEventFilter(self)
        self._sync_animation()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def eventFilter(self, watched, event):
        if watched is self.window() and event.type() == QEvent.Type.WindowStateChange:
            self._sync_animation()
        return super().eventFilter(watched, event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        for index, color in enumerate((GREEN, BLUE, ORANGE, PURPLE)):
            height = 9 + 5 * (0.5 + 0.5 * math.sin(self.phase + index * 0.7))
            painter.setBrush(QColor(color))
            painter.drawRoundedRect(QRectF(8 + index * 7, (self.height() - height) / 2, 4, height), 2, 2)
        font = self.font()
        font.setPixelSize(14)
        font.setBold(True)
        font.setUnderline(self.underMouse())
        painter.setFont(font)
        painter.setPen(QColor('#354e71'))
        painter.drawText(self.rect().adjusted(43, 0, -5, 0), Qt.AlignmentFlag.AlignVCenter, self.text())
        if self.hasFocus():
            painter.setPen(QPen(QColor(BLUE), 1, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -2, -2), 5, 5)
