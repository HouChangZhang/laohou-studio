# SPDX-License-Identifier: GPL-3.0-only
"""Verify real Windows minimize semantics without capture devices."""
# HFET | WarmU.World | source-fingerprint: cc40dad8303f409dacd5948aed2b6a1d
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | cc40dad8303f409dacd5948aed2b6a1d"
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from overlay import PromptWindow


qt = QApplication([])
window = PromptWindow()
window.resize(720, 720)
window.set_script('原生最小化回归测试。\n' * 100)
window.show()
result = {}
failures = []


def next_row():
    canvas = window.canvas
    return next(span['start'] for span in canvas.visible_spans()
                if span['rect'].top() > round(canvas.height()*.3))


def minimize_first():
    window.showMinimized()
    QTimer.singleShot(80, check_minimized_start)


def check_minimized_start():
    canvas = window.canvas
    result['native_platform'] = qt.platformName()
    result['minimized_is_visible'] = canvas.isVisible()
    result['window_is_minimized'] = window.isMinimized()
    if not window.isMinimized():
        failures.append('Native window did not enter minimized state')
    canvas.highlight_spoken(next_row()+1)
    result['started_while_minimized'] = canvas._transition_timer.isActive()
    if canvas._transition_timer.isActive():
        failures.append('A cross-row update started an animation while minimized')
    canvas._stop_transition()
    window.showNormal()
    QTimer.singleShot(80, minimize_during_transition)


def minimize_during_transition():
    canvas = window.canvas
    canvas.highlight_spoken(next_row()+1)
    result['started_while_normal'] = canvas._transition_timer.isActive()
    if not canvas._transition_timer.isActive():
        failures.append('Normal visible window did not start its row transition')
    window.showMinimized()
    QTimer.singleShot(40, finish)


def finish():
    canvas = window.canvas
    result['running_after_minimize_tick'] = canvas._transition_timer.isActive()
    if canvas._transition_timer.isActive():
        failures.append('An in-flight animation kept running after minimize')
    result['failures'] = failures
    result['result'] = 'FAIL' if failures else 'PASS'
    print(json.dumps(result, ensure_ascii=False))
    window.hide()
    qt.exit(1 if failures else 0)


QTimer.singleShot(80, minimize_first)
QTimer.singleShot(6000, lambda: qt.exit(2))
sys.exit(qt.exec())
