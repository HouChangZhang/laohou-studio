# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 72a1bc010a794e0caa365424ce5e17e1
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 72a1bc010a794e0caa365424ce5e17e1"
from pathlib import Path
import time
import unittest
import queue
import threading
from unittest.mock import patch
import numpy as np
from speech import SpeechWorker


class LiveAudioQueueTests(unittest.TestCase):
    def test_reset_cannot_relabel_an_inflight_old_packet_as_new_speech(self):
        worker=SpeechWorker(Path('unused'))
        worker.set_enabled(True)
        captured=time.perf_counter()
        entered,release,reset_started,reset_done=(threading.Event() for _ in range(4))
        actual_clock=time.perf_counter
        def clock():
            if threading.current_thread().name == 'test-audio-producer':
                entered.set()
                release.wait(2)
            return actual_clock()
        def reset():
            reset_started.set()
            worker.reset()
            reset_done.set()
        with patch('speech.time.perf_counter',side_effect=clock):
            producer=threading.Thread(name='test-audio-producer',target=lambda:worker.accept(b'\0'*1600,captured))
            producer.start()
            self.assertTrue(entered.wait(1))
            resetting=threading.Thread(target=reset)
            resetting.start()
            self.assertTrue(reset_started.wait(1))
            reset_done.wait(.2)
            release.set()
            producer.join(2)
            resetting.join(2)
        self.assertFalse(producer.is_alive() or resetting.is_alive())
        self.assertTrue(worker.audio.empty(),'An old packet survived the reset and could be assigned the new generation')

    def test_backlog_is_bounded_and_newest_audio_is_retained(self):
        worker = SpeechWorker(Path('unused'))
        worker.set_enabled(True)
        generation = worker.generation
        for value in range(20):
            worker.accept(bytes([value]) * 3200)
        self.assertLessEqual(worker.audio.qsize(), 8)
        self.assertGreater(worker.generation, generation)
        packets = []
        while not worker.audio.empty():
            packets.append(worker.audio.get_nowait())
        self.assertEqual(packets[-1][-1], bytes([19]) * 3200)

    def test_delayed_input_is_not_replayed_as_current_speech(self):
        worker = SpeechWorker(Path('unused'))
        worker.set_enabled(True)
        worker.accept(b'\x00' * 3200, time.perf_counter() - 3)
        self.assertTrue(worker.audio.empty())

    def test_pause_prevents_audio_accumulation(self):
        worker = SpeechWorker(Path('unused'))
        worker.set_enabled(True)
        worker.accept(b'\x00' * 3200)
        worker.set_enabled(False)
        worker.accept(b'\x00' * 3200)
        self.assertTrue(worker.audio.empty())

    def test_packet_captured_before_seek_is_not_new_speech(self):
        worker = SpeechWorker(Path('unused'))
        worker.set_enabled(True)
        before_seek = time.perf_counter() - 0.05
        worker.reset()
        worker.accept(b'\x00' * 3200, before_seek)
        self.assertTrue(worker.audio.empty())

    def test_reset_while_waiting_keeps_first_and_second_packets_together(self):
        class NotifyingQueue(queue.Queue):
            def __init__(self):
                super().__init__(maxsize=8)
                self.waiting = threading.Event()
            def get(self, *args, **kwargs):
                if self.empty():
                    self.waiting.set()
                return super().get(*args, **kwargs)

        class FakeStream:
            def __init__(self, owner, index):
                self.owner, self.index = owner, index
            def accept_waveform(self, rate, samples):
                self.owner.accepts.append((self.index, round(float(samples[0]) * 32768)))
                self.owner.packet_seen.set()

        class FakeRecognizer:
            def __init__(self):
                self.streams, self.accepts = [], []
                self.packet_seen = threading.Event()
            def create_stream(self):
                stream = FakeStream(self, len(self.streams))
                self.streams.append(stream)
                return stream
            def is_ready(self, stream): return False
            def is_endpoint(self, stream): return False
            def get_result(self, stream): return ''

        recognizer = FakeRecognizer()
        worker = SpeechWorker(Path('unused'))
        worker.audio = NotifyingQueue()
        worker.set_enabled(True)
        with patch('speech.create_recognizer', return_value=recognizer):
            worker.start()
            try:
                self.assertTrue(worker.audio.waiting.wait(2))
                worker.audio.waiting.clear()
                worker.reset()
                worker.accept(np.full(1600, 111, dtype=np.int16).tobytes())
                self.assertTrue(recognizer.packet_seen.wait(2))
                self.assertTrue(worker.audio.waiting.wait(2))
                recognizer.packet_seen.clear()
                worker.accept(np.full(1600, 222, dtype=np.int16).tobytes())
                self.assertTrue(recognizer.packet_seen.wait(2))
            finally:
                worker.stop()
                worker.thread.join(2)
        self.assertEqual(len(recognizer.accepts), 2)
        self.assertEqual(recognizer.accepts[0][0], recognizer.accepts[1][0])
        self.assertEqual([v for _, v in recognizer.accepts], [111, 222])


if __name__ == '__main__':
    unittest.main()
