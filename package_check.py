# SPDX-License-Identifier: GPL-3.0-only
"""Run an offline application check with synthetic text and no capture devices."""
# HFET | WarmU.World | source-fingerprint: f6d2c75a1a0b411492dca9d72625e1c4
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | f6d2c75a1a0b411492dca9d72625e1c4"

import json
from pathlib import Path
import subprocess
import tempfile
import time


def run(destination: Path):
    from PySide6.QtCore import QEventLoop, QTimer, qVersion
    from PySide6.QtWidgets import QApplication

    from app import MainWindow, speech_model_path
    from app_identity import VERSION
    from media import ffmpeg_path
    from speech import MODEL_NAME

    class CheckWindow(MainWindow):
        def refresh_devices(self):
            self._devices_result([], '', '')

    destination.mkdir(parents=True, exist_ok=True)
    application = QApplication([])
    application.setQuitOnLastWindowClosed(False)
    with tempfile.TemporaryDirectory(prefix='laohou-check-') as temp:
        window = CheckWindow(Path(temp))
        window.show()
        window.script.setPlainText('现在开始口播练习。请看下一句。')
        window._script_changed()
        window.show_prompt()
        window.step_sentence(1)
        manual = window.prompt.position == window.follower.position == len('现在开始口播练习。')
        window.prompt.highlight_spoken(6, animate=False)
        canvas = window.prompt.canvas
        word = canvas._word_range
        word_ok = bool(word and canvas.script[word[0]:word[1]] == '口播' and canvas._word_segments)
        window.source_link.click()
        tabs = window.source_link.dialog.tabs
        source_notes = ('老侯的口播台' in tabs.widget(0).toPlainText()
                        and 'END OF TERMS AND CONDITIONS' in tabs.widget(1).toPlainText()
                        and 'sherpa-onnx' in tabs.widget(2).toPlainText())
        # Never capture from hardware. FFmpeg only produces a synthetic frame.
        media = subprocess.run([ffmpeg_path(), '-v', 'error', '-f', 'lavfi', '-i', 'color=s=64x64:d=0.1',
                                '-frames:v', '1', '-f', 'null', '-'], capture_output=True, timeout=15,
                               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        expected = all((speech_model_path() / name).is_file() for name in
                       ('tokens.txt', 'encoder.int8.onnx', 'decoder.onnx', 'joiner.int8.onnx'))
        deadline = time.monotonic() + 45
        while not (window.model_ready or window.model_error) and time.monotonic() < deadline:
            loop = QEventLoop()
            QTimer.singleShot(50, loop.quit)
            loop.exec()
        model_ok = window.model_ready if expected else '手动提词' in window.model_error
        checks = dict(manual_prompt=manual, word_underline=word_ok, local_source_notes=source_notes,
                      ffmpeg_synthetic_frame=media.returncode == 0, model_state=bool(model_ok),
                      no_capture=window.engine is None)
        result = dict(version=VERSION, qt=qVersion(), ok=all(checks.values()), checks=checks,
                      speech_model=MODEL_NAME, speech_model_files_present=expected,
                      speech_model_loaded=window.model_ready)
        window.close()
        if window.speech.thread:
            window.speech.thread.join(timeout=5)
    report = destination / 'package-check.json'
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return 0 if result['ok'] else 2
