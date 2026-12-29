# SPDX-License-Identifier: GPL-3.0-only
"""Offline recognizer. Audio ingestion never blocks the capture engine."""
# HFET | WarmU.World | source-fingerprint: 1cbcddcf0fe54ec29c420a0a67eecfa0
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 1cbcddcf0fe54ec29c420a0a67eecfa0"
from pathlib import Path
import queue
import threading
import time
import numpy as np
from PySide6.QtCore import QObject, Signal

MODEL_NAME = 'sherpa-onnx-streaming-zipformer-zh-int8-2025-06-30'
MAX_AUDIO_AGE = 0.8


def create_recognizer(model_path: Path):
    filenames = ('tokens.txt', 'encoder.int8.onnx', 'decoder.onnx', 'joiner.int8.onnx')
    if not all((model_path / name).is_file() for name in filenames):
        raise RuntimeError('缺少中文语音模型，仍可手动提词和录像。配置方法见“开源说明”。')
    import sherpa_onnx
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(model_path / 'tokens.txt'), encoder=str(model_path / 'encoder.int8.onnx'),
        decoder=str(model_path / 'decoder.onnx'), joiner=str(model_path / 'joiner.int8.onnx'),
        num_threads=2, sample_rate=16000, enable_endpoint_detection=True,
        rule1_min_trailing_silence=1.5, rule2_min_trailing_silence=0.7,
        rule3_min_utterance_length=15, decoding_method='modified_beam_search',
        max_active_paths=4, provider='cpu')


class SpeechWorker(QObject):
    ready = Signal()
    transcript = Signal(str, bool, object)
    failed = Signal(str)
    lagged = Signal()

    def __init__(self, model_path: Path, parent=None):
        super().__init__(parent)
        self.model_path = model_path
        self._state_lock = threading.RLock()
        self.audio = queue.Queue(maxsize=8)
        self.enabled = threading.Event()
        self.running = threading.Event()
        self.running.set()
        self.thread = None
        self.segment = 0
        self.generation = 0
        self.accept_after = time.perf_counter()
        self.last_lag_notice = 0.0
        self.decode_seconds = 0.0
        self.audio_seconds = 0.0

    def start(self):
        self.thread = threading.Thread(target=self._run, name='offline-recognizer', daemon=True)
        self.thread.start()

    def set_enabled(self, enabled: bool):
        with self._state_lock:
            if enabled:
                self.enabled.set()
            else:
                self.enabled.clear()
            self.reset()

    def reset(self):
        with self._state_lock:
            self.accept_after = time.perf_counter()
            self.generation += 1
            self._drain()

    def _drain(self):
        while True:
            try:
                self.audio.get_nowait()
            except queue.Empty:
                break

    def _lag(self):
        with self._state_lock:
            self.reset()
            now = time.perf_counter()
            if now - self.last_lag_notice > 3:
                self.last_lag_notice = now
                self.lagged.emit()

    def accept(self, data: bytes, captured_at: float | None = None):
        # Audio now arrives directly from the reader thread. Checking the seek
        # boundary and assigning a generation must be atomic with GUI reset().
        with self._state_lock:
            if not self.enabled.is_set() or not self.running.is_set():
                return
            captured_at = time.perf_counter() if captured_at is None else captured_at
            if captured_at < self.accept_after:
                return
            if time.perf_counter() - captured_at > MAX_AUDIO_AGE:
                self._lag()
                return
            try:
                self.audio.put_nowait((self.generation, captured_at, data))
            except queue.Full:
                self._lag()
                self.audio.put_nowait((self.generation, captured_at, data))

    def stop(self):
        with self._state_lock:
            self.running.clear()
            self.enabled.clear()
            self._drain()

    def _run(self):
        try:
            recognizer = create_recognizer(self.model_path)
            stream = recognizer.create_stream()
            self.ready.emit()
            tail = b''
            last_text = ''
            active_generation = self.generation
            while self.running.is_set():
                try:
                    generation, captured_at, data = self.audio.get(timeout=0.2)
                except queue.Empty:
                    continue
                if not self.enabled.is_set():
                    continue
                if generation != self.generation:
                    continue
                if time.perf_counter() - captured_at > MAX_AUDIO_AGE:
                    self._lag()
                    continue
                if generation != active_generation:
                    stream = recognizer.create_stream()
                    self.segment = 0
                    active_generation = generation
                    tail, last_text = b'', ''
                data = tail + data
                n = len(data) - len(data) % 2
                data, tail = data[:n], data[n:]
                if not data:
                    continue
                samples = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0
                began = time.perf_counter()
                stream.accept_waveform(16000, samples)
                while recognizer.is_ready(stream):
                    recognizer.decode_stream(stream)
                self.decode_seconds += time.perf_counter() - began
                self.audio_seconds += len(samples) / 16000
                if generation != self.generation or not self.enabled.is_set():
                    continue
                final = recognizer.is_endpoint(stream)
                text = recognizer.get_result(stream)
                if text and (text != last_text or final):
                    self.transcript.emit(text, bool(final), active_generation * 1000000 + self.segment)
                    last_text = text
                if final:
                    recognizer.reset(stream)
                    self.segment += 1
                    last_text = ''
        except Exception as exc:
            self.failed.emit(str(exc))
