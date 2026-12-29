# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 9cf12a7842b34d7991c0723c83a40fec
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 9cf12a7842b34d7991c0723c83a40fec"
import io
import itertools
import unittest
from unittest.mock import Mock, patch
from media import CaptureOptions, CaptureEngine, Device


class CaptureStatusErrorTests(unittest.TestCase):
    def run_engine(self, lines=(), timeout=False, audio_arrived=False):
        options = CaptureOptions(Device('video','Camera','@camera-id'), Device('audio','Mic','@mic-id'))
        engine = CaptureEngine(options, source_args=['synthetic'])
        engine.log.extend(lines)
        engine.had_audio = audio_arrived
        engine.last_audio_at = 25.0 if audio_arrived else 0.0
        results = []
        engine.finished.connect(results.append)
        proc = Mock(stdin=io.BytesIO(), stdout=io.BytesIO(), stderr=io.BytesIO())
        proc.poll.side_effect = [None,0,0] if timeout else [-5,-5,-5]
        with patch('media.subprocess.Popen',return_value=proc), patch('media.threading.Thread'), \
             patch('media.socket.socket'), patch('media.ffmpeg_path',return_value='ffmpeg'), \
             patch('media.time.monotonic',side_effect=itertools.chain([0.],itertools.repeat(26.))):
            engine._run()
        self.assertEqual(len(results),1)
        return results[0]

    def test_camera_binding_error_does_not_blame_mic_in_combined_address(self):
        result = self.run_engine(['[dshow @ 1] Unable to BindToObject for @camera-id',
                                 'Error opening input file video=@camera-id:audio=@mic-id.'])
        self.assertEqual(result['device_errors'],['video'])

    def test_mic_binding_error_identifies_the_microphone(self):
        result = self.run_engine(['[dshow @ 1] Unable to BindToObject for @mic-id',
                                 'Error opening input file video=@camera-id:audio=@mic-id.'])
        self.assertEqual(result['device_errors'],['audio'])

    def test_startup_timeout_marks_missing_video_and_audio(self):
        result = self.run_engine(timeout=True)
        self.assertEqual(result['device_errors'],['audio','video'])
        self.assertIn('超时',result['error'])

    def test_startup_video_timeout_does_not_blame_flowing_audio(self):
        result = self.run_engine(timeout=True,audio_arrived=True)
        self.assertEqual(result['device_errors'],['video'])


if __name__ == '__main__':
    unittest.main()
