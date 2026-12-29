# SPDX-License-Identifier: GPL-3.0-only
"""Native, non-modal help with readable topics and remembered placement."""
# HFET | WarmU.World | source-fingerprint: 553405579f9d48a68c38ccb0a51a8e05
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 553405579f9d48a68c38ccb0a51a8e05"
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QTabWidget, QVBoxLayout, QWidget)

from app_identity import APP_NAME
from brand import app_icon, logo_image


class HelpDialog(QDialog):
    placement_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle(f'{APP_NAME} · 使用帮助')
        self.setWindowIcon(app_icon())
        self.setObjectName('helpWindow')
        self.resize(820, 650)
        self.setMinimumSize(640, 380)
        self.setStyleSheet('''
            QWidget { font-family: 'Microsoft YaHei UI'; font-size: 13px; color: #263952; }
            QDialog#helpWindow { background: #f3f6fb; }
            QLabel { background: transparent; }
            QLabel#helpTitle { font-size: 22px; font-weight: 700; color: #173050; }
            QLabel#helpMuted { color: #71849a; font-size: 12px; }
            QLabel#topicTitle { font-size: 18px; font-weight: 700; color: #193a60; }
            QLabel#cardTitle { font-size: 14px; font-weight: 600; color: #193a60; }
            QTabWidget::pane { background: #f3f6fb; border: 1px solid #dce5f1; border-radius: 10px; }
            QTabBar::tab { padding: 11px 17px; color: #62768d; border: none; margin-right: 3px; }
            QTabBar::tab:selected { background: #e3efff; color: #146cb2; border-radius: 7px; font-weight: 600; }
            QTabBar::tab:hover { background: #eaf1fa; }
            QScrollArea, QWidget#helpPage { background: #f3f6fb; border: none; }
            QFrame#helpCard { background: white; border: 1px solid #e0e7f1; border-radius: 10px; }
            QPushButton { background: #1688db; color: white; border: none; border-radius: 7px;
                          padding: 8px 24px; font-weight: 600; }
            QPushButton:hover { background: #1276bd; }
        ''')
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(12)
        header = QHBoxLayout()
        logo = QLabel()
        mark = QPixmap.fromImage(logo_image(120))
        mark.setDevicePixelRatio(3)
        logo.setPixmap(mark)
        logo.setFixedSize(44, 44)
        header.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel('使用帮助')
        title.setObjectName('helpTitle')
        subtitle = QLabel('从第一次录制，到双窗口提词。')
        subtitle.setObjectName('helpMuted')
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        outer.addLayout(header)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._page('四步开始录制', '先确认画面与声音，再专注表达。', [
            ('01', '选择画面与声音', '连接摄像头和麦克风，在两个列表中分别选择。软件会列出 Windows 可识别的设备；使用虚拟摄像头时，先开启对应软件的输出。'),
            ('02', '粘贴稿件，打开两个窗口', '把口播稿粘贴到右侧。“去除空行”会保留各段原文和正常换行，点完可按 Ctrl+Z 撤销。用“独立预览窗”检查构图，把“独立提词窗”拖到镜头旁。'),
            ('03', '预览确认，然后开始录制', '填写口播标题、保存位置和录制规格。打开预览确认画面、麦克风状态正常后，点击“开始录制”。'),
            ('04', '停止并保存', '点击“停止并保存”，等待完成提示。视频自动保存为 MP4，同名会加编号，原始片段保留在“录制保护文件”。'),
        ]), '开始录制')
        self.tabs.addTab(self._page('提词跟着你的表达走', '无需手动匀速滚动，停下来时文字也会等你。', [
            ('读', '自然朗读，随时定位', '装好匹配模型、打开预览后可随语音跟读；读错或少量漏读时可继续说。手动提词可随时点击文字，或用上一句、回到开头、下一句重新定位。模型配置见“开源说明”。'),
            ('行', '看当前行，也看得到后文', '当前朗读行固定在内容区约上方三分之一处，用柔和蓝色行标记定位；词语下方的短金线随识别位置移动，未读文字保持清楚。字号可调 6—80，背景深浅可在主窗口调整。'),
            ('框', '给摄像头留一个空位', '开启“摄像头避让”，直接拖动空区移动位置，拖动边或角改变大小。正文会绕开空区，固定朗读行继续保持。'),
            ('键', '录制和提词快捷键', 'F6 停止并保存，F7 回到稿首，F8 暂停或继续跟随，F9 开始或停止录制，F10 打开提词窗。主窗口和两个独立窗口均可使用。提词窗左上显示时间、跟随和收音，右侧同一个按钮负责开始录制和停止保存。提词窗默认置顶，录像预览默认不置顶。'),
        ]), '提词与避让')
        self.tabs.addTab(self._page('换设备，也能继续使用', '设备列表自动更新，仍然由你决定何时打开与录制。', [
            ('接', '自动发现，保留你的选择', '启动时自动查找设备；插拔后会更新列表。多台设备可手动选择，优先恢复上次明确选择。预览和录制期间的变化会延后到采集结束再更新。'),
            ('规', '先看设备支持什么', '默认 1080p · 60 帧，可选 4K · 30 帧，横竖屏均可。设备不支持所选规格时，可手动选“跟随摄像头输出”，按实际格式录制；软件不会自动降规格。'),
            ('查', '检查规格时，请稍候', '“检查规格”会读取所选摄像头的能力。检查期间暂时锁定预览、录制与设备选择，避免同时占用摄像头；完成后恢复操作。'),
            ('声', '看麦克风旁的状态', '“已发现”表示找到设备，收到实时数据后才显示“已连接”。麦克风旁的绿色条随声音变化，是声音读数，不是音量调节器。'),
        ]), '设备与规格')
        self.tabs.addTab(self._page('遇到问题，先看这里', '优先保留已录内容，再处理设备或窗口。', [
            ('存', '录像保存在哪里', '主窗口的“保存位置”就是成片目录，可用“打开文件夹”进入。文件名带日期和精确到秒的时间；保存失败时按提示检查原始保护文件。'),
            ('窗', '独立窗口找不到了', '点击“找回窗口”，把预览和提词窗移回当前屏幕。两个窗口均可拖标题栏移动、拖边框缩放，位置会被记住；关闭预览窗不会停止录制。'),
            ('画', '没有画面或声音', '检查连接、设备驱动与 Windows 相机 / 麦克风权限，并确认没有其他软件占用设备。虚拟摄像头需先打开输出；重新选择后再预览。'),
            ('词', '跟随暂时没有移动', '确认本机识别已就绪、预览已打开、麦克风能收到声音，并且没有暂停跟随。可点击当前准备朗读的位置再继续。稿件、声音和视频均在本机处理。'),
        ]), '保存与排查')
        outer.addWidget(self.tabs, 1)
        footer = QHBoxLayout()
        local = QLabel('本机识别  ·  本地保存')
        local.setObjectName('helpMuted')
        footer.addWidget(local, 1)
        self.close_button = QPushButton('知道了')
        self.close_button.clicked.connect(self.close)
        footer.addWidget(self.close_button)
        outer.addLayout(footer)

    def _page(self, heading, introduction, cards):
        page = QWidget()
        page.setObjectName('helpPage')
        box = QVBoxLayout(page)
        box.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setObjectName('helpPage')
        body = QVBoxLayout(content)
        body.setContentsMargins(14, 14, 14, 14)
        body.setSpacing(10)
        title = QLabel(heading)
        title.setObjectName('topicTitle')
        title.setWordWrap(True)
        body.addWidget(title)
        intro = QLabel(introduction)
        intro.setObjectName('helpMuted')
        intro.setWordWrap(True)
        body.addWidget(intro)
        colors = (('#e7f2ff', '#1f75bb'), ('#e8f7ee', '#287c47'),
                  ('#fff3df', '#a7650d'), ('#f3eafa', '#83409d'))
        for index, (tag, name, detail) in enumerate(cards):
            card = QFrame()
            card.setObjectName('helpCard')
            row = QHBoxLayout(card)
            row.setContentsMargins(12, 11, 12, 11)
            row.setSpacing(12)
            badge = QLabel(tag)
            badge.setFixedSize(32, 32)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            background, foreground = colors[index % len(colors)]
            badge.setStyleSheet(f'background: {background}; color: {foreground}; border-radius: 8px; font-weight: 700;')
            row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            text = QVBoxLayout()
            text.setSpacing(4)
            label = QLabel(name)
            label.setObjectName('cardTitle')
            label.setWordWrap(True)
            text.addWidget(label)
            description = QLabel(detail)
            description.setWordWrap(True)
            description.setTextFormat(Qt.TextFormat.PlainText)
            text.addWidget(description)
            row.addLayout(text, 1)
            body.addWidget(card)
        body.addStretch(1)
        scroll.setWidget(content)
        box.addWidget(scroll)
        return page

    def moveEvent(self, event):
        super().moveEvent(event)
        self.placement_changed.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.placement_changed.emit()
