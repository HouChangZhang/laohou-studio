# SPDX-License-Identifier: GPL-3.0-only
# HFET | WarmU.World | source-fingerprint: ab25add28b73437ea59458fcc284f67c
HFET_WarmU_World_FINGERPRINT = "HFET | WarmU.World | ab25add28b73437ea59458fcc284f67c"
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime
from media import parse_devices, safe_title, reserve_paths, input_arguments, Device, CaptureOptions


class MediaTests(unittest.TestCase):
    def test_parse_duplicate_friendly_names_preserves_device_ids(self):
        text = '''[dshow @ 123] "Demo Virtual Camera" (video)
[dshow @ 123]   Alternative name "@device_sw_123"
[dshow @ 123] "麦克风 (USB Audio)" (audio)
[dshow @ 123]   Alternative name "@device_cm_234"
[dshow @ 123] "麦克风 (USB Audio)" (audio)
[dshow @ 123]   Alternative name "@device_cm_235"'''
        d = parse_devices(text)
        self.assertEqual(len(d), 3)
        self.assertEqual(d[0].identifier, '@device_sw_123')
        self.assertNotEqual(d[1].identifier, d[2].identifier)

    def test_filename_safe_and_no_overwrite(self):
        self.assertNotIn('/', safe_title('../产品:介绍*?'))
        self.assertNotIn(':', safe_title('../产品:介绍*?'))
        with TemporaryDirectory() as t:
            p = Path(t)
            (p / '2026-11-16_10-32-08_产品介绍.mp4').write_bytes(b'original')
            a, b = reserve_paths(p, '产品介绍', datetime(2026, 11, 16, 10, 32, 8))
            self.assertEqual(b.name, '2026-11-16_10-32-08_产品介绍_002.mp4')
            self.assertEqual(a.parent.name, '录制保护文件')
            self.assertEqual((p / '2026-11-16_10-32-08_产品介绍.mp4').read_bytes(), b'original')

    def test_4k30_is_requested_at_capture_input(self):
        opt = CaptureOptions(Device('video', 'Demo USB Camera', '@cam'), Device('audio', '示例无线麦克风', '@mic'), '4K · 30 帧')
        args = input_arguments(opt)
        self.assertIn('3840x2160', args)
        self.assertEqual(args[args.index('-framerate') + 1], '30')
        self.assertIn('video=@cam:audio=@mic', args)


if __name__ == '__main__':
    unittest.main()
