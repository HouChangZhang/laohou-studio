# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 07744d9a550042d9bd82cd26557c9967
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 07744d9a550042d9bd82cd26557c9967"
import unittest
from unittest.mock import patch
import threading
import io
from types import SimpleNamespace
from media import (CaptureOptions, Device, DEFAULT_FORMAT, NATIVE_FORMAT,
                   negotiate_camera, parse_input_format, format_matches, input_arguments)
from media import CaptureEngine


def log(w=1920, h=1080, rate='60'):
    return f'Input #0, dshow, from video=x:\n  Stream #0:0: Video: rawvideo, nv12, {w}x{h}, {rate} fps, {rate} tbr\nOutput #0, null, to pipe:\n  Stream #0:0: Video: wrapped_avframe, 640x360, 12 fps\n'


class CaptureCompatibilityTests(unittest.TestCase):
    def options(self, name=DEFAULT_FORMAT, recording=False):
        return CaptureOptions(Device('video', 'Demo USB Camera', '@cam'), Device('audio', 'Wireless', '@mic'), name, recording=recording)

    def test_only_failed_video_format_retries_native(self):
        with patch('media.run_camera_probe', side_effect=[(4294967291, 'Could not set video options'), (0, log())]) as run:
            choice = negotiate_camera(self.options(recording=True), threading.Event())
        self.assertTrue(choice.native)
        self.assertEqual(choice.actual, (1920, 1080, 60.0))
        self.assertEqual(run.call_count, 2)

    def test_other_errors_do_not_retry(self):
        with patch('media.run_camera_probe', return_value=(1, 'Could not run graph')) as run:
            with self.assertRaisesRegex(RuntimeError, '摄像头'):
                negotiate_camera(self.options(), threading.Event())
        self.assertEqual(run.call_count, 1)

    def test_native_30_is_not_reported_as_60_recording(self):
        with patch('media.run_camera_probe', side_effect=[(1, 'Could not set video options'), (0, log(rate='30'))]):
            with self.assertRaisesRegex(RuntimeError, '30.*60'):
                negotiate_camera(self.options(recording=True), threading.Event())

    def test_preview_can_show_actual_30_and_explicit_native_can_record(self):
        with patch('media.run_camera_probe', side_effect=[(1, 'Could not set video options'), (0, log(rate='30'))]):
            self.assertEqual(negotiate_camera(self.options(), threading.Event()).actual[2], 30)
        with patch('media.run_camera_probe', return_value=(0, log(rate='30'))):
            self.assertEqual(negotiate_camera(self.options(NATIVE_FORMAT, True), threading.Event()).actual[2], 30)

    def test_cancel_never_probes_or_retries(self):
        stop = threading.Event()
        stop.set()
        with patch('media.run_camera_probe') as run:
            with self.assertRaises(InterruptedError):
                negotiate_camera(self.options(), stop)
        run.assert_not_called()

    def test_parse_input_only_and_fractional_fps(self):
        actual = parse_input_format(log(rate='59.94'))
        self.assertEqual(actual, (1920, 1080, 59.94))
        self.assertTrue(format_matches((1920, 1080, 60), actual))
        self.assertIsNone(parse_input_format('Output #0, null:\nStream #0:0: Video: rawvideo, 640x360, 12 fps'))

    def test_native_input_does_not_force_or_convert_video(self):
        args = input_arguments(self.options(), native=True)
        self.assertNotIn('-video_size', args)
        self.assertNotIn('-framerate', args)
        self.assertNotIn('-r', args)

    def test_user_cancel_after_probe_before_first_frame_is_not_failure(self):
        engine = CaptureEngine(self.options())
        result = []
        engine.finished.connect(result.append)
        proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(), stderr=io.BytesIO(), poll=lambda: 0)
        def launch(*args, **kwargs):
            engine.stop()
            return proc
        listener = SimpleNamespace(bind=lambda *a: None, listen=lambda *a: None,
                                   getsockname=lambda: ('127.0.0.1', 1234), close=lambda: None)
        with (patch('media.negotiate_camera', return_value=SimpleNamespace(native=True, actual=(1920,1080,60), log='')),
                patch('media.socket.socket', return_value=listener), patch('media.ffmpeg_path', return_value='ffmpeg.exe'),
                patch('media.subprocess.Popen', side_effect=launch),
                patch.object(engine, '_read_audio')):
            engine._run()
        self.assertTrue(result[-1]['cancelled'])
        self.assertEqual(result[-1]['error'], '')
        self.assertIsNone(result[-1]['raw'])


if __name__ == '__main__':
    unittest.main()
