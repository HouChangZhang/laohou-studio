# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 9e217a8842534b2b9336fa0698cdbefb
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 9e217a8842534b2b9336fa0698cdbefb"
import unittest
import time
import threading
from pathlib import Path
from unittest.mock import patch
from media import CaptureEngine,CaptureOptions,Device,input_arguments,build_command


class RealtimeCaptureTests(unittest.TestCase):
    def options(self):
        return CaptureOptions(Device('video','Demo Camera','@v'),Device('audio','wireless','@a'))

    def test_camera_and_mic_share_the_capture_graph_clock(self):
        args=input_arguments(self.options())
        self.assertEqual(args[args.index('-use_video_device_timestamps')+1],'false')
        self.assertLessEqual(int(args[args.index('-audio_buffer_size')+1]),100)
        probe=input_arguments(self.options(),native=True,camera_only=True)
        self.assertEqual(probe[probe.index('-use_video_device_timestamps')+1],'false')
        self.assertNotIn('-audio_buffer_size',probe)

    def test_preview_uses_thirty_frames_without_changing_recording_rate(self):
        command=build_command(self.options(),12345,Path('test.mkv'),'libx264')
        raw_end=command.index('test.mkv')
        self.assertNotIn('-r',command[:raw_end])
        self.assertIn('fps=30',command[command.index('-vf')+1])
        self.assertEqual(command[command.index('-g')+1],'120')

    def test_audio_sink_runs_without_gui_event_processing(self):
        engine=CaptureEngine(self.options())
        arrived=threading.Event()
        blocks=[]
        engine.audio_sink=lambda data,at:(blocks.append((data,at,threading.get_ident())),arrived.set())
        packet=(1000).to_bytes(2,'little',signed=True)*800
        thread=threading.Thread(target=lambda:engine._deliver_audio(packet,time.perf_counter()))
        thread.start()
        self.assertTrue(arrived.wait(1))
        thread.join()
        self.assertEqual(blocks[0][0],packet)
        self.assertNotEqual(blocks[0][2],threading.get_ident())
        self.assertGreater(engine.audio_level,0)
        engine._deliver_audio(b'\0'*1600,time.perf_counter())
        self.assertEqual(engine.audio_level,0)
        self.assertEqual(engine.audio_bytes,3200)

    def test_broken_speech_sink_does_not_drop_recorded_audio(self):
        engine=CaptureEngine(self.options())
        def fail(*args): raise RuntimeError('recognizer gone')
        engine.audio_sink=fail
        engine._deliver_audio(b'\0'*1600,time.perf_counter())
        self.assertEqual(engine.audio_bytes,1600)
        self.assertIsNone(engine.audio_sink)
        self.assertFalse(engine.stop_requested.is_set())

    def test_eight_hour_metadata_is_rejected_for_short_capture(self):
        from media import validate_media_timeline
        with self.assertRaisesRegex(RuntimeError,'时间轴'):
            validate_media_timeline(30900.,50.,50.)
        validate_media_timeline(50.1,50.,50.3)
        validate_media_timeline(3601.,3600.,3600.5)

    def test_malformed_or_truncated_metadata_is_not_success(self):
        from media import validate_media_timeline
        for value in (None,0,float('inf'),float('nan'),20):
            with self.subTest(duration=value), self.assertRaises(RuntimeError):
                validate_media_timeline(value,50.,50.)

    def test_slow_device_opening_is_not_counted_as_recorded_content(self):
        from media import validate_media_timeline
        engine=CaptureEngine(self.options())
        engine.capture_began=10.
        engine.first_audio_at=18.
        engine.first_frame_at=18.2
        engine.capture_ended=20.
        self.assertEqual(engine.capture_elapsed(),2.)
        validate_media_timeline(2.,2.,engine.capture_elapsed())


if __name__=='__main__': unittest.main()
