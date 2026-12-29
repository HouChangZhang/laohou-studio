# SPDX-License-Identifier: GPL-3.0-only
"""DirectShow capture with one device session, independent preview and ASR drains."""
from __future__ import annotations
# HFET | WarmU.World | source-fingerprint: 4551a406e6104411885a81aff0ea0ae4
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 4551a406e6104411885a81aff0ea0ae4"
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
import os
import math
import re
import socket
import subprocess
import sys
import threading
import time
import uuid

from PySide6.QtCore import QObject, Signal

PREVIEW_WIDTH, PREVIEW_HEIGHT = 640, 360
PREVIEW_FPS = 30
DEFAULT_FORMAT = '1080p · 60 帧'
NATIVE_FORMAT = '跟随摄像头输出'
FORMATS = {DEFAULT_FORMAT: (1920, 1080, 60), '4K · 30 帧': (3840, 2160, 30), NATIVE_FORMAT: None}
CREATE_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0


@dataclass(frozen=True)
class Device:
    kind: str
    name: str
    identifier: str


@dataclass(frozen=True)
class CaptureOptions:
    camera: Device
    microphone: Device
    format_name: str = DEFAULT_FORMAT
    title: str = '口播'
    output_dir: Path | None = None
    recording: bool = False
    encoder: str = '自动选择'


def ffmpeg_path() -> str:
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
    bundled = base / 'bin' / 'ffmpeg.exe'
    if bundled.exists():
        return str(bundled)
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def safe_title(title: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_', title).strip(' ._')[:90].rstrip(' .')
    return cleaned or '口播'


def reserve_paths(folder: Path, title: str, when: datetime | None = None):
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    raw_dir = folder / '录制保护文件'
    raw_dir.mkdir(exist_ok=True)
    stem = f'{(when or datetime.now()).strftime("%Y-%m-%d_%H-%M-%S")}_{safe_title(title)}'
    i = 1
    while True:
        name = stem if i == 1 else f'{stem}_{i:03d}'
        final, raw = folder / f'{name}.mp4', raw_dir / f'{name}.mkv'
        # The reservation prevents two app instances choosing the same title.
        marker = raw_dir / f'{name}.reserved'
        if not final.exists() and not raw.exists():
            try:
                with marker.open('x', encoding='utf-8') as f:
                    f.write(f'{date.today()} {os.getpid()} {uuid.uuid4()}\n')
                return raw, final
            except FileExistsError:
                pass
        i += 1


def parse_devices(text: str) -> list[Device]:
    found = []
    pending = []
    for line in text.splitlines():
        match = re.search(r'"(.*)"\s+\(([^)]*)\)\s*$', line)
        if match:
            # Every header owns its next alternative name, including unusable
            # (none)/(unknown) filters. Never attach their IDs to the last mic.
            pending = []
            name, kinds = match.groups()
            for kind in (item.strip() for item in kinds.split(',')):
                if kind in ('video', 'audio'):
                    pending.append(len(found))
                    found.append(Device(kind, name, name))
        else:
            alt = re.search(r'Alternative name "(.*?)"', line)
            if alt:
                for index in pending:
                    old = found[index]
                    found[index] = Device(old.kind, old.name, alt.group(1))
                pending = []
    return found


def enumerate_devices() -> list[Device]:
    return device_snapshot()[0]


def device_snapshot():
    result = subprocess.run([ffmpeg_path(), '-hide_banner', '-list_devices', 'true', '-f', 'dshow', '-i', 'dummy'],
                            capture_output=True, timeout=15, creationflags=CREATE_FLAGS)
    raw = result.stderr.decode('utf-8', errors='replace')
    return parse_devices(raw), raw


def device_formats(device: Device) -> str:
    result = subprocess.run([ffmpeg_path(), '-hide_banner', '-list_options', 'true', '-f', 'dshow',
                             '-i', 'video=' + device.identifier], capture_output=True, timeout=15, creationflags=CREATE_FLAGS)
    lines = result.stderr.decode('utf-8', errors='replace').splitlines()
    return '\n'.join(re.sub(r'^\[dshow @ [^]]+\]\s*', '', x) for x in lines
                     if any(k in x for k in ('fps=', 'pixel_format', 'vcodec=', 'Could not', 'Error')))


def input_arguments(options: CaptureOptions, native=False, camera_only=False):
    args = ['-thread_queue_size', '1024', '-rtbufsize', '512M', '-f', 'dshow',
            '-use_video_device_timestamps', 'false']
    # Some virtual cameras report uptime instead of graph-relative timestamps.
    # DirectShow's shared graph clock preserves alignment with the microphone.
    if not camera_only:
        args += ['-audio_buffer_size', '100']
    fmt = FORMATS[options.format_name]
    if fmt and not native:
        w, h, fps = fmt
        args += ['-video_size', f'{w}x{h}', '-framerate', str(fps)]
    source = f'video={options.camera.identifier}'
    if not camera_only:
        source += f':audio={options.microphone.identifier}'
    return args + ['-i', source]


def parse_input_format(text):
    """Parse input metadata, never the downscaled preview/output stream."""
    active = False
    for line in text.splitlines():
        if line.startswith('Input #0,'):
            active = True
        elif re.match(r'(Input #|Output #|Stream mapping:)', line):
            active = False
        if active and re.search(r'Stream #0:\d+.*Video:', line):
            size = re.search(r'\b(\d{2,5})x(\d{2,5})\b', line)
            rate = re.search(r'\b(\d+(?:\.\d+)?) fps\b', line)
            if size and rate:
                return int(size[1]), int(size[2]), float(rate[1])
    return None


def format_label(actual):
    return f'{actual[0]} × {actual[1]} · {actual[2]:g} 帧/秒' if actual else '输入规格待确认'


def format_matches(requested, actual):
    return bool(actual and (requested is None or (
        sorted(requested[:2]) == sorted(actual[:2]) and abs(requested[2] - actual[2]) <= 0.12)))


def require_recording_format(options, actual):
    if options.recording and not format_matches(FORMATS[options.format_name], actual):
        raise RuntimeError(f'摄像头实际输出 {format_label(actual)}，与所选 {options.format_name} 不符。\n'
                           '请调整摄像头或上游视频软件的输出规格后重试；也可在本软件选择“跟随摄像头输出”，按实际规格录制。')


@dataclass(frozen=True)
class CameraChoice:
    native: bool
    actual: tuple
    log: str = ''


def run_camera_probe(options, native, stop):
    """One frame, no audio or saved media. Cancellable before starting a take."""
    command = [ffmpeg_path(), '-hide_banner', '-loglevel', 'info',
               *input_arguments(options, native=native, camera_only=True),
               '-map', '0:v:0', '-frames:v', '1', '-an', '-f', 'null', '-']
    proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, creationflags=CREATE_FLAGS)
    began = time.monotonic()
    try:
        while True:
            if stop.is_set():
                raise InterruptedError('已取消打开摄像头。')
            if time.monotonic() - began > 18:
                raise RuntimeError('摄像头打开超时。请检查设备连接、Windows摄像头权限；使用虚拟摄像头时还需在上游软件开启输出。')
            try:
                _, stderr = proc.communicate(timeout=0.2)
                return proc.returncode, stderr.decode('utf-8', errors='replace')
            except subprocess.TimeoutExpired:
                continue
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if proc.stderr:
            proc.stderr.close()


def negotiate_camera(options, stop):
    native = FORMATS[options.format_name] is None
    attempts = []
    for _ in range(2):
        if stop.is_set():
            raise InterruptedError('已取消打开摄像头。')
        code, detail = run_camera_probe(options, native, stop)
        attempts.append(('摄像头默认输出' if native else options.format_name) + '\n' + detail)
        if stop.is_set():
            raise InterruptedError('已取消打开摄像头。')
        if code == 0:
            actual = parse_input_format(detail)
            if not actual:
                raise RuntimeError('摄像头已打开，但未能确认实际分辨率和帧率。\n' + detail[-2000:])
            require_recording_format(options, actual)
            return CameraChoice(native, actual, '\n'.join(attempts))
        if not native and 'Could not set video options' in detail:
            native = True
            continue
        break
    raise RuntimeError('摄像头未能打开。请检查连接、权限或其他软件占用；虚拟摄像头需先开启上游输出。可点击“检查规格”。\n' + '\n'.join(attempts)[-3500:])


ENCODER_ARGS = {
    'h264_nvenc': ['-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', '21', '-b:v', '0'],
    'h264_qsv': ['-c:v', 'h264_qsv', '-preset', 'veryfast', '-global_quality', '23'],
    'h264_amf': ['-c:v', 'h264_amf', '-quality', 'speed', '-rc', 'cqp', '-qp_i', '21', '-qp_p', '23'],
    'libx264': ['-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '20'],
}
ENCODER_LABELS = {'h264_nvenc': 'NVIDIA 硬件编码', 'h264_qsv': 'Intel 硬件编码',
                  'h264_amf': 'AMD 硬件编码', 'libx264': 'CPU 软件编码'}
_encoder_cache = {}


def choose_encoder(requested: str, fmt=None) -> str:
    if requested == 'CPU 软件编码':
        return 'libx264'
    w, h, fps = fmt or (1920, 1080, 30)
    key = (requested, w, h, fps)
    if key in _encoder_cache:
        return _encoder_cache[key]
    candidates = [k for k, v in ENCODER_LABELS.items() if v == requested] if requested != '自动选择' else ['h264_nvenc', 'h264_qsv', 'h264_amf']
    for codec in candidates:
        try:
            proc = subprocess.run([ffmpeg_path(), '-v', 'error', '-f', 'lavfi', '-i',
                                   f'color=size={w}x{h}:rate={fps}', '-frames:v', '3',
                                   *ENCODER_ARGS[codec], '-pix_fmt', 'yuv420p', '-f', 'null', '-'],
                                  capture_output=True, timeout=12, creationflags=CREATE_FLAGS)
            if proc.returncode == 0:
                _encoder_cache[key] = codec
                return codec
        except subprocess.TimeoutExpired:
            continue
    if requested != '自动选择':
        raise RuntimeError('所选硬件编码器在这台电脑上不可用，请改用自动选择。')
    _encoder_cache[key] = 'libx264'
    return 'libx264'


def build_command(options: CaptureOptions, audio_port: int, raw_path: Path | None, codec: str,
                  source_args=None, native=False, actual_format=None):
    args = [ffmpeg_path(), '-hide_banner', '-loglevel', 'info', '-n']
    args += source_args if source_args is not None else input_arguments(options, native=native)
    video, audio = ('0:v:0', '1:a:0') if source_args is not None else ('0:v:0', '0:a:0')
    if raw_path:
        frame_rate = (actual_format or FORMATS[options.format_name] or (0,0,30))[2]
        args += ['-map', video, '-map', audio, *ENCODER_ARGS[codec], '-g', str(max(1,round(frame_rate*2))), '-pix_fmt', 'yuv420p',
                 '-fps_mode', 'passthrough',
                 '-c:a', 'aac', '-b:a', '192k', '-max_muxing_queue_size', '2048', '-f', 'matroska', str(raw_path)]
    args += ['-map', video, '-an', '-vf',
             f'fps={PREVIEW_FPS},scale=640:360:force_original_aspect_ratio=decrease,pad=640:360:(ow-iw)/2:(oh-ih)/2',
             '-pix_fmt', 'rgb24', '-c:v', 'rawvideo', '-threads:v', '1', '-f', 'rawvideo', 'pipe:1',
             '-map', audio, '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le',
             '-flush_packets', '1', '-f', 's16le', f'tcp://127.0.0.1:{audio_port}?tcp_nodelay=1']
    return args


def media_duration(path):
    probe = subprocess.run([ffmpeg_path(), '-hide_banner', '-i', str(path)], capture_output=True,
                           timeout=20, creationflags=CREATE_FLAGS)
    detail = probe.stderr.decode('utf-8', errors='replace')
    match = re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)', detail)
    if not match or 'Video:' not in detail or 'Audio:' not in detail:
        raise RuntimeError('未能确认录制文件的时长和音视频轨，原始文件已保留。\n' + detail[-1200:])
    return int(match[1])*3600 + int(match[2])*60 + float(match[3])


def validate_media_timeline(duration, audio_seconds, elapsed):
    expected = max(audio_seconds, elapsed)
    if duration is None or not math.isfinite(duration) or duration <= 0 or expected <= 0:
        raise RuntimeError('录制文件时间轴无法确认，已保留原始文件。')
    # A genuine timeline must agree with samples/capture time. Never trim a
    # bad timestamp gap or pad frames to pretend that the take was valid.
    if abs(duration-expected) > max(2., expected*.03):
        raise RuntimeError(f'录制文件时间轴异常：文件标记 {duration:.1f} 秒，本次采集约 {expected:.1f} 秒。已保留原始文件，请复制诊断信息。')


class CaptureEngine(QObject):
    frame = Signal(bytes)
    pcm = Signal(bytes, float)
    started = Signal(str)
    info = Signal(str)
    failed = Signal(str)
    finished = Signal(object)
    device_state = Signal(str, str, str)

    def __init__(self, options: CaptureOptions, source_args=None, parent=None):
        super().__init__(parent)
        self.options, self.source_args = options, source_args
        self.stop_requested = threading.Event()
        self.worker = None
        self.process = None
        self.raw_path = self.final_path = None
        self.log = deque(maxlen=100)
        self.had_frame = False
        self.last_frame_at = 0.0
        self.first_frame_at = 0.0
        self.last_audio_at = 0.0
        self.had_audio = False
        self.audio_sink = None
        self.audio_level = 0
        self.audio_bytes = 0
        self.first_audio_at = 0.0
        self.max_audio_gap = 0.0
        self.capture_began = 0.0
        self.capture_ended = 0.0
        self.device_errors = set()
        self._frame_lock = threading.Lock()
        self._latest_frame = None
        self._audio_done = threading.Event()
        self._listen = None
        self.actual_format = None
        self.format_problem = ''
        self.negotiation_log = ''
        self._input_lines = []
        self._format_seen = threading.Event()

    def start(self):
        self.worker = threading.Thread(target=self._run, name='capture-session', daemon=True)
        self.worker.start()

    def stop(self):
        self.stop_requested.set()

    def take_frame(self):
        with self._frame_lock:
            frame, self._latest_frame = self._latest_frame, None
            return frame

    def capture_elapsed(self):
        starts = [t for t in (self.first_frame_at,self.first_audio_at) if t > 0]
        return max(0.,self.capture_ended-min(starts)) if starts and self.capture_ended else 0.

    def _read_video(self):
        size = PREVIEW_WIDTH * PREVIEW_HEIGHT * 3
        try:
            while True:
                data = bytearray()
                while len(data) < size:
                    block = self.process.stdout.read(size - len(data))
                    if not block:
                        return
                    data.extend(block)
                self.last_frame_at = time.monotonic()
                with self._frame_lock:
                    self._latest_frame = bytes(data)
                if not self.had_frame:
                    self._format_seen.wait(timeout=2)
                    if not self._format_seen.is_set():
                        self.format_problem = '未能确认当前采集的实际分辨率和帧率，已停止。请点击“检查规格”。'
                        self.stop_requested.set()
                    if self.format_problem:
                        return
                    self.had_frame = True
                    self.first_frame_at = self.last_frame_at
                    self.device_state.emit('video', 'live', format_label(self.actual_format))
                    self.started.emit(('录制中 · ' if self.options.recording else '预览中 · ') + format_label(self.actual_format))
        except (OSError, ValueError):
            return

    def _read_audio(self):
        try:
            self._listen.settimeout(1)
            connection = None
            while not self._audio_done.is_set():
                try:
                    connection, _ = self._listen.accept()
                    break
                except socket.timeout:
                    continue
            if connection is None:
                return
            with connection:
                connection.settimeout(1)
                while not self._audio_done.is_set():
                    try:
                        block = connection.recv(3200)
                        if not block:
                            return
                        self._deliver_audio(block, time.perf_counter())
                    except socket.timeout:
                        continue
        except (OSError, ValueError):
            return

    def _deliver_audio(self, block, captured_at):
        now = time.monotonic()
        if self.last_audio_at:
            self.max_audio_gap = max(self.max_audio_gap, now-self.last_audio_at)
        self.last_audio_at = now
        self.audio_bytes += len(block)
        if not self.had_audio:
            self.had_audio = True
            self.first_audio_at = now
            self.device_state.emit('audio', 'live', '已收到音频数据')
        n = len(block)-len(block)%2
        if n:
            samples = memoryview(block[:n]).cast('h')
            self.audio_level = int(min(100, math.sqrt(sum(s*s for s in samples)/len(samples))/70))
        if self.audio_sink is not None:
            try:
                self.audio_sink(block, captured_at)
            except Exception as exc:
                self.audio_sink = None
                self.info.emit('语音跟随通道暂不可用，录像继续：' + str(exc))
        self.pcm.emit(block, captured_at)

    def _read_log(self):
        try:
            for line in iter(self.process.stderr.readline, b''):
                message = line.decode('utf-8', errors='replace').strip()
                if message:
                    self.log.append(message)
                    if not self._format_seen.is_set():
                        self._input_lines.append(message)
                        actual = parse_input_format('\n'.join(self._input_lines))
                        if actual:
                            self.actual_format = actual
                            try:
                                require_recording_format(self.options, actual)
                            except RuntimeError as exc:
                                self.format_problem = str(exc)
                                self.stop_requested.set()
                            self._format_seen.set()
        except (OSError, ValueError):
            pass

    def _run(self):
        result = {'recording': self.options.recording, 'ok': False, 'path': None, 'raw': None, 'error': ''}
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._listen = listener
        readers = []
        forced = False
        try:
            native = False
            self.device_state.emit('video', 'checking', '正在确认输出规格')
            self.device_state.emit('audio', 'checking', '等待打开麦克风')
            if self.source_args is None:
                self.info.emit('正在确认摄像头实际输出…')
                choice = negotiate_camera(self.options, self.stop_requested)
                native, self.actual_format, self.negotiation_log = choice.native, choice.actual, choice.log
                self.info.emit(('兼容连接 · ' if native else '') + format_label(self.actual_format))
                self.device_state.emit('video', 'ready', format_label(self.actual_format))
            codec = 'libx264'
            if self.options.recording:
                self.info.emit('正在检查编码能力…')
                codec = choose_encoder(self.options.encoder, self.actual_format or FORMATS[self.options.format_name])
                self.info.emit(ENCODER_LABELS[codec] + (' · 4K 请留意电脑负载' if codec == 'libx264' and '4K' in self.options.format_name else ''))
                if self.stop_requested.is_set():
                    result['cancelled'] = True
                    return
                self.raw_path, self.final_path = reserve_paths(self.options.output_dir, self.options.title)
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            command = build_command(self.options, listener.getsockname()[1], self.raw_path, codec, self.source_args,
                                    native=native, actual_format=self.actual_format)
            if self.stop_requested.is_set():
                result['cancelled'] = True
                return
            self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE, creationflags=CREATE_FLAGS, bufsize=0)
            for reader in (self._read_audio, self._read_video, self._read_log):
                thread = threading.Thread(target=reader, daemon=True)
                readers.append(thread)
                thread.start()
            began = time.monotonic()
            self.capture_began = began
            reason = ''
            while self.process.poll() is None:
                if not self.had_frame and time.monotonic() - began > 25:
                    reason = '设备打开超时。请检查摄像头与麦克风连接、Windows权限、虚拟摄像头的上游输出，并点击“检查规格”。'
                    self.device_errors.add('video')
                    self.device_state.emit('video', 'error', '打开超时，未收到画面')
                    if not self.had_audio:
                        self.device_errors.add('audio')
                        self.device_state.emit('audio', 'error', '打开超时，未收到音频')
                    self.stop_requested.set()
                if self.had_frame and time.monotonic() - self.last_frame_at > 15:
                    reason = '摄像头长时间没有画面，录制已停止。请检查连接或降低录制规格。'
                    self.device_errors.add('video')
                    self.device_state.emit('video', 'error', '画面数据中断')
                    self.stop_requested.set()
                if self.had_frame and time.monotonic() - (self.last_audio_at or self.first_frame_at) > 5:
                    reason = '麦克风超过5秒未提供音频数据，已停止采集并保留现有文件。请检查连接后刷新设备。'
                    self.device_errors.add('audio')
                    self.device_state.emit('audio', 'error', '音频数据中断')
                    self.stop_requested.set()
                if self.stop_requested.is_set():
                    self.capture_ended = time.monotonic()
                    try:
                        self.process.stdin.write(b'q\n')
                        self.process.stdin.flush()
                    except (OSError, ValueError):
                        pass
                    try:
                        self.process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        forced = True
                        self.process.terminate()
                        self.process.wait(timeout=5)
                    break
                time.sleep(0.05)
            for thread in readers:
                if thread.name != threading.current_thread().name:
                    thread.join(timeout=1)
            code = self.process.poll()
            if not self.capture_ended:
                self.capture_ended = time.monotonic()
            reason = self.format_problem or reason
            if self.stop_requested.is_set() and not self.had_frame and code in (0, 255) and not forced and not reason:
                result['cancelled'] = True
                return
            if code != 0 or not self.had_frame or forced or reason:
                detail = '\n'.join(list(self.log)[-12:])
                raise RuntimeError(reason or f'采集未正常结束（返回 {code}）。\n请确认摄像头和麦克风可用，且支持选择的分辨率/帧率。\n{detail}')
            if self.raw_path:
                duration = media_duration(self.raw_path)
                elapsed = self.capture_elapsed()
                validate_media_timeline(duration, self.audio_bytes/32000., elapsed)
                self.info.emit('正在保存 MP4，请稍候…')
                converted = subprocess.run([ffmpeg_path(), '-hide_banner', '-v', 'error', '-n', '-i', str(self.raw_path),
                                             '-map', '0:v:0', '-map', '0:a:0', '-c', 'copy', '-movflags', '+faststart',
                                             str(self.final_path)], capture_output=True, timeout=600, creationflags=CREATE_FLAGS)
                if converted.returncode != 0 or not self.final_path.exists() or self.final_path.stat().st_size < 1000:
                    raise RuntimeError('MP4 保存未完成，原始录制文件已保留。\n' + converted.stderr.decode('utf-8', errors='replace')[-1500:])
                validate_media_timeline(media_duration(self.final_path),self.audio_bytes/32000.,elapsed)
                result['duration_seconds'] = duration
                result['path'] = str(self.final_path)
            result['ok'] = True
        except InterruptedError:
            result['cancelled'] = True
        except Exception as exc:
            result['error'] = str(exc)
            message = str(exc)
            failed_devices = set()
            for line in message.splitlines():
                binding = re.search(r'Unable to BindToObject for (.+)$', line)
                if binding:
                    # The final input address mentions both IDs. Only the
                    # specific binding failure line identifies the failed one.
                    identifier = binding[1].strip()
                    for device in (self.options.camera, self.options.microphone):
                        if identifier == device.identifier:
                            failed_devices.add(device.kind)
                if 'audio only device' in line:
                    failed_devices.add('audio')
                if any(token in line for token in ('摄像头未能打开', '摄像头打开超时', 'Could not set video options',
                                                    'Could not find video device', '未能确认当前采集的实际分辨率',
                                                    '摄像头实际输出', '未能确认实际分辨率')):
                    failed_devices.add('video')
            for kind in failed_devices:
                self.device_errors.add(kind)
                self.device_state.emit(kind, 'error', '麦克风打开失败，请刷新设备' if kind == 'audio' else '摄像头打开失败，请检查规格')
            if self.raw_path and self.raw_path.exists():
                result['error'] += f'\n已保留原始文件：{self.raw_path}'
            self.failed.emit(result['error'])
        finally:
            if self.raw_path and self.raw_path.is_file() and self.raw_path.stat().st_size:
                result['raw'] = str(self.raw_path)
            result['actual_format'] = self.actual_format
            result['device_errors'] = sorted(self.device_errors)
            result['capture_diagnostics'] = {'audio_seconds':self.audio_bytes/32000.,
                'audio_max_gap_seconds':self.max_audio_gap,
                'elapsed_seconds':self.capture_elapsed(),
                'camera_clock':'DirectShow shared graph clock' if self.source_args is None else 'synthetic test source'}
            self._audio_done.set()
            listener.close()
            proc = self.process
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            for thread in readers:
                thread.join(timeout=1)
            if proc is not None:
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream:
                        stream.close()
            self.finished.emit(result)
