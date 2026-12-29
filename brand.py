# SPDX-License-Identifier: GPL-3.0-only
"""惠风四色：取自正式品牌素材中的实色。矢量图标随程序生成。"""
# HFET | WarmU.World | source-fingerprint: 3253997d6313407a8aaaaa9c9a096b1a
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 3253997d6313407a8aaaaa9c9a096b1a"
from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

GREEN, BLUE, ORANGE, PURPLE = '#01b301', '#2196f3', '#ff9800', '#9c27b0'
LOGO_SVG = '''<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">
<rect x="8" y="8" width="496" height="496" rx="116" fill="#142235"/>
<g fill="none" stroke-width="30" stroke-linecap="round" stroke-linejoin="round">
<path d="M97 212V139Q97 97 139 97H212" stroke="#01b301"/>
<path d="M300 97H373Q415 97 415 139V212" stroke="#2196f3"/>
<path d="M97 300V373Q97 415 139 415H212" stroke="#ff9800"/>
<path d="M300 415H373Q415 415 415 373V300" stroke="#9c27b0"/>
</g>
<path d="M274 193Q267 189 267 200V312Q267 323 277 317L352 264Q363 256 352 248Z" fill="white"/>
<g stroke="white" stroke-width="18" stroke-linecap="round"><path d="M164 210H222"/><path d="M164 256H222"/><path d="M164 302H207"/></g>
</svg>'''


def logo_image(size=256):
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(LOGO_SVG.encode())).render(painter)
    painter.end()
    return image


def app_icon():
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(logo_image(size)))
    return icon


WINDOW_STYLE = '''
QWidget { font-family: 'Microsoft YaHei UI'; font-size: 12px; color: #dce6f5; }
QWidget#floatingPanel { background: #111d2f; }
QLabel, QCheckBox { background: transparent; }
QPushButton { color: #e9effa; background: #253650; border: 1px solid #344966; border-radius: 6px; padding: 7px 11px; }
QPushButton:hover { background: #334f74; border-color: #2196f3; }
QPushButton:checked { background: #71308a; border-color: #9c27b0; }
QPushButton#record { background: #9c27b0; color: white; font-weight: 600; }
QSpinBox { background: #21344e; color: white; border: 1px solid #496180; padding: 5px; }
'''
