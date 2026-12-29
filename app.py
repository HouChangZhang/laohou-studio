# SPDX-License-Identifier: GPL-3.0-only
"""老侯的口播台：Windows local video recording and speech-following teleprompter."""
from __future__ import annotations
# HFET | WarmU.World | source-fingerprint: 9e9e56c4e86c46b3b89e3046ff2e4eb6
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 9e9e56c4e86c46b3b89e3046ff2e4eb6"
from dataclasses import replace
from datetime import datetime
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import sys
import threading
import time
import uuid

import numpy as np
from PySide6.QtCore import Qt, QTimer, Signal, QUrl, QObject, QRect, QSignalBlocker
from PySide6.QtGui import QFont, QImage, QPixmap, QDesktopServices, QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QBoxLayout,
                              QLabel, QPushButton, QComboBox, QLineEdit, QTextEdit, QFrame,
                              QFileDialog, QSlider, QProgressBar, QMessageBox, QSplitter, QSpinBox,
                              QScrollArea, QLayout, QSizePolicy)
from follow import ScriptFollower
from media import (CaptureEngine, CaptureOptions, FORMATS, DEFAULT_FORMAT, ENCODER_LABELS, enumerate_devices,
                   device_snapshot, device_formats, choose_encoder, PREVIEW_WIDTH, PREVIEW_HEIGHT, safe_title, format_label)
from device_status import DeviceStatus, activity_state, preview_content_rect
from overlay import PromptWindow
from floating import PreviewWindow, VideoSurface, recover_geometry
from brand import app_icon, logo_image
from brand_link import SourceLink
from help_dialog import HelpDialog
from app_identity import APP_NAME, VERSION
from speech import SpeechWorker, MODEL_NAME

SAMPLE = ('大家好，欢迎来到惠风。\n\n'
          '这是语音跟随提词器。把你的口播稿粘贴到这里，再打开摄像头预览，就可以开始练习。\n\n'
          '说快一点，提示就跟着走；停下来想一想，文字也会等你。读错几个字或者漏读一句，继续往下说，提示会根据后面的内容接上。\n\n'
          '准备好后，填写口播标题，选择保存文件夹，再开始录制。')


def app_root():
    return Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent


def resource_root():
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))


def speech_model_path():
    model = app_root() / 'assets' / 'models' / MODEL_NAME
    if model.is_dir():
        return model
    return resource_root() / 'assets' / 'models' / MODEL_NAME


class Results(QObject):
    devices = Signal(object, str, str)
    device_scan = Signal(int, object, str, str)
    capability = Signal(str)
    capability_scan = Signal(int, str)


class _ControlStrip(QWidget):
    """Keep actions beside the status text, or on a full row on small screens."""
    def __init__(self, status, actions):
        super().__init__()
        self.actions = actions
        self.row = QHBoxLayout(self)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(10)
        self.row.addWidget(status, 1)
        self.row.addWidget(actions, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # The text retains a useful width; only the status/action arrangement
        # changes, so every action stays outside the scrolling workspace.
        wide = event.size().width() >= self.actions.sizeHint().width() + 340
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        if self.row.direction() != direction:
            self.row.setDirection(direction)


class MainWindow(QMainWindow):
    def __init__(self, data_root=None):
        super().__init__()
        self.setWindowTitle(f'{APP_NAME} {VERSION} · 录像与语音跟随提词')
        self.setWindowIcon(app_icon())
        self.resize(1180, 760)
        self.setMinimumSize(800, 480)
        self.data_root = Path(data_root or os.environ.get('HF_DATA_DIR', app_root() / '个人设置'))
        self.config = self._load_settings()
        self.engine = None
        self.pending_options = None
        self.closing = False
        self.started_at = None
        self.preview_pix = None
        self.last_console_frame = 0.0
        self.last_status_sync = 0.0
        self.last_level = 0.0
        self.following = True
        self.model_ready = False
        self.model_error = ''
        self.last_error = ''
        self.devices = []
        self.device_scan_log = ''
        self._device_scan_id = 0
        self._device_scan_running = False
        self._device_refresh_pending = False
        self._capability_id = 0
        self._capability_busy = False
        self.results = Results()
        self.results.devices.connect(self._devices_result)
        self.results.device_scan.connect(self._device_scan_finished)
        self.results.capability.connect(self._capability_result)
        self.results.capability_scan.connect(self._capability_finished)
        self.device_refresh_timer = QTimer(self)
        self.device_refresh_timer.setSingleShot(True)
        self.device_refresh_timer.setInterval(800)
        self.device_refresh_timer.timeout.connect(self.refresh_devices)
        self.prompt = PromptWindow()
        self.prompt.sought.connect(self.seek)
        self.prompt.record_requested.connect(self.toggle_record)
        self.prompt.size_changed.connect(self._font_from_prompt)
        self.preview_window = PreviewWindow()
        self.help_window = None
        self.preview_window.record_requested.connect(self.toggle_record)
        self._restored_windows = set()
        self._build_ui()
        self._apply_settings()
        self.follower = ScriptFollower(self.script.toPlainText())
        self.prompt.set_script(self.script.toPlainText())
        self.prompt.set_following(False)
        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(600)
        self.save_timer.timeout.connect(self._save_settings)
        self.prompt.placement_changed.connect(self._changed)
        self.prompt.avoidance_changed.connect(self._changed)
        self.preview_window.placement_changed.connect(self._changed)
        self.script_timer = QTimer(self)
        self.script_timer.setSingleShot(True)
        self.script_timer.setInterval(350)
        self.script_timer.timeout.connect(self._script_changed)
        self.script.textChanged.connect(lambda: self.script_timer.start())
        self.title.textChanged.connect(self._changed)
        self.output.textChanged.connect(self._changed)
        self.formats.currentTextChanged.connect(self._changed)
        self.encoders.currentTextChanged.connect(self._changed)
        self.camera.currentIndexChanged.connect(lambda index: self._selected_device_changed(selected_key='camera'))
        self.microphone.currentIndexChanged.connect(lambda index: self._selected_device_changed(selected_key='microphone'))
        self.camera.activated.connect(lambda index: self._selected_device_changed(selected_key='camera'))
        self.microphone.activated.connect(lambda index: self._selected_device_changed(selected_key='microphone'))
        self.font_size.valueChanged.connect(self._font_changed)
        self.opacity.valueChanged.connect(self._opacity_changed)
        self.speech = SpeechWorker(speech_model_path(), self)
        self.speech.ready.connect(self._speech_ready)
        self.speech.failed.connect(self._speech_failed)
        self.speech.transcript.connect(self._transcript)
        self.speech.lagged.connect(lambda: self.follow_status.setText('识别稍慢，正在从当前语音重新跟随'))
        self.speech.start()
        self.ui_timer = QTimer(self)
        self.ui_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.ui_timer.timeout.connect(self._tick)
        self.ui_timer.start(16)
        for key, action in [('F6', self.stop_recording), ('F7', lambda: self.seek(0)),
                            ('F8', self.toggle_follow), ('F9', self.toggle_record), ('F10', self.show_prompt)]:
            sc = QShortcut(QKeySequence(key), self)
            sc.setContext(Qt.ShortcutContext.ApplicationShortcut)
            if key in ('F6', 'F7', 'F9'):
                sc.setAutoRepeat(False)
            sc.activated.connect(action)
        self.refresh_devices()
        self._changed()

    def _load_settings(self):
        try:
            value = json.loads((self.data_root / 'settings.json').read_text(encoding='utf-8'))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, '_initial_window_shown', False):
            self._initial_window_shown = True
            # Apply logical sizes after Windows has attached the first native
            # window to its screen/DPI context (floating windows can be created first).
            QTimer.singleShot(0, self._initial_window_size)

    def nativeEvent(self, event_type, message):
        # Windows broadcasts device-tree changes to top-level windows. Keep the
        # native return contract; discovery is deferred onto a debounced timer.
        if bytes(event_type) in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
            address = int(message)
            if address:
                native = wintypes.MSG.from_address(address)
                if native.message == 0x0219 and native.wParam in (0x0007, 0x8000, 0x8004):
                    self._notify_device_change()
        return super().nativeEvent(event_type, message)

    def _initial_window_size(self):
        area = self.screen().availableGeometry()
        available_w, available_h = max(1, area.width()-32), max(1, area.height()-64)
        self.setMinimumSize(min(800, available_w), min(480, available_h))
        self.resize(min(1180, available_w), min(760, available_h))
        frame = self.frameGeometry()
        self.move(max(area.left(), min(frame.left(), area.right() - frame.width() + 1)),
                  max(area.top(), min(frame.top(), area.bottom() - frame.height() + 1)))

    def _build_ui(self):
        self.setStyleSheet('''
            QMainWindow, QWidget#main { background: #f3f5fb; color: #18253b; }
            QWidget { font-family: 'Microsoft YaHei UI'; font-size: 13px; }
            QLabel { color: #1d2d45; }
            QLabel#muted { color: #718096; font-size: 12px; }
            QFrame#card { background: white; border: 1px solid #e2e7f1; border-radius: 15px; }
            QLineEdit, QComboBox, QSpinBox { background: white; color: #21324d; border: 1px solid #cdd7e7; border-radius: 6px; padding: 5px; min-height: 19px; }
            QComboBox::drop-down { border: none; width: 22px; }
            QTextEdit { background: #fbfcff; color: #26374d; border: 1px solid #d9e2ef; border-radius: 8px; padding: 12px; selection-background-color: #d5e6ff; }
            QPushButton { background: white; color: #254162; border: 1px solid #cbd7e8; border-radius: 7px; padding: 7px 12px; font-weight: 500; }
            QPushButton:hover { background: #eaf2ff; border-color: #789ac6; }
            QPushButton:disabled { color: #9ba8ba; background: #edf1f7; border-color: #e0e6f0; }
            QPushButton#primary { color: white; background: #1688db; border: none; font-weight: 600; }
            QPushButton#primary:hover { background: #1276bd; }
            QPushButton#previewAction { color: white; background: #1688db; border: 1px solid #1688db; font-weight: 600; }
            QPushButton#previewAction:hover { background: #1276bd; }
            QPushButton#previewAction:disabled { color: #8ba0b4; background: #e6edf5; border-color: #d9e3ee; }
            QPushButton#videoWindow, QPushButton#navStep { color: #146cb0; background: #eaf4ff; border-color: #a9cfee; font-weight: 600; }
            QPushButton#videoWindow:hover, QPushButton#navStep:hover { background: #d9edff; border-color: #6aafe0; }
            QPushButton#promptAction { color: white; background: #278c47; border-color: #278c47; font-weight: 600; }
            QPushButton#promptAction:hover { background: #207b3e; }
            QPushButton#followAction { color: #257c43; background: #ebf7ef; border-color: #afd6bb; font-weight: 600; }
            QPushButton#followAction:hover { background: #daf0e2; }
            QPushButton#navStart { color: #995a08; background: #fff1dc; border-color: #eac68c; font-weight: 600; }
            QPushButton#navStart:hover { background: #ffe7c0; }
            QFrame#recordActions { background: #f8f1fb; border: 1px solid #ead9f0; border-radius: 10px; }
            QFrame#windowActions { background: #f0f6fc; border: 1px solid #dce8f4; border-radius: 10px; }
            QPushButton#record { color: white; background: #9c27b0; border: none; font-size: 15px; font-weight: 600; padding: 10px 18px; }
            QPushButton#record:hover { background: #832294; }
            QPushButton#record:disabled { background: #c7a8cf; }
            QProgressBar { background: #e8eef6; border: none; border-radius: 3px; height: 7px; }
            QProgressBar::chunk { background: #01b301; border-radius: 3px; }
            QSlider::groove:horizontal { background: #d9e3f2; height: 5px; border-radius: 2px; }
            QSlider::handle:horizontal { background: #2196f3; width: 14px; margin: -5px 0; border-radius: 7px; }
        ''')
        main = QWidget()
        main.setObjectName('main')
        self.setCentralWidget(main)
        layout = QVBoxLayout(main)
        layout.setContentsMargins(16, 10, 16, 8)
        layout.setSpacing(8)
        header = QHBoxLayout()
        header.setSpacing(8)
        mark = QLabel()
        logo_pixmap = QPixmap.fromImage(logo_image(156))
        logo_pixmap.setDevicePixelRatio(3)
        mark.setPixmap(logo_pixmap)
        mark.setFixedSize(48, 48)
        header.addWidget(mark)
        logo = QLabel(APP_NAME)
        logo.setStyleSheet('font-size: 24px; font-weight: 700; color: #142b4b;')
        header.addWidget(logo)
        subtitle = QLabel('让表达自然发生\nVOICE • CAMERA • PROMPT')
        subtitle.setObjectName('muted')
        header.addWidget(subtitle)
        header.addStretch()
        local = QLabel('本机识别  /  本地保存')
        local.setStyleSheet('color: #26843c; background: #eaf7ec; padding: 7px 12px; border-radius: 12px;')
        header.addWidget(local)
        help_button = QPushButton('使用帮助')
        help_button.clicked.connect(self.help)
        header.addWidget(help_button)
        layout.addLayout(header)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(4)
        for color in ('#01b301', '#2196f3', '#ff9800', '#9c27b0'):
            stripe = QLabel()
            stripe.setFixedHeight(3)
            stripe.setStyleSheet(f'background: {color}; border-radius: 1px;')
            brand_row.addWidget(stripe)
        layout.addLayout(brand_row)

        self.workspace_scroll = QScrollArea()
        self.workspace_scroll.setWidgetResizable(True)
        self.workspace_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.workspace_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.workspace_scroll.setMinimumSize(0, 0)
        layout.addWidget(self.workspace_scroll, 1)
        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        self.workspace_scroll.setWidget(split)
        left = QFrame()
        left.setObjectName('card')
        leftbox = QVBoxLayout(left)
        leftbox.setContentsMargins(12, 10, 12, 10)
        leftbox.setSpacing(6)
        source_row = QHBoxLayout()
        heading = QLabel('画面与声音')
        heading.setStyleSheet('font-size: 17px; font-weight: 600;')
        source_row.addWidget(heading)
        source_row.addStretch()
        self.refresh_button = QPushButton('刷新设备')
        self.refresh_button.clicked.connect(self.refresh_devices)
        source_row.addWidget(self.refresh_button)
        leftbox.addLayout(source_row)
        grid = QGridLayout()
        self.camera = QComboBox()
        self.microphone = QComboBox()
        self.camera.setMinimumWidth(130)
        self.microphone.setMinimumWidth(130)
        self.formats, self.encoders = QComboBox(), QComboBox()
        self.formats.addItems(FORMATS)
        self.encoders.addItems(['自动选择', *ENCODER_LABELS.values()])
        for control in (self.camera, self.microphone, self.formats, self.encoders):
            control.setMinimumContentsLength(10)
            control.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            control.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.capability_button = QPushButton('检查规格')
        self.capability_button.clicked.connect(self.check_capability)
        for row, (name, control) in enumerate([('摄像头', self.camera), ('麦克风', self.microphone), ('录制规格', self.formats), ('视频编码', self.encoders)]):
            grid.addWidget(QLabel(name), row, 0)
            grid.addWidget(control, row, 1)
        self.camera_status = DeviceStatus()
        self.microphone_status = DeviceStatus(audio=True)
        for status in (self.camera_status, self.microphone_status):
            status.setMinimumWidth(130)
        grid.addWidget(self.camera_status, 0, 2)
        grid.addWidget(self.microphone_status, 1, 2)
        grid.addWidget(self.capability_button, 2, 2)
        leftbox.addLayout(grid)
        self.preview = VideoSurface('选择摄像头和麦克风\n点击“打开预览”')
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumWidth(120)
        self.preview.setMinimumHeight(132)
        self.preview.setMaximumHeight(360)
        self.preview.setStyleSheet('background: #101b2d; color: #8294af; border-radius: 10px; font-size: 13px;')
        leftbox.addWidget(self.preview, 1)
        preview_hint = QLabel('构图请打开独立预览窗，主窗用于操作与设置。')
        preview_hint.setObjectName('muted')
        preview_hint.setWordWrap(True)
        leftbox.addWidget(preview_hint)
        self.detach_button = QPushButton('独立预览窗 ↗')
        self.detach_button.setObjectName('videoWindow')
        self.detach_button.clicked.connect(self.show_preview_window)
        restore = QPushButton('找回窗口')
        self.restore_button = restore
        restore.setToolTip('把独立预览和提词窗口移回当前屏幕')
        restore.clicked.connect(self.recover_windows)
        # Keep the compatibility value used by activity checks, without a second
        # on-screen meter that looks like an adjustable volume control.
        self.level = QProgressBar(main)
        self.level.hide()
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)
        self.level.setValue(0)
        self.clock = QLabel('00:00')
        self.clock.setStyleSheet('font-size: 24px; font-weight: 600; color: #a75a00;')
        self.preview_button = QPushButton('打开预览')
        self.preview_button.setObjectName('previewAction')
        self.preview_button.clicked.connect(self.toggle_preview)
        self.record_button = QPushButton('●  开始录制')
        self.record_button.setObjectName('record')
        self.record_button.setToolTip('F9 开始或停止录制，F6 停止并保存')
        self.record_button.clicked.connect(self.toggle_record)
        self.media_status = QLabel('正在查找设备…')
        self.media_status.setWordWrap(True)
        self.media_status.setObjectName('muted')
        split.addWidget(left)

        right = QFrame()
        right.setObjectName('card')
        rightbox = QVBoxLayout(right)
        rightbox.setContentsMargins(12, 10, 12, 10)
        rightbox.setSpacing(6)
        script_header = QHBoxLayout()
        h = QLabel('口播稿')
        h.setStyleSheet('font-size: 17px; font-weight: 600;')
        script_header.addWidget(h)
        script_header.addStretch()
        self.clean_button = QPushButton('去除空行')
        self.clean_button.setObjectName('removeBlankLines')
        self.clean_button.setToolTip('删除空白行，保留各段原文和换行。可按 Ctrl+Z 撤销。')
        self.clean_button.clicked.connect(self.remove_blank_lines)
        script_header.addWidget(self.clean_button)
        self.import_button = QPushButton('导入 TXT')
        self.import_button.clicked.connect(self.import_script)
        script_header.addWidget(self.import_button)
        rightbox.addLayout(script_header)
        self.script = QTextEdit()
        self.script.setFont(QFont('Microsoft YaHei', 12))
        self.script.setAcceptRichText(False)
        self.script.setPlaceholderText('在这里粘贴口播稿…')
        self.script.setMinimumSize(260, 90)
        rightbox.addWidget(self.script, 1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setFixedHeight(17)
        rightbox.addWidget(self.progress)
        adjust = QHBoxLayout()
        adjust.addWidget(QLabel('字号'))
        self.font_size = QSpinBox()
        self.font_size.setRange(6, 80)
        self.font_size.setValue(32)
        adjust.addWidget(self.font_size)
        adjust.addSpacing(10)
        adjust.addWidget(QLabel('背景'))
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(20, 100)
        self.opacity.setValue(90)
        adjust.addWidget(self.opacity, 1)
        rightbox.addLayout(adjust)
        follow_row = QHBoxLayout()
        self.prompt_button = QPushButton('独立提词窗 ↗')
        self.prompt_button.setObjectName('promptAction')
        self.prompt_button.clicked.connect(self.show_prompt)
        self.follow_button = QPushButton('暂停跟随')
        self.follow_button.setObjectName('followAction')
        self.follow_button.clicked.connect(self.toggle_follow)
        follow_row.addWidget(QLabel('语音跟随'), 1)
        follow_row.addWidget(self.follow_button)
        rightbox.addLayout(follow_row)
        positions = QHBoxLayout()
        for label, function in [('上一句', lambda: self.step_sentence(-1)), ('回到开头', lambda: self.seek(0)), ('下一句', lambda: self.step_sentence(1))]:
            b = QPushButton(label)
            b.setObjectName('navStart' if label == '回到开头' else 'navStep')
            if label == '回到开头':
                b.setToolTip('回到稿首（F7）')
            b.clicked.connect(function)
            positions.addWidget(b)
        rightbox.addLayout(positions)
        self.follow_status = QLabel('正在加载本机语音识别…')
        self.follow_status.setWordWrap(True)
        self.follow_status.setObjectName('muted')
        rightbox.addWidget(self.follow_status)
        self.heard = QLabel('最近听到：—')
        self.heard.setObjectName('muted')
        self.heard.setWordWrap(True)
        self.heard.setMaximumHeight(34)
        rightbox.addWidget(self.heard)
        split.addWidget(right)
        split.setSizes([550, 530])

        save_card = QFrame()
        self.save_card = save_card
        save_card.setObjectName('card')
        save_grid = QGridLayout(save_card)
        save_grid.setContentsMargins(12, 8, 12, 8)
        save_grid.setHorizontalSpacing(8)
        save_grid.setVerticalSpacing(6)
        self.title = QLineEdit()
        self.title.setMaxLength(90)
        self.title.setPlaceholderText('填写本次口播标题')
        self.output = QLineEdit()
        choose = QPushButton('选择文件夹')
        choose.clicked.connect(self.choose_output)
        self.folder_button = QPushButton('打开文件夹')
        self.folder_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.output.text())))
        save_grid.addWidget(QLabel('口播标题'), 0, 0)
        save_grid.addWidget(self.title, 0, 1)
        save_grid.addWidget(QLabel('保存位置'), 0, 2)
        save_grid.addWidget(self.output, 0, 3)
        save_grid.addWidget(choose, 0, 4)
        save_grid.addWidget(self.folder_button, 0, 5)
        save_grid.setColumnStretch(1, 1)
        save_grid.setColumnStretch(3, 2)
        self.name_hint = QLabel()
        self.name_hint.setObjectName('muted')
        self.name_hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.saved_status = QLabel('停止录制后，视频自动保存为 MP4。')
        self.saved_status.setObjectName('muted')
        self.saved_status.setWordWrap(True)
        self.saved_status.setMaximumHeight(32)
        status_panel = QWidget()
        status_panel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        status_column = QVBoxLayout(status_panel)
        status_column.setContentsMargins(0, 0, 0, 0)
        status_column.setSpacing(2)
        for label in (self.name_hint, self.saved_status, self.media_status):
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            status_column.addWidget(label)
        self.media_status.setMaximumHeight(32)
        actions = QWidget()
        actions.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        action = QHBoxLayout(actions)
        action.setContentsMargins(0, 0, 0, 0)
        action.setSpacing(8)
        record_group = QFrame()
        record_group.setObjectName('recordActions')
        record_row = QHBoxLayout(record_group)
        record_row.setContentsMargins(6, 4, 6, 4)
        record_row.setSpacing(6)
        record_row.addWidget(self.preview_button)
        record_row.addWidget(self.record_button)
        action.addWidget(record_group)
        window_group = QFrame()
        window_group.setObjectName('windowActions')
        window_row = QHBoxLayout(window_group)
        window_row.setContentsMargins(6, 4, 6, 4)
        window_row.setSpacing(6)
        window_row.addWidget(self.detach_button)
        window_row.addWidget(restore)
        window_row.addWidget(self.prompt_button)
        action.addWidget(window_group)
        action.addWidget(self.clock)
        save_grid.addWidget(_ControlStrip(status_panel, actions), 1, 0, 1, 6)
        layout.addWidget(save_card)
        footer = QHBoxLayout()
        foot = QLabel('F6 停止并保存  ·  F7 回到开头  ·  F8 暂停/继续跟随  ·  F9 录制/停止  ·  F10 提词窗')
        foot.setObjectName('muted')
        footer.addWidget(foot, 1)
        self.source_link = SourceLink()
        footer.addWidget(self.source_link)
        layout.addLayout(footer)
        self.select_output_button = choose

    def _apply_settings(self):
        self.script.setPlainText(str(self.config.get('script', SAMPLE))[:50000])
        self.title.setText(str(self.config.get('title', '我的口播'))[:90])
        self.output.setText(str(self.config.get('output', app_root() / '录像')))
        preferred_format = self.config.get('format', DEFAULT_FORMAT)
        self.formats.setCurrentText(preferred_format if preferred_format in FORMATS else DEFAULT_FORMAT)
        self.encoders.setCurrentText(self.config.get('encoder', '自动选择'))
        self.font_size.setValue(int(self.config.get('font_size', 32)))
        self.opacity.setValue(int(self.config.get('opacity', 90)))
        self.prompt.set_font_size(self.font_size.value())
        self.prompt.set_background(self.opacity.value())
        avoidance = self.config.get('avoidance', {})
        try:
            self.prompt.set_avoidance(avoidance.get('enabled', False), avoidance.get('rect', [.36, .18, .28, .78]))
        except (TypeError, ValueError):
            self.prompt.set_avoidance(False)
        self.prompt.topmost.setChecked(bool(self.config.get('prompt_topmost', True)))
        # Old versions saved preview_topmost=True even if the user never chose it.
        # Start the new preference unpinned, then restore the user's choices.
        self.preview_window.topmost.setChecked(bool(self.config.get('preview_pinned', False)))

    def _save_settings(self):
        try:
            self.data_root.mkdir(parents=True, exist_ok=True)
            rectangle = self.prompt.geometry()
            preview_rect = self.preview_window.geometry()
            settings = {'script': self.script.toPlainText(), 'title': self.title.text(), 'output': self.output.text(),
                        'format': self.formats.currentText(), 'encoder': self.encoders.currentText(),
                        'font_size': self.font_size.value(), 'opacity': self.opacity.value(),
                        'camera': self.config.get('camera') or (self.camera.currentData().identifier if self.camera.currentData() else ''),
                        'microphone': self.config.get('microphone') or (self.microphone.currentData().identifier if self.microphone.currentData() else ''),
                        'prompt_geometry': [rectangle.x(), rectangle.y(), rectangle.width(), rectangle.height()],
                        'preview_geometry': [preview_rect.x(), preview_rect.y(), preview_rect.width(), preview_rect.height()],
                        'prompt_topmost': self.prompt.topmost.isChecked(),
                        'preview_pinned': self.preview_window.topmost.isChecked(),
                        'avoidance': {'enabled': self.prompt.canvas.avoidance_enabled, 'rect': self.prompt.canvas.avoidance}}
            if self.help_window is not None:
                help_rect = self.help_window.geometry()
                settings['help_geometry'] = list(help_rect.getRect())
            # Do not replace a saved second-monitor position with an unopened default window.
            for key in ('prompt_geometry', 'preview_geometry', 'help_geometry'):
                if key not in self._restored_windows and key in self.config:
                    settings[key] = self.config[key]
            tmp = self.data_root / f'settings_{uuid.uuid4().hex}.tmp'
            tmp.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
            tmp.replace(self.data_root / 'settings.json')
            self.config.update(camera=settings['camera'], microphone=settings['microphone'])
        except OSError:
            self.saved_status.setText('设置暂时无法保存；请将软件放到可写入的文件夹。录制文件的保存位置仍可另选。')

    def _changed(self, *args):
        hint = f'{datetime.now().strftime("%Y-%m-%d_%H-%M-%S")}_{safe_title(self.title.text())}.mp4 · 同名自动编号'
        self.name_hint.setText(hint)
        self.name_hint.setToolTip(hint)
        if hasattr(self, 'save_timer'):
            self.save_timer.start()

    def remove_blank_lines(self):
        if self.script.isReadOnly():
            return
        text = self.script.toPlainText()
        # Keep the first separator between neighbouring nonblank lines. Edit
        # only the gaps, preserving the editor's native cursor and undo history.
        gaps = []
        end = 0
        for line in re.finditer(r'[^\n]+', text):
            if not line.group().strip():
                continue
            cut_from = end + 1 if end else 0
            if cut_from < line.start():
                gaps.append((cut_from, line.start()))
            end = line.end()
        if end < len(text):
            gaps.append((end, len(text)))
        if not gaps:
            return
        reading = self.follower.position if self.follower.script == text else 0
        removed_before = sum(max(0, min(reading, stop) - start) for start, stop in gaps)
        cursor = QTextCursor(self.script.document())
        cursor.beginEditBlock()
        # Qt cursor offsets count UTF-16 units. Walk once, including emoji.
        last_end = qt_offset = 0
        for start, stop in gaps:
            qt_offset += len(text[last_end:start].encode('utf-16-le')) // 2
            cursor.setPosition(qt_offset)
            cursor.setPosition(qt_offset + len(text[start:stop].encode('utf-16-le')) // 2,
                               QTextCursor.MoveMode.KeepAnchor)
            cursor.removeSelectedText()
            last_end = stop
        cursor.endEditBlock()
        self.script_timer.stop()
        self._script_changed(reading - removed_before)
        self.script.setFocus()

    def _script_changed(self, position=0):
        text = self.script.toPlainText()
        if len(text) > 50000:
            self.follow_status.setText('口播稿超过 5 万字，请分成几次录制。')
            return
        self.follower = ScriptFollower(text)
        if position:
            self.follower.seek(position)
        self.prompt.set_script(text, position)
        self.progress.setValue(round(100 * position / max(1, len(text))))
        self.speech.reset()
        self._changed()

    def _font_changed(self, value):
        self.prompt.set_font_size(value)
        self._changed()

    def _font_from_prompt(self, value):
        self.font_size.setValue(value)

    def _opacity_changed(self, value):
        self.prompt.set_background(value)
        self._changed()

    def _notify_device_change(self):
        if getattr(self, 'closing', True) or not hasattr(self, 'device_refresh_timer'):
            return
        self._device_refresh_pending = True
        if self.engine is None and not self._capability_busy:
            self.device_refresh_timer.start()

    def refresh_devices(self):
        if self.closing:
            return
        if self.engine is not None or self._device_scan_running or self._capability_busy:
            self._device_refresh_pending = True
            return
        self.device_refresh_timer.stop()
        self._device_refresh_pending = False
        self._device_scan_running = True
        self._device_scan_id += 1
        scan_id = self._device_scan_id
        results = self.results
        self.refresh_button.setEnabled(False)
        self.preview_button.setEnabled(False)
        self._set_record_controls(False)
        self.capability_button.setEnabled(False)
        self.media_status.setText('正在查找摄像头和麦克风…')
        self.camera_status.set_state('checking', '正在查找设备')
        self.microphone_status.set_state('checking', '正在查找设备')
        def run():
            try:
                devices, raw = device_snapshot()
                error = ''
            except Exception as exc:
                devices, raw, error = [], '', str(exc)
            try:
                results.device_scan.emit(scan_id, devices, error, raw)
            except RuntimeError:
                # The application may have closed while DirectShow enumerated.
                pass
        threading.Thread(target=run, daemon=True).start()

    def _device_scan_finished(self, scan_id, devices, error, diagnostic=''):
        if scan_id != self._device_scan_id or not self._device_scan_running:
            return
        self._device_scan_running = False
        if self.closing:
            return
        if self.engine is not None or self._capability_busy or self._device_refresh_pending:
            # A newer notification invalidates this inventory. Finish this scan
            # before scheduling its successor; never enumerate concurrently.
            self._device_refresh_pending = True
            if self.engine is None and not self._capability_busy and not self.device_refresh_timer.isActive():
                self.device_refresh_timer.start()
            return
        self._devices_result(devices, error, diagnostic)

    def _devices_result(self, devices, error, diagnostic=''):
        if self.closing:
            return
        if self.engine is not None or self._capability_busy:
            self._device_refresh_pending = True
            return
        choices = {key: self.config.get(key) or (control.currentData().identifier if control.currentData() else '')
                   for control, key in ((self.camera, 'camera'), (self.microphone, 'microphone'))}
        self.devices = devices
        self.device_scan_log = diagnostic
        # Clearing and repopulating must not turn temporary index changes into
        # a new user preference or save an empty selection during discovery.
        with QSignalBlocker(self.camera), QSignalBlocker(self.microphone):
            self.camera.clear()
            self.microphone.clear()
            for device in devices:
                if device.kind not in ('video', 'audio'):
                    continue
                control = self.camera if device.kind == 'video' else self.microphone
                control.addItem(device.name, device)
            for control, key in ((self.camera, 'camera'), (self.microphone, 'microphone')):
                for i in range(control.count()):
                    if control.itemData(i).identifier == choices[key]:
                        control.setCurrentIndex(i)
                        break
                else:
                    preferred = (r'moma|猛犸|猛玛|holly|virtual' if key == 'camera'
                                 else r'wireless|hollyland|lark|猛犸|猛玛|无线')
                    for i in range(control.count()):
                        if re.search(preferred, control.itemText(i), re.I):
                            control.setCurrentIndex(i)
                            break
        self.refresh_button.setEnabled(True)
        valid = bool(self.camera.count() and self.microphone.count())
        self.preview_button.setEnabled(valid)
        self._set_record_controls(valid)
        self.capability_button.setEnabled(bool(self.camera.count()))
        self._selected_device_changed(remember=False)
        self.media_status.setText(error or ('已找到设备；尚未打开。可分别选择摄像头和麦克风，再点击“打开预览”。' if valid else '未找到完整的摄像头与麦克风。请连接 USB 或内置设备；使用虚拟摄像头时先开启其输出。插拔后自动更新，也可点击“刷新设备”。'))

    def _selected_device_changed(self, *args, remember=True, selected_key=None):
        if self.engine or self.closing:
            return
        if remember:
            for control, key in ((self.camera, 'camera'), (self.microphone, 'microphone')):
                if (selected_key is None or key == selected_key) and control.currentData():
                    self.config[key] = control.currentData().identifier
        for control, status in ((self.camera,self.camera_status),(self.microphone,self.microphone_status)):
            status.set_state('found' if control.currentData() else 'missing',
                             '打开预览后检查连接' if control.currentData() else '连接设备后刷新')
        self._changed()

    def check_capability(self):
        camera = self.camera.currentData()
        if not camera or self.engine is not None or self.closing or self._capability_busy or self._device_scan_running:
            return
        self._capability_busy = True
        self._capability_id += 1
        probe_id = self._capability_id
        results = self.results
        self._lock_controls(True)
        self.preview_button.setEnabled(False)
        self._set_record_controls(False)
        self.media_status.setText('正在检查摄像头格式和当前规格的编码能力…')
        selected_format = FORMATS[self.formats.currentText()]
        def run():
            try:
                detail = device_formats(camera)
                encoder = choose_encoder('自动选择', selected_format)
                detail = f'可用编码：{ENCODER_LABELS[encoder]}\n\n摄像头报告的格式：\n' + (detail or '设备未列出规格，请以实际预览结果为准。')
            except Exception as exc:
                detail = str(exc)
            try:
                results.capability_scan.emit(probe_id, detail)
            except RuntimeError:
                pass
        threading.Thread(target=run, daemon=True).start()

    def _capability_finished(self, probe_id, detail):
        if probe_id != self._capability_id or not self._capability_busy:
            return
        self._capability_busy = False
        if self.closing or self.engine is not None:
            return
        self._lock_controls(False)
        valid = bool(self.camera.currentData() and self.microphone.currentData())
        self.preview_button.setEnabled(valid)
        self._set_record_controls(valid)
        self.capability_button.setEnabled(bool(self.camera.currentData()))
        if self._device_refresh_pending:
            self.media_status.setText('设备列表已变化，正在等待更新…')
            self.device_refresh_timer.start()
            return
        self._capability_result(detail)

    def _capability_result(self, detail):
        if self.closing or self.engine is not None or self._capability_busy or self._device_scan_running:
            return
        self.capability_button.setEnabled(True)
        self.media_status.setText('规格检查完成。请根据设备支持的格式选择录制规格；虚拟摄像头的输出设置也需一致。')
        box = QMessageBox(self)
        box.setWindowTitle('设备规格')
        box.setText('默认 1080p · 60 帧，可选 4K · 30 帧；均支持对应横屏和竖屏。设备不支持这些规格时，可手动选择“跟随摄像头输出”使用设备实际格式，不会静默降低所选规格。设备报告的格式见详细信息。')
        box.setDetailedText(detail)
        copy_button = box.addButton('复制规格', QMessageBox.ButtonRole.ActionRole)
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(detail))
        box.exec()

    def _get_options(self, recording):
        camera, mic = self.camera.currentData(), self.microphone.currentData()
        if camera is None or mic is None:
            self.media_status.setText('请先连接并选择摄像头和麦克风。')
            return None
        if recording and not self.title.text().strip():
            self.title.setFocus()
            self.saved_status.setText('请先填写这次口播的标题。')
            return None
        if not self.output.text().strip():
            self.saved_status.setText('请先选择视频保存文件夹。')
            return None
        return CaptureOptions(camera, mic, self.formats.currentText(), self.title.text(),
                              Path(self.output.text()).expanduser(), recording, self.encoders.currentText())

    def toggle_preview(self):
        if self.closing or self._capability_busy or self._device_scan_running:
            return
        if self.engine:
            if self.engine.options.recording:
                return
            self.pending_options = None
            self.media_status.setText('正在关闭预览…')
            self.preview_button.setEnabled(False)
            self._set_record_controls(False)
            self.engine.stop()
        else:
            options = self._get_options(False)
            if options:
                self._start(options)

    def toggle_record(self):
        if self.closing or self._capability_busy or self._device_scan_running or not self.record_button.isEnabled():
            return
        if self.engine and self.engine.options.recording:
            self.stop_recording()
            return
        options = self._get_options(True)
        if not options:
            return
        if self.engine:
            self.pending_options = options
            self._set_record_controls(False, 'preparing')
            self.preview_button.setEnabled(False)
            self.media_status.setText('正在切换到录制…')
            self.engine.stop()
        else:
            self._start(options)

    def stop_recording(self):
        if (self.closing or self.engine is None or not self.engine.options.recording
                or not self.record_button.isEnabled()):
            return
        self._update_clock(time.monotonic())
        self._set_record_controls(False, 'saving')
        self.media_status.setText('正在结束录制并保存视频…')
        self.engine.stop()

    def _set_record_controls(self, enabled, state=None):
        if state is not None:
            self.prompt.set_recording_state(state, self.clock.text())
            text = {'recording': '■  停止并保存', 'saving': '正在保存…'}.get(state, '●  开始录制')
            self.record_button.setText(text)
            self.preview_window.record_button.setText(text)
        for button in (self.record_button, self.prompt.record_button, self.preview_window.record_button):
            button.setEnabled(enabled)

    def _lock_controls(self, locked, recording=False):
        for control in (self.camera, self.microphone, self.formats, self.encoders, self.refresh_button, self.capability_button):
            control.setEnabled(not locked)
        for control in (self.title, self.output, self.select_output_button, self.import_button, self.clean_button):
            control.setEnabled(not recording)
        self.script.setReadOnly(recording)

    def _start(self, options):
        if self.closing or self._capability_busy or self._device_scan_running or self.engine is not None:
            return
        if self.script_timer.isActive():
            self.script_timer.stop()
            self._script_changed()
        self._save_settings()
        self.last_error = ''
        self.last_status_sync = 0.0
        self.started_at = None
        self.speech.reset()
        self.clock.setText('00:00')
        self._set_record_controls(False, 'preparing' if options.recording else 'idle')
        self.prompt.set_audio_level('checking', 0)
        self.camera_status.set_state('checking', '正在打开摄像头')
        self.microphone_status.set_state('checking', '等待麦克风音频')
        self.level.setValue(0)
        self.media_status.setText('正在准备录制…' if options.recording else '正在打开画面与声音…')
        self._lock_controls(True, options.recording)
        self.preview_button.setEnabled(False)
        engine = CaptureEngine(options, parent=self)
        self.engine = engine
        engine.started.connect(lambda state: self._started(engine, state))
        engine.info.connect(lambda text: self.media_status.setText(text) if self.engine is engine else None)
        engine.failed.connect(lambda text: self._capture_failed(engine, text))
        engine.finished.connect(lambda result: self._finished(engine, result))
        engine.device_state.connect(lambda kind,state,detail: self._device_state(engine, kind, state, detail))
        # Called by the capture reader thread; this sink never touches widgets.
        engine.audio_sink = lambda block, at: self.speech.accept(block, at) if self.engine is engine else None
        engine.start()

    def _device_state(self, engine, kind, state, detail):
        if self.engine is not engine:
            return
        status = self.camera_status if kind == 'video' else self.microphone_status
        status.set_state(state, detail)

    def _started(self, engine, state):
        if self.engine is not engine or self.closing:
            return
        self.started_at = time.monotonic()
        self.media_status.setText(state)
        self.preview_button.setText('关闭预览')
        self.preview_button.setEnabled(not engine.options.recording)
        self._set_record_controls(True, 'recording' if engine.options.recording else 'idle')
        self.speech.set_enabled(self.following and self.model_ready)
        self.prompt.set_following(self.following and self.model_ready)
        if self.model_error:
            self.follow_status.setText(self.model_error)
        elif self.following and self.model_ready:
            self.follow_status.setText('正在跟随；读错、漏字后继续说即可自动接上。')
        elif self.following:
            self.follow_status.setText('语音识别正在准备，请稍候再开始朗读。')
        else:
            self.follow_status.setText('跟随已暂停')

    def _capture_failed(self, engine, text):
        if self.engine is engine:
            self.last_error = text

    def _finished(self, engine, result):
        if self.engine is not engine:
            return
        self.engine = None
        self.last_status_sync = 0.0
        self.started_at = None
        self.speech.set_enabled(False)
        self.prompt.set_following(False)
        self.level.setValue(0)
        self.prompt.set_audio_level('stopped', 0)
        failures = result.get('device_errors', [])
        for kind, status in (('video',self.camera_status),('audio',self.microphone_status)):
            if kind in failures:
                status.set_state('error', status.detail.text() or '请刷新设备后重试')
            else:
                status.set_state('stopped', '采集已关闭')
        self._lock_controls(False)
        self.preview_button.setText('打开预览')
        valid = bool(self.camera.count() and self.microphone.count())
        self.preview_button.setEnabled(valid)
        self._set_record_controls(valid, 'idle')
        self.media_status.setText('已结束录制。' if result.get('recording') else '预览已关闭。')
        if result.get('cancelled'):
            self.media_status.setText('已取消打开设备。')
            if result.get('raw'):
                self.saved_status.setText('准备阶段已取消。原始片段保留在：' + result['raw'])
        if result.get('path'):
            self.saved_status.setText('已保存：' + result['path'])
            self.saved_status.setToolTip(result['path'])
        elif result.get('error'):
            # A requested "save then exit" must not conceal a failed save.
            self.closing = False
            self.media_status.setText('未正常完成。请查看错误信息并检查设备。')
            if result.get('raw'):
                self.saved_status.setText('录制未完整保存。原始文件位置：' + result['raw'])
            else:
                self.saved_status.setText('本次未生成录像文件。请检查上方设备状态后重试。')
            diagnostic = (result['error'] + '\n\n【采集时间与数据】\n'
                          + json.dumps(result.get('capture_diagnostics', {}), ensure_ascii=False, indent=2)
                          + '\n\n【摄像头探测】\n' + getattr(engine, 'negotiation_log', '')
                          + '\n\n【设备原始清单】\n' + self.device_scan_log)
            try:
                logs = self.data_root / '设备诊断'
                logs.mkdir(parents=True, exist_ok=True)
                log_path = logs / (datetime.now().strftime('%Y%m%d_%H%M%S_') + uuid.uuid4().hex[:6] + '.txt')
                log_path.write_text(diagnostic, encoding='utf-8')
                diagnostic += '\n\n诊断文件：' + str(log_path)
            except OSError:
                pass
            if not self.closing:
                box = QMessageBox(self)
                box.setIcon(QMessageBox.Icon.Warning)
                box.setWindowTitle('采集提示')
                box.setText(result['error'].splitlines()[0])
                if failures == ['audio']:
                    box.setInformativeText('请确认内置、USB 或无线麦克风已连接并启用，点击“刷新设备”后重新选择，并检查 Windows 麦克风权限及其他软件占用情况。')
                elif failures == ['video']:
                    box.setInformativeText('请检查摄像头连接、驱动与 Windows 相机权限；使用虚拟摄像头时先开启其输出。点击“检查规格”核对，或手动选择“跟随摄像头输出”按实际规格录制。')
                else:
                    box.setInformativeText('请检查上方摄像头和麦克风状态，确认连接后刷新设备。可用“复制诊断”保留本次错误信息。')
                box.setDetailedText(diagnostic)
                copy_button = box.addButton('复制诊断', QMessageBox.ButtonRole.ActionRole)
                copy_button.clicked.connect(lambda: QApplication.clipboard().setText(diagnostic))
                box.exec()
        if self.closing:
            self.close()
        elif self.pending_options is not None and result.get('ok'):
            options, self.pending_options = self.pending_options, None
            self._start(options)
        else:
            self.pending_options = None
        if not self.closing and self.engine is None and self._device_refresh_pending:
            self.device_refresh_timer.start()

    def _audio(self, block, captured_at):
        self.speech.accept(block, captured_at)
        now = time.monotonic()
        if now - self.last_level >= 0.1:
            n = len(block) - len(block) % 2
            if n:
                samples = np.frombuffer(block[:n], dtype='<i2').astype(np.float32)
                rms = float(np.sqrt(np.mean(samples * samples)))
                self.level.setValue(int(min(100, rms / 70)))
                self.microphone_status.set_level(self.level.value())
            self.last_level = now

    def _update_clock(self, now):
        if self.started_at is not None:
            seconds = max(0, int(now - self.started_at))
            elapsed = f'{seconds // 60:02}:{seconds % 60:02}'
            if elapsed != self.clock.text():
                self.clock.setText(elapsed)
            self.prompt.set_elapsed(elapsed)

    def _tick(self):
        now = time.monotonic()
        if self.engine:
            data = self.engine.take_frame()
            if data:
                im = QImage(data, PREVIEW_WIDTH, PREVIEW_HEIGHT, PREVIEW_WIDTH * 3, QImage.Format.Format_RGB888).copy()
                im = im.copy(*preview_content_rect(self.engine.actual_format, PREVIEW_WIDTH, PREVIEW_HEIGHT))
                self.preview_pix = QPixmap.fromImage(im)
                if now - self.last_console_frame >= 0.08:
                    self.preview.set_frame(self.preview_pix)
                    self.last_console_frame = now
                if self.preview_window.isVisible() and not self.preview_window.isMinimized():
                    self.preview_window.set_frame(self.preview_pix)
        # Read the latest frame frequently, while text, meters and window
        # controls only need a 10Hz refresh. Audio bypasses this GUI path.
        if now - self.last_status_sync < 0.1:
            return
        self.last_status_sync = now
        if self.engine:
            self.level.setValue(self.engine.audio_level)
            self.microphone_status.set_level(self.level.value())
            self.last_level = now
            if self.engine.options.recording and self.record_button.isEnabled() and not self.closing:
                self._update_clock(now)
            mic_state, _ = activity_state('audio', self.engine.last_audio_at, now, self.level.value())
            self.prompt.set_audio_level(mic_state, self.level.value())
            for kind, status, last in (('video',self.camera_status,self.engine.last_frame_at),
                                       ('audio',self.microphone_status,self.engine.last_audio_at)):
                if status.state in ('live','stalled'):
                    state, detail = activity_state(kind, last, now, self.level.value())
                    if kind == 'video' and state == 'live':
                        actual = self.engine.actual_format
                        detail = ('竖屏 ' if actual and actual[1] > actual[0] else '横屏 ') + format_label(actual)
                    if status.state != state or status.detail.text() != detail:
                        status.set_state(state, detail)
                    if kind == 'audio' and state == 'live':
                        status.set_level(self.level.value())
        self.preview_window.status.setText(self.media_status.text())
        self.preview_window.clock.setText(self.clock.text())

    def _speech_ready(self):
        self.model_ready = True
        self.model_error = ''
        self.follow_button.setEnabled(True)
        self.follow_button.setText('暂停跟随' if self.following else '继续跟随')
        self.follow_status.setText('本机语音识别已就绪。打开预览后即可跟随。')
        if self.engine and self.engine.had_frame:
            self.speech.set_enabled(self.following)
            self.prompt.set_following(self.following)

    def _speech_failed(self, text):
        self.model_ready = False
        self.model_error = '语音识别不可用：' + text
        self.follow_status.setText(self.model_error)
        self.follow_button.setText('手动提词')
        self.follow_button.setEnabled(False)
        self.prompt.set_following(False)

    def toggle_follow(self):
        if self.model_error:
            self.follow_status.setText(self.model_error)
            return
        self.following = not self.following
        self.follow_button.setText('暂停跟随' if self.following else '继续跟随')
        active = self.following and self.model_ready and self.engine is not None and self.engine.had_frame
        self.speech.set_enabled(active)
        self.prompt.set_following(active)
        self.follow_status.setText('跟随已暂停；再次点击可继续。' if not self.following else ('正在听你说话…' if active else '跟随已开启，打开预览后开始听。'))

    def _transcript(self, text, final, segment):
        if not self.following or not self.engine or not self.engine.had_frame:
            return
        if segment // 1000000 != self.speech.generation:
            return
        self.heard.setText('最近听到：' + text[-65:])
        result = self.follower.feed(text, final, segment)
        if result.advanced:
            self.prompt.highlight_spoken(result.position)
            self.progress.setValue(round(100 * result.position / max(1, len(self.follower.script))))
            self.follow_status.setText('正在跟随 · 读错后继续说，自动接上后文')

    def seek(self, position):
        self.follower.seek(position)
        self.speech.reset()
        self.prompt.highlight(position, animate=False)
        self.progress.setValue(round(100 * position / max(1, len(self.follower.script))))

    def step_sentence(self, direction):
        starts = [0] + [m.end() for m in re.finditer(r'[。！？\n]+', self.follower.script)]
        pos = self.follower.position
        if direction < 0:
            target = max((n for n in starts if n < max(0, pos - 1)), default=0)
        else:
            target = min((n for n in starts if n > pos), default=len(self.follower.script))
        self.seek(target)

    def show_prompt(self):
        self._show_floating(self.prompt, 'prompt_geometry')
        self.prompt.refresh_highlight(self.follower.position)

    def show_preview_window(self):
        self._show_floating(self.preview_window, 'preview_geometry')
        if self.preview_pix is not None:
            self.preview_window.set_frame(self.preview_pix)

    def _show_floating(self, window, key):
        if key not in self._restored_windows:
            areas = [screen.availableGeometry() for screen in QApplication.screens()]
            saved = self.config.get(key)
            try:
                geometry = QRect(*map(int, saved)) if isinstance(saved, list) and len(saved) == 4 else QRect(
                    self.screen().availableGeometry().topLeft(), window.size()).translated(40, 50)
                window.setGeometry(recover_geometry(geometry, areas))
            except (ValueError, TypeError):
                window.move(self.screen().availableGeometry().topLeft())
            self._restored_windows.add(key)
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def recover_windows(self):
        area = self.screen().availableGeometry()
        for index, (window, key) in enumerate(((self.preview_window, 'preview_geometry'), (self.prompt, 'prompt_geometry'))):
            window.setGeometry(recover_geometry(QRect(area.x()+30+index*40, area.y()+50+index*40,
                                                       min(820, area.width()-60), min(650, area.height()-100)), [area]))
            self._restored_windows.add(key)
            window.showNormal()
            window.raise_()
        self._changed()

    def import_script(self):
        path, _ = QFileDialog.getOpenFileName(self, '导入口播稿', '', '文本文件 (*.txt);;所有文件 (*)')
        if not path:
            return
        try:
            raw = Path(path).read_bytes()
            if len(raw) > 2_000_000:
                raise ValueError('文件太大，请使用不超过 5 万字的 TXT 口播稿。')
            encodings = ('utf-16',) if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else ('utf-8-sig', 'gb18030')
            for encoding in encodings:
                try:
                    text = raw.decode(encoding)
                    break
                except UnicodeError:
                    continue
            else:
                raise ValueError('无法读取编码，请保存为 UTF-8 文本后重新导入。')
            if len(text) > 50000:
                raise ValueError('口播稿超过 5 万字，请分批导入。')
            self.script.setPlainText(text)
            self.title.setText(Path(path).stem)
        except Exception as exc:
            QMessageBox.warning(self, '无法导入', str(exc))

    def choose_output(self):
        folder = QFileDialog.getExistingDirectory(self, '选择录像保存文件夹', self.output.text())
        if folder:
            self.output.setText(folder)

    def help(self):
        if self.help_window is None:
            self.help_window = HelpDialog(self)
            self.help_window.placement_changed.connect(self._changed)
        self._show_floating(self.help_window, 'help_geometry')

    def closeEvent(self, event):
        if self.engine:
            if not self.closing and self.engine.options.recording:
                choice = QMessageBox.question(self, '结束录制', '停止录制、保存视频后退出？',
                                              QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                              QMessageBox.StandardButton.No)
                if choice != QMessageBox.StandardButton.Yes:
                    event.ignore()
                    return
            self.closing = True
            if self.engine.options.recording and self.prompt.recording_state != 'saving':
                self._update_clock(time.monotonic())
            self._set_record_controls(False, 'saving' if self.engine.options.recording else 'idle')
            self.pending_options = None
            self.device_refresh_timer.stop()
            self._device_refresh_pending = False
            self.engine.stop()
            self.media_status.setText('正在结束并保存，请稍候…')
            event.ignore()
            return
        self.closing = True
        self.device_refresh_timer.stop()
        self._device_refresh_pending = False
        self._save_settings()
        self.ui_timer.stop()
        self.speech.stop()
        self.prompt.hide()
        self.preview_window.hide()
        if self.help_window is not None:
            self.help_window.hide()
        if self.source_link.dialog is not None:
            self.source_link.dialog.close()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName('惠风')
    app.setFont(QFont('Microsoft YaHei UI', 10))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
