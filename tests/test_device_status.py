# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 29f48c1deafc43e196ebd5b037ea81cc
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 29f48c1deafc43e196ebd5b037ea81cc"
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import unittest
from PySide6.QtWidgets import QApplication
from device_status import DeviceStatus, activity_state, preview_content_rect


class DeviceStatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qt = QApplication.instance() or QApplication([])

    def test_discovery_is_not_a_live_connection(self):
        status = DeviceStatus(audio=True)
        status.set_state('found', '未打开')
        self.assertNotIn('已连接', status.title.text())
        self.assertEqual(status.state, 'found')
        self.assertFalse(status.meter.isVisible())

    def test_silent_packets_are_a_connected_microphone(self):
        state, detail = activity_state('audio', 10., 10.2, 0)
        self.assertEqual(state, 'live')
        self.assertIn('暂无声音', detail)

    def test_no_packets_and_stalled_packets_are_not_green(self):
        self.assertEqual(activity_state('audio', 0, 10., 0)[0], 'checking')
        self.assertEqual(activity_state('audio', 4., 10., 0)[0], 'stalled')
        self.assertEqual(activity_state('video', 4., 10., 0)[0], 'stalled')

    def test_stopping_clears_meter(self):
        status = DeviceStatus(audio=True)
        status.set_state('live', '有声音')
        status.set_level(70)
        status.set_state('stopped', '预览已关闭')
        self.assertEqual(status.meter.value(), 0)

    def test_portrait_preview_removes_generated_side_padding_only(self):
        x,y,w,h = preview_content_rect((1080,1920,60),640,360)
        self.assertEqual((x,y,w,h),(218,0,203,360))
        self.assertAlmostEqual(w/h, 1080/1920, places=2)
        self.assertEqual(h,360)
        self.assertGreater(x,200)
        self.assertEqual(preview_content_rect((1920,1080,60),640,360),(0,0,640,360))


if __name__ == '__main__':
    unittest.main()
