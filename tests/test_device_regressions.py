# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: 069bc2ae2a144474b5df77fd9bc03016
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | 069bc2ae2a144474b5df77fd9bc03016"
import unittest
from media import parse_devices, format_matches, CaptureOptions, Device, require_recording_format


class DeviceRegressionTests(unittest.TestCase):
    def test_unavailable_filter_does_not_steal_wireless_microphone_address(self):
        log = '''[dshow @ 1] "麦克风 (Wireless microphone)" (audio)
[dshow @ 1]   Alternative name "@device_cm_sample_wireless"
[dshow @ 1] "不可用的音频筛选器" (none)
[dshow @ 1]   Alternative name "@device_sw_unavailable_filter"'''
        devices = parse_devices(log)
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].identifier, '@device_cm_sample_wireless')

    def test_unknown_or_orphan_alternative_names_are_ignored(self):
        log = '''[dshow @ 1] Alternative name "orphan"
[dshow @ 1] "Demo USB Camera" (video)
[dshow @ 1] Alternative name "sample_camera"
[dshow @ 1] "Unusable" (unknown)
[dshow @ 1] Alternative name "wrong"
[dshow @ 1] Alternative name "wrong_again"'''
        self.assertEqual(parse_devices(log)[0].identifier, 'sample_camera')

    def test_device_with_video_and_audio_gets_its_own_identifier(self):
        devices = parse_devices('[dshow @ 1] "Combined device" (video, audio)\n[dshow @ 1] Alternative name "combined_id"')
        self.assertEqual({d.kind for d in devices}, {'video','audio'})
        self.assertTrue(all(d.identifier == 'combined_id' for d in devices))

    def test_1080p60_includes_portrait_without_rotating_or_changing_fps(self):
        self.assertTrue(format_matches((1920,1080,60), (1080,1920,60)))
        self.assertTrue(format_matches((3840,2160,30), (2160,3840,29.97)))
        self.assertFalse(format_matches((1920,1080,60), (1080,1920,30)))
        self.assertFalse(format_matches((1920,1080,60), (720,1280,60)))
        options = CaptureOptions(Device('video','camera','camera'),Device('audio','mic','mic'),recording=True)
        require_recording_format(options, (1080,1920,60))


if __name__ == '__main__':
    unittest.main()
