"""针对合成数据的解码器回归测试，不含任何真实课堂画面或网络数据。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import receiver  # noqa: E402
from tools import make_demo as demo  # noqa: E402


class ReceiverDecoderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        demo.render(0)  # fail early if the demo font setup is unavailable

    def test_synthetic_demo_replays_to_complete_frame(self):
        dec = receiver.Decoder(preview=False)
        for t, d in receiver.sample():
            dec.feed(d, t)
        dec.flush(float("inf"))
        self.assertEqual((dec.ok, dec.partial, dec.lost), (14, 0, 0))
        self.assertTrue(dec.full)
        self.assertEqual(dec.image.size, (1920, 1080))
        self.assertEqual(dec.image.getbbox(), (0, 0, 1920, 1080))

    def test_truncated_full_screen_is_kept_only_in_preview(self):
        frame = demo.render(0)
        packets = demo.make_patch((0, 0, 1920, 1080), frame, 4242, chunk_size=1200)
        self.assertGreater(len(packets), 10)
        partial_packets = packets[:-5]  # 丢掉末尾若干片，保留一个合法但未完整的 zlib 流

        live = receiver.Decoder(preview=False)
        for p in partial_packets:
            live.feed(p, 0.0)
        live.flush(2.0)
        # 实时模式在超时后放弃这个不完整的全屏补丁，清掉旧底图。
        self.assertEqual((live.ok, live.partial, live.lost), (0, 0, 1))
        self.assertIsNone(live.image)

        preview = receiver.Decoder(preview=True)
        for p in partial_packets:
            preview.feed(p, 0.0)
        preview.flush(2.0)
        self.assertEqual((preview.ok, preview.partial, preview.lost), (0, 1, 0))
        self.assertFalse(preview.full)
        self.assertIsNotNone(preview.image)
        top = preview.image.getbbox()[1]
        self.assertGreater(top, 0)
        self.assertLess(top, 1080)

    def test_orphan_continuation_is_dropped(self):
        frame = demo.render(0)
        packets = demo.make_patch((0, 0, 1920, 1080), frame, 4343, chunk_size=1200)
        dec = receiver.Decoder(preview=True)
        dec.feed(packets[1], 0.0)  # 一个没有 FIRST 的中间分片
        self.assertEqual(dec.lost, 1)
        self.assertIsNone(dec.image)

    def test_invalid_header_is_ignored(self):
        self.assertIsNone(receiver.header(b"\x01\x02" + b"\x00" * 20))
        bad = bytearray(demo.make_patch((0, 0, 64, 32), demo.render(0), 4444)[0])
        bad[72:76] = b"nope"
        self.assertIsNone(receiver.header(bytes(bad)))


if __name__ == "__main__":
    unittest.main()
