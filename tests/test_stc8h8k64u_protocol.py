#
# Copyright (c) 2026 stcgal contributors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
# THE SOFTWARE.
#

"""Tests for the STC8H8K64U calibration protocol (STC-ISP v6.96S)."""

import io
import struct
import types
import unittest
from unittest.mock import patch

from stcgal.protocols import Stc8dProtocol, Stc8gProtocol
from stcgal.models import MCUModelDatabase


def calibration_response(counts):
    """Build a calibration response payload from raw big-endian counts."""
    return (bytes([0x00, len(counts)]) +
            b"".join(struct.pack(">H", count) for count in counts))


class FakeCalibrationProtocol:
    """Mixin that records challenge packets and returns scripted responses."""

    def setup_fake(self, responses):
        self.written = []
        self.responses = list(responses)
        self.ser = types.SimpleNamespace(baudrate=0)

    def write_packet(self, packet, epilogue_len=0):
        self.written.append((bytes(packet), epilogue_len))

    def pulse(self, character=b"\x7f", timeout=0):
        pass

    def read_packet(self):
        if not self.responses:
            raise AssertionError("unexpected extra calibration response")
        return self.responses.pop(0)


class RecordingStc8dProtocol(FakeCalibrationProtocol, Stc8dProtocol):
    def __init__(self, responses, bsl_version=0x74, trim=24000000):
        Stc8dProtocol.__init__(self, "", 2400, 115200, trim)
        self.model = MCUModelDatabase.find_model(0xf784)
        self.bsl_version = bsl_version
        self.trim_frequency = trim
        self.mcu_clock_hz = trim
        self.setup_fake(responses)


class RecordingStc8gProtocol(FakeCalibrationProtocol, Stc8gProtocol):
    def __init__(self, responses, bsl_version=0x74, trim=24000000):
        Stc8gProtocol.__init__(self, "", 2400, 115200, trim)
        self.model = MCUModelDatabase.find_model(0xf794)
        self.bsl_version = bsl_version
        self.trim_frequency = trim
        self.mcu_clock_hz = trim
        self.setup_fake(responses)


class Stc8h8k64uCalibrationTests(unittest.TestCase):
    def run_calibration(self, protocol):
        with patch("sys.stdout", new=io.StringIO()):
            protocol.calibrate()
        return protocol

    def test_modern_round1_round2_and_switch(self):
        round1 = calibration_response(
            [5000, 15000, 20000, 30000, 1000, 2000, 3000, 4000])
        round2 = calibration_response([9990 + i * 10 for i in range(12)])
        switch_ack = bytes([0x01])
        protocol = RecordingStc8dProtocol([round1, round2, switch_ack])
        self.run_calibration(protocol)

        round1_packet, epilogue = protocol.written[0]
        self.assertEqual(epilogue, 0)
        self.assertEqual(
            round1_packet,
            bytes([0x00, 0x08,
                   0x00, 0x00, 0xff, 0x00,
                   0x00, 0x10, 0xff, 0x10,
                   0x00, 0x20, 0xff, 0x20,
                   0x00, 0x30, 0xff, 0x30]))

        round2_packet, epilogue = protocol.written[1]
        self.assertEqual(epilogue, 0)
        expected_round2 = bytes([0x00, 0x0c])
        for offset in range(-7, 5):
            expected_round2 += bytes([(128 + offset) & 0xff, 0x00])
        self.assertEqual(round2_packet, expected_round2)

        # target raw count 10000 is reached by index 1 (trim 122)
        self.assertEqual(protocol.trim_value, (122, 0x00))
        self.assertEqual(protocol.trim_frequency, 24000000)
        self.assertEqual(protocol.trim_divider, 1)

        switch_packet, epilogue = protocol.written[2]
        self.assertEqual(epilogue, 0)
        # FUN_00440110 leaves bytes 5/6 from the last calibration
        # challenge (range byte for pair 1 and center-5).
        self.assertEqual(
            switch_packet,
            bytes([0x01, 0x00, 0x00, 0xff, 0xcc, 0x00, 0x7b, 0x98]))
        self.assertEqual(protocol.ser.baudrate, 115200)

    def test_modern_round2_clamps_center(self):
        # 14.4 MHz sits at the top of the 12.0..14.4 MHz range, which
        # would interpolate to 256.  STC-ISP clamps the round-2 center
        # to 0xfb and sends trims 0xf4..0xff.
        round1 = calibration_response(
            [5000, 6000, 7000, 8000, 1000, 2000, 3000, 4000])
        round2 = calibration_response([6000] * 12)
        protocol = RecordingStc8dProtocol(
            [round1, round2, bytes([0x01])], trim=14400000)
        self.run_calibration(protocol)

        round2_packet = protocol.written[1][0]
        self.assertEqual(round2_packet[:2], bytes([0x00, 0x0c]))
        trims = [round2_packet[2 + 2 * i] for i in range(12)]
        self.assertEqual(trims, list(range(0xf4, 0x100)))

    def test_modern_divider_search(self):
        # 1.2 MHz requires divider 10 to reach the 12 MHz range.
        round1 = calibration_response(
            [5000, 15000, 20000, 30000, 10000, 12000, 13000, 14000])
        round2 = calibration_response([5000] * 12)
        protocol = RecordingStc8dProtocol(
            [round1, round2, bytes([0x01])], trim=1200000)
        self.run_calibration(protocol)

        round2_packet = protocol.written[1][0]
        self.assertEqual(round2_packet[2], 0x00)  # center clamped to 7 -> 0
        self.assertEqual(protocol.trim_divider, 10)
        self.assertEqual(protocol.trim_frequency, 12000000 // 10)

    def test_modern_retry_adjusts_center(self):
        round1 = calibration_response(
            [5000, 15000, 20000, 30000, 1000, 2000, 3000, 4000])
        # First round-2 response is too slow; the host retries with
        # center + 5, then the second response reaches the target.
        round2_low = calibration_response([5000] * 12)
        round2_ok = calibration_response([9990 + i * 10 for i in range(12)])
        protocol = RecordingStc8dProtocol(
            [round1, round2_low, round2_ok, bytes([0x01])])
        self.run_calibration(protocol)

        # calibration rounds + switch packet = 4 writes
        self.assertEqual(len(protocol.written), 4)
        first_round2 = protocol.written[1][0]
        second_round2 = protocol.written[2][0]
        self.assertEqual(first_round2[2], 128 - 7)
        self.assertEqual(second_round2[2], 133 - 7)
        self.assertEqual(protocol.trim_value, (127, 0x00))

    def test_compact_round1_round2_and_switch(self):
        # BSL < 0x74 selects FUN_0043f210.
        round1 = calibration_response(
            [5000, 15000, 20000, 30000, 20000])
        round2 = calibration_response(
            [9970 + i * 10 for i in range(12)])
        protocol = RecordingStc8dProtocol(
            [round1, round2, bytes([0x01])], bsl_version=0x73)
        self.run_calibration(protocol)

        round1_packet, epilogue = protocol.written[0]
        self.assertEqual(epilogue, 12)
        self.assertEqual(
            round1_packet,
            bytes([0x00, 0x05,
                   0x00, 0x00, 0x80, 0x00,
                   0x00, 0x80, 0x80, 0x80,
                   0xff, 0x00]))

        # low/high = 12/36 MHz; compact interpolation uses factor 128,
        # giving center 64.
        round2_packet, epilogue = protocol.written[1]
        self.assertEqual(epilogue, 19)
        expected_round2 = bytes([0x00, 0x0c])
        for trim in (63, 64, 65):
            for trim_range in range(4):
                expected_round2 += bytes([trim, trim_range])
        self.assertEqual(round2_packet, expected_round2)

        # index 3 is (trim 63, range 3), at the exact target count.
        self.assertEqual(protocol.trim_value, (63, 0x03))
        self.assertEqual(protocol.trim_frequency, 24000000)
        self.assertEqual(protocol.trim_divider, 1)

        switch_packet, epilogue = protocol.written[2]
        self.assertEqual(epilogue, 0)
        self.assertEqual(
            switch_packet,
            bytes([0x01, 0x00, 0x00, 0xff, 0xcc, 0x01, 0x3f, 0x98]))

    def test_compact_divider_search(self):
        round1 = calibration_response(
            [5000, 15000, 20000, 30000, 20000])
        round2 = calibration_response([5000] * 12)
        protocol = RecordingStc8dProtocol(
            [round1, round2, bytes([0x01])],
            bsl_version=0x73, trim=1200000)
        self.run_calibration(protocol)

        # center 0 is clamped to 1, so round-2 trims are 0, 1, 2.
        round2_packet = protocol.written[1][0]
        trims = [round2_packet[2 + 8 * n] for n in range(3)]
        self.assertEqual(trims, [0, 1, 2])
        self.assertEqual(protocol.trim_divider, 10)

    def test_compact_retry_adjusts_center(self):
        round1 = calibration_response(
            [5000, 15000, 20000, 30000, 20000])
        round2_low = calibration_response([5000] * 12)
        round2_ok = calibration_response(
            [9970 + i * 10 for i in range(12)])
        protocol = RecordingStc8dProtocol(
            [round1, round2_low, round2_ok, bytes([0x01])],
            bsl_version=0x73)
        self.run_calibration(protocol)

        self.assertEqual(len(protocol.written), 4)
        self.assertEqual(protocol.written[1][0][2], 63)
        self.assertEqual(protocol.written[2][0][2], 65)
        self.assertEqual(protocol.trim_value, (65, 0x03))

    def test_stc8g_uses_bsl_dependent_calibration(self):
        round1_modern = calibration_response(
            [5000, 15000, 20000, 30000, 1000, 2000, 3000, 4000])
        round2 = calibration_response([9990 + i * 10 for i in range(12)])
        modern = RecordingStc8gProtocol(
            [round1_modern, round2, bytes([0x01])], bsl_version=0x74)
        self.run_calibration(modern)
        self.assertEqual(modern.written[0][0][:2], bytes([0x00, 0x08]))

        round1_compact = calibration_response(
            [5000, 15000, 20000, 30000, 20000])
        compact = RecordingStc8gProtocol(
            [round1_compact, round2, bytes([0x01])], bsl_version=0x73)
        self.run_calibration(compact)
        self.assertEqual(compact.written[0][0][:2], bytes([0x00, 0x05]))

    def test_program_flash_omits_legacy_finish_packet(self):
        # STC-ISP v6.96S FUN_00441c90 sends only the 0x02 data blocks.
        protocol = RecordingStc8dProtocol([bytes([0x02, 0x54])])
        protocol.progress_cb = lambda *args: None
        protocol.program_flash(bytes(range(64)))
        self.assertEqual(len(protocol.written), 1)
        packet, epilogue = protocol.written[0]
        self.assertEqual(epilogue, 0)
        self.assertEqual(packet[:5], bytes([0x22, 0x00, 0x00, 0x5a, 0xa5]))
        self.assertEqual(len(packet), 5 + 64)


if __name__ == "__main__":
    unittest.main()
