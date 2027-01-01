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

"""Tests for the STC8/STC32 USB HID ISP protocol (STC USB Writer)."""

import io
import struct
import unittest
from unittest.mock import MagicMock, patch

import stcgal.frontend
import stcgal.protocols
from stcgal.models import MCUModelDatabase
from stcgal.options import Stc8xOption
from stcgal.protocols import StcProtocolException, StcUsb8Protocol
from stcgal.stc8meta import (
    PRESET_TRIM_TABLES, preset_trim_table_key, select_preset_trim,
)


def make_hid_frame(payload, direction=0x68):
    """Build a padded 64-byte HID report carrying an STC frame."""
    frame = bytearray(b"\x46\xb9" + bytes([direction]))
    frame += struct.pack(">H", len(payload) + 6)
    frame += payload
    frame += struct.pack(">H", sum(frame[2:]) & 0xffff)
    frame += b"\x16"
    return bytes(frame).ljust(64, b"\x00")


class FakeHidDevice:
    def __init__(self, responses=()):
        self.writes = []
        self.responses = list(responses)
        self.closed = False

    def write_report(self, report):
        assert len(report) == 64
        self.writes.append(bytes(report))

    def read_report(self, timeout_ms):
        if not self.responses:
            return b""
        response = self.responses.pop(0)
        if callable(response):
            return response()
        return response

    def close(self):
        self.closed = True


def decode_frames(writes):
    """Decode logical STC frames from consecutive 64-byte HID writes."""
    frames = []
    index = 0
    while index < len(writes):
        chunk = writes[index]
        assert chunk[0:3] == b"\x46\xb9\x6a", chunk[:8]
        size, = struct.unpack(">H", chunk[3:5])
        total = size + 2
        chunks = (total + 63) // 64
        frame = b"".join(writes[index:index + chunks])
        frames.append(frame[5:size - 1])
        index += chunks
    return frames


def make_hid_status(magic=0xf784, frequency=24000000, bsl=0x74,
                    minor=0x04, trim_map=None, extra_byte50=0):
    """Create a raw USB HID status payload.

    The HID bootloader reports option bytes 0/1 at offsets 13/14; the
    protocol copies them to the standard UART status positions.
    """
    raw = bytearray(56)
    raw[0] = 0x00
    raw[1:5] = struct.pack(">I", frequency)
    raw[5:8] = bytes([0x48, 0x20, 0x01])
    raw[9] = 0xfd
    raw[12] = 0xdf
    raw[13] = 0x8b
    raw[14] = 0xbf
    raw[15] = 0xf7
    raw[16] = 0xfe
    raw[17] = bsl
    raw[18] = ord("U")
    raw[20:22] = struct.pack(">H", magic)
    raw[22] = minor
    raw[23:25] = struct.pack(">H", 0x1234)
    raw[35:37] = struct.pack(">H", 1200)
    raw[37:40] = bytes([0x25, 0x01, 0x01])
    # Factory trim bytes for the preset tables.
    default_trims = {
        25: 0x28, 26: 0x48,
        42: 0x7a, 43: 0xb1, 44: 0xe9, 45: 0x44,
        46: 0x56, 47: 0x73, 48: 0x9f, 49: 0xc6,
    }
    if trim_map:
        default_trims.update(trim_map)
    for index, value in default_trims.items():
        if index < len(raw):
            raw[index] = value
    if len(raw) > 50:
        raw[50] = extra_byte50
    return bytes(raw)


class FakeHidContext:
    def __init__(self, fake):
        self.fake = fake

    def __enter__(self):
        self.patch = patch("stcgal.protocols._open_hid_device",
                           return_value=self.fake)
        self.patch.start()
        return self.fake

    def __exit__(self, *exc):
        self.patch.stop()


class UsbHidTransportTests(unittest.TestCase):
    def make_protocol(self, trim=0, responses=()):
        fake = FakeHidDevice(responses)
        protocol = StcUsb8Protocol("", 2400, 115200, trim)
        return protocol, fake

    def test_connect_status_transform_and_options(self):
        raw_status = make_hid_status()
        fake = FakeHidDevice([make_hid_frame(raw_status)])
        protocol = StcUsb8Protocol("", 2400, 115200, 0)
        with FakeHidContext(fake), patch("sys.stdout", new=io.StringIO()):
            protocol.connect()
            protocol.initialize(None)

        # Init command was sent as a single HID report.
        frames = decode_frames(fake.writes)
        self.assertEqual(frames, [bytes([0x00])])

        # HID option bytes 13/14 moved to the standard positions and the
        # 24 MHz / 2400 baud calibration count placed at 13/14.
        self.assertEqual(protocol.status_packet[10], 0x8b)
        self.assertEqual(protocol.status_packet[11], 0xbf)
        self.assertEqual(protocol.status_packet[9], 0xfd)
        self.assertEqual(protocol.status_packet[12], 0xdf)
        self.assertEqual(protocol.status_packet[13:15], bytes([0x27, 0x10]))

        self.assertEqual(protocol.bsl_version, 0x74)
        self.assertEqual(protocol.bsl_minor, 4)
        self.assertEqual(protocol.trim_frequency, 24000000)
        self.assertEqual(protocol.trim_value, (0x48, 0x20))
        self.assertEqual(protocol.trim_divider, 1)
        self.assertIsInstance(protocol.options, Stc8xOption)
        self.assertEqual(protocol.options.get_option("program_eeprom_split"),
                         65024)

    def test_read_packet_rejects_bad_checksum(self):
        bad = bytearray(make_hid_frame(bytes([0x01])))
        bad[7] ^= 0xff
        protocol, _ = self.make_protocol()
        protocol.dev = FakeHidDevice([bytes(bad)])
        with patch("sys.stdout", new=io.StringIO()):
            with self.assertRaises(stcgal.protocols.StcFramingException):
                protocol.read_packet()

    def test_full_hid_programming_flow(self):
        code = bytes(range(1, 10))
        status = make_hid_status()
        responses = [
            make_hid_frame(status),                 # connect init
            make_hid_frame(bytes([0x01])),          # handshake cmd 1
            make_hid_frame(bytes([0x05])),          # handshake cmd 5
            make_hid_frame(bytes([0x03]) + bytes(range(7))),  # erase + UID
            make_hid_frame(bytes([0x02, 0x54])),    # first block write
            make_hid_frame(bytes([0x04, 0x54])),    # options
        ]
        fake = FakeHidDevice(responses)
        opts = MagicMock()
        opts.protocol = "usb8"
        opts.autoreset = False
        opts.resetcmd = None
        opts.resetpin = "dtr"
        opts.port = ""
        opts.baud = 115200
        opts.handshake = 2400
        opts.trim = 24000.0
        opts.option = []
        opts.eeprom_image = None
        opts.debug = False
        opts.version = False
        opts.code_image.name = "test.bin"
        opts.code_image.read.return_value = code

        with FakeHidContext(fake), patch("sys.stdout", new=io.StringIO()):
            gal = stcgal.frontend.StcGal(opts)
            self.assertEqual(gal.run(), 0)

        frames = decode_frames(fake.writes)
        # init, cmd1, cmd5, erase, one non-FF program block, options, exit
        self.assertEqual(len(frames), 7)
        self.assertEqual(frames[0], bytes([0x00]))
        self.assertEqual(frames[1], bytes([0x01, 0, 0, 0, 0, 0, 0, 0x80]))
        self.assertEqual(frames[2], bytes([0x05, 0, 0, 0x5a, 0xa5]))
        self.assertEqual(frames[3], bytes([0x03, 0, 0, 0x5a, 0xa5]))

        write = frames[4]
        self.assertEqual(write[0:5], bytes([0x32, 0, 0, 0x5a, 0xa5]))
        self.assertEqual(write[5:5 + len(code)], code)
        self.assertEqual(write[5 + len(code):], b"\xff" * (128 - len(code)))

        options = frames[5]
        self.assertEqual(options[0:5], bytes([0x04, 0, 0, 0x5a, 0xa5]))
        expected_options = gal.protocol.build_options()
        self.assertEqual(options[5:], expected_options)
        self.assertEqual(len(options[5:]), 40)
        self.assertEqual(options[5 + 24:5 + 28], struct.pack(">I", 24000000))
        self.assertEqual(options[5 + 28:5 + 31], bytes([0x48, 0x20, 0x01]))
        self.assertEqual(frames[6], bytes([0xff]))
        self.assertTrue(fake.closed)

    def test_program_block_commands_and_all_ff_skip(self):
        protocol, _ = self.make_protocol()
        protocol.bsl_version = 0x74
        protocol.bsl_minor = 4
        protocol.dev = None
        written = []

        def fake_write(packet, epilogue_len=0):
            written.append(bytes(packet))

        responses = [
            bytes([0x02, 0x54]),
            bytes([0x02, 0x54]),
            bytes([0x02, 0x54]),
        ]
        protocol.write_packet = fake_write
        protocol.read_packet = lambda timeout_ms=None: responses.pop(0)
        protocol.progress_cb = lambda current, written_bytes, maximum: None

        block0 = b"\x00" * 0x80
        block1 = b"\xff" * 0x80
        block2 = b"\x11" * 0x80
        protocol.program_flash(block0 + block1 + block2)

        # Second all-FF block is skipped.
        self.assertEqual(len(written), 2)
        self.assertEqual(written[0][:5],
                         bytes([0x32, 0x00, 0x00, 0x5a, 0xa5]))
        self.assertEqual(written[1][:5],
                         bytes([0x12, 0x01, 0x00, 0x5a, 0xa5]))

    def test_program_bsl75_and_high_address_headers(self):
        protocol, _ = self.make_protocol()
        protocol.bsl_version = 0x75
        protocol.bsl_minor = 0
        written = []
        protocol.write_packet = lambda packet, epilogue_len=0: written.append(bytes(packet))
        protocol.read_packet = lambda timeout_ms=None: bytes([0x02, 0x54])
        protocol.progress_cb = lambda current, written_bytes, maximum: None

        data = b"\x00" * 0x10000 + b"\x01" * 0x80
        protocol.program_flash(data)
        self.assertEqual(len(written), 0x10000 // 0x80 + 1)
        self.assertEqual(written[0][:5],
                         bytes([0x32, 0x00, 0x00, 0x00, 0x00]))
        self.assertEqual(written[1][:5],
                         bytes([0x12, 0x00, 0x80, 0x00, 0x00]))
        self.assertEqual(written[-1][:5],
                         bytes([0x02, 0x00, 0x00, 0x00, 0x01]))

    def test_handshake_locked_and_short_responses(self):
        protocol, _ = self.make_protocol()
        protocol.dev = FakeHidDevice([
            make_hid_frame(bytes([0x0e, 0x00])),
        ])
        protocol.write_packet = lambda packet, epilogue_len=0: None
        with patch("sys.stdout", new=io.StringIO()), patch("time.sleep"):
            with self.assertRaises(StcProtocolException):
                protocol.handshake()


class UsbHidPresetTrimTests(unittest.TestCase):
    def test_preset_table_selection(self):
        self.assertEqual(preset_trim_table_key(0xf784), "T3")
        self.assertEqual(preset_trim_table_key(0xf874), "T4")
        self.assertEqual(preset_trim_table_key(0xf8b4), "T3")
        self.assertEqual(preset_trim_table_key(0xf8d1), "T5")
        self.assertEqual(preset_trim_table_key(0xf7e3), "T3")

    def test_t3_24mhz_and_divisor(self):
        status = make_hid_status()
        mode, value = select_preset_trim(0xf784, 24000000, 0x74, 4, status)
        self.assertEqual(mode, "preset")
        self.assertEqual(value, (24000000, (0x48, 0x20), 1))

        # 12 MHz is generated as the 24 MHz entry divided by 2.
        mode, value = select_preset_trim(0xf784, 12000000, 0x74, 4, status)
        self.assertEqual(mode, "preset")
        self.assertEqual(value, (12000000, (0x48, 0x20), 2))

    def test_t3_high_frequency_range_override(self):
        # 40 MHz uses status[47] and the range bit in status[50] for BSL 7.4.8+.
        status = make_hid_status(minor=8, extra_byte50=0x00)
        mode, value = select_preset_trim(0xf784, 40000000, 0x74, 8, status)
        self.assertEqual(mode, "preset")
        self.assertEqual(value, (40000000, (0x73, 0x20), 1))

        status = make_hid_status(minor=8, extra_byte50=0x20)
        mode, value = select_preset_trim(0xf784, 40000000, 0x74, 8, status)
        self.assertEqual(value, (40000000, (0x73, 0x30), 1))

    def test_t4_t5_tables(self):
        status = make_hid_status()
        # STC32F (T4): 20 MHz comes from 40 MHz / 2.
        mode, value = select_preset_trim(0xf874, 20000000, 0x74, 4, status)
        self.assertEqual(mode, "preset")
        self.assertEqual(value, (20000000, (0x7a, 0x20), 2))
        # STC32G144K246 (T5): 48 MHz entry index 4, range 0x20.
        mode, value = select_preset_trim(0xf8d1, 48000000, 0x74, 4, status)
        self.assertEqual(mode, "preset")
        self.assertEqual(value, (48000000, (0xe9, 0x20), 1))

    def test_legacy_and_error_paths(self):
        status = make_hid_status()
        # 16 MHz is not a divisor of any T3 table entry.
        self.assertEqual(select_preset_trim(
            0xf784, 16000000, 0x74, 4, status), ("error", None))
        # Old BSL falls back to the current status frequency/trim.
        self.assertEqual(select_preset_trim(
            0xf784, 16000000, 0x73, 4, status), ("fallback", None))
        # BSL 7.3.12+ uses the legacy range byte encoding.
        mode, value = select_preset_trim(0xf784, 24000000, 0x73, 12, status)
        self.assertEqual(mode, "preset")
        self.assertEqual(value, (24000000, (0x48, 0x80), 1))
        mode, value = select_preset_trim(0xf784, 30000000, 0x73, 12, status)
        self.assertEqual(value, (30000000, (0xb1, 0x00), 1))


class UsbHidEraseTests(unittest.TestCase):
    def make_protocol(self, magic, bsl, minor, extra_status=None):
        raw = make_hid_status(magic=magic, bsl=bsl, minor=minor)
        if extra_status:
            raw = bytearray(raw)
            for index, value in extra_status.items():
                raw[index] = value
            raw = bytes(raw)
        fake = FakeHidDevice([make_hid_frame(bytes([0x03]) + bytes(range(7)))])
        protocol = StcUsb8Protocol("", 2400, 115200, 0)
        protocol.dev = fake
        protocol.model = MCUModelDatabase.find_model(magic)
        protocol.raw_status = raw.ljust(64, b"\x00")
        protocol.status_packet = protocol._transform_status(raw)
        protocol.bsl_version = bsl
        protocol.bsl_minor = minor
        self.fake = fake
        return protocol

    def test_stc8h_erase_payloads(self):
        protocol = self.make_protocol(0xf784, 0x74, 4)
        with patch("sys.stdout", new=io.StringIO()):
            protocol.code_data = b"\x00" * 512
            protocol.erase_flash(512, 65024)
            frames = decode_frames(self.fake.writes)
            self.assertEqual(frames[-1], bytes([0x03, 0, 0, 0x5a, 0xa5]))
            self.assertEqual(protocol.uid, bytes(range(7)))

        protocol = self.make_protocol(0xf784, 0x74, 4)
        with patch("sys.stdout", new=io.StringIO()):
            # 512 bytes beyond the 65024-byte code area -> one extra block.
            protocol.code_data = b"\x00" * 65536
            protocol.erase_flash(65536, 65024)
            frames = decode_frames(self.fake.writes)
            self.assertEqual(frames[-1], bytes([0x03, 1, 0, 0x5a, 0xa5]))

    def test_stc32g_erase_uses_leading_ff(self):
        protocol = self.make_protocol(0xf7e3, 0x74, 4)
        with patch("sys.stdout", new=io.StringIO()):
            protocol.code_data = b"\xff" * 0x10000 + b"\x00" * 512
            protocol.erase_flash(len(protocol.code_data), 131072)
            frames = decode_frames(self.fake.writes)
            self.assertEqual(frames[-1], bytes([0x03, 1, 0, 0x5a, 0xa5]))

        protocol = self.make_protocol(0xf7e3, 0x74, 4)
        with patch("sys.stdout", new=io.StringIO()):
            protocol.code_data = b"\x00" * 1024
            protocol.erase_flash(1024, 131072)
            frames = decode_frames(self.fake.writes)
            self.assertEqual(frames[-1], bytes([0x03, 0, 0, 0x5a, 0xa5]))

    def test_long_frame_is_split_across_hid_reports(self):
        protocol = self.make_protocol(0xf784, 0x74, 4)
        protocol.dev = FakeHidDevice()
        payload = bytes([0x32]) + b"\x00" * 132
        protocol.write_packet(payload)
        self.assertEqual(len(protocol.dev.writes), 3)
        frame = b"".join(protocol.dev.writes)
        size, = struct.unpack(">H", frame[3:5])
        self.assertEqual(size, len(payload) + 6)
        self.assertEqual(frame[2], 0x6a)
        self.assertEqual(frame[size + 1], 0x16)


if __name__ == "__main__":
    unittest.main()
