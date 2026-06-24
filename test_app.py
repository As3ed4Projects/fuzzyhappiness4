#!/usr/bin/env python3
import struct
import tempfile
import unittest
from pathlib import Path

from app import PMSFrameParser, SensorState


def sample_frame():
    values = (1, 2, 3, 4, 5, 6, 280, 200, 100, 30, 4, 1)
    frame = b"\x42\x4d" + struct.pack(">H", 28) + struct.pack(">12H", *values) + b"\x01\x00"
    return frame + struct.pack(">H", sum(frame) & 0xFFFF)


class ParserTests(unittest.TestCase):
    def test_split_valid_frame(self):
        parser = PMSFrameParser()
        frame = sample_frame()
        self.assertEqual(parser.feed(frame[:7]), [])
        parsed = parser.feed(frame[7:])
        self.assertEqual(parsed[0]["pm1_0_cf1"], 1)
        self.assertEqual(parsed[0]["pm2_5"], 5)
        self.assertEqual(parsed[0]["particles_0_3"], 280)
        self.assertEqual(parsed[0]["sensor_firmware"], 1)
        self.assertEqual(parsed[0]["sensor_error"], 0)

    def test_noise_and_bad_checksum(self):
        parser = PMSFrameParser()
        broken = bytearray(sample_frame())
        broken[-1] ^= 1
        self.assertEqual(parser.feed(b"noise" + broken), [])
        self.assertEqual(parser.bad_checksums, 1)

    def test_state_writes_csv_and_room(self):
        with tempfile.TemporaryDirectory() as directory:
            state = SensorState(directory)
            state.set_room("Library")
            state.record(PMSFrameParser.decode(sample_frame()))
            snapshot = state.snapshot(300, 300)
            self.assertEqual(snapshot["latest"]["room"], "Library")
            self.assertEqual(snapshot["averages"]["pm10"], 6.0)
            self.assertEqual(snapshot["averages"]["particles_0_3"], 280.0)
            self.assertEqual(snapshot["average_window_seconds"], 300)
            self.assertEqual(snapshot["average_sample_count"], 1)
            self.assertEqual(snapshot["latest"]["pm10_cf1"], 3)
            state.close()
            csv_files = list(Path(directory).glob("*.csv"))
            self.assertEqual(len(csv_files), 1)
            self.assertIn("Library", csv_files[0].read_text(encoding="utf-8"))
            self.assertIn("sensor_firmware", csv_files[0].read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
