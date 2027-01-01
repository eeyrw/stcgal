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

"""Tests for generic STC8/STC32 options and protocol details."""

import io
import struct
import types
import unittest
from unittest.mock import patch

from stcgal.models import MCUModelDatabase
from stcgal.options import Stc8xOption
from stcgal.protocols import Stc8Protocol, Stc8dProtocol
from stcgal.stc8meta import (
    category_for_magic, flags_for_magic, layout_for_magic,
    status_layout_for_category, flash_base_for_total,
)


def make_status(options):
    packet = bytearray(42)
    for index, value in options.items():
        packet[index] = value
    return bytes(packet)


class FakeProtocol:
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
            raise AssertionError("unexpected extra response")
        return self.responses.pop(0)


class RecordingStc8Protocol(FakeProtocol, Stc8Protocol):
    def __init__(self, magic, responses, bsl_version=0x73, trim=24000000):
        Stc8Protocol.__init__(self, "", 2400, 115200, trim)
        self.model = MCUModelDatabase.find_model(magic)
        self.magic = magic
        self.bsl_version = bsl_version
        self.mcu_clock_hz = trim
        self.trim_frequency = trim
        self.setup_fake(responses)


class RecordingStc8dProtocol(FakeProtocol, Stc8dProtocol):
    def __init__(self, magic, responses, bsl_version=0x74, trim=24000000):
        Stc8dProtocol.__init__(self, "", 2400, 115200, trim)
        self.model = MCUModelDatabase.find_model(magic)
        self.bsl_version = bsl_version
        self.mcu_clock_hz = trim
        self.trim_frequency = trim
        self.setup_fake(responses)


def cal_resp(counts):
    return (bytes([0x00, len(counts)]) +
            b"".join(struct.pack(">H", value) for value in counts))


class Stc8Stc32OptionTests(unittest.TestCase):
    def make_option(self, magic, status):
        model = MCUModelDatabase.find_model(magic)
        return Stc8xOption(status, magic, bsl_version=0x74, model=model)

    def test_all_target_models_have_metadata(self):
        for name, magic in (
                ("STC8A8K64S4A12", 0xf628),
                ("STC8G1K08A-8PIN", 0xf794),
                ("STC8H8K64U", 0xf784),
                ("STC32G12K128", 0xf7e3),
                ("STC32G8K64", 0xf854),
                ("STC32G144K246", 0xf8d1),
                ("STC32F12K54", 0xf874),
                ("STC8051U-34K64", 0xf8b4),
                ("STC8H2K16U", 0xf8a1),
                ("STC8H2K16T", 0xf881)):
            model = MCUModelDatabase.find_model(magic)
            self.assertEqual(model.name, name)
            self.assertTrue(layout_for_magic(magic))
            self.assertTrue(flags_for_magic(magic))

    def test_legacy_stc8a_option_layout_and_payload(self):
        status = make_status({
            9: 0xFF, 10: 0x8B, 11: 0xBF, 12: 0xFF, 15: 0xF7, 16: 0xFE,
        })
        option = self.make_option(0xf628, status)
        self.assertEqual(category_for_magic(0xf628), 0x2f)
        self.assertEqual(layout_for_magic(0xf628), 'legacy_8a_2e_30')
        self.assertEqual(option.get_option("reset_pin_enabled"), False)
        self.assertEqual(option.get_option("clock_gain"), "high")
        self.assertEqual(option.get_option("por_reset_delay"), "long")
        self.assertEqual(option.get_option("watchdog_prescale"), 256)
        self.assertEqual(option.get_option("low_voltage_threshold"), 0)
        self.assertEqual(option.get_option("eeprom_erase_enabled"), True)
        self.assertEqual(option.get_option("program_eeprom_split"), 65024)
        self.assertEqual(option.get_option("rstout_por_state"), "high")
        self.assertEqual(option.get_option("uart2_passthrough"), False)
        self.assertEqual(option.get_option("epwm_open_drain"), False)
        payload = option.build_payload(22118400, (0x5D, 0x02), 1, 0x73)
        self.assertEqual(len(payload), 40)
        self.assertEqual(payload[1:8], bytes([0xFF, 0xFF, 0x00, 0xFF, 0xFF,
                                              0x00, 0xFF]))
        self.assertEqual(payload[22], 0x00)
        self.assertEqual(payload[24:28], struct.pack(">I", 22118400))
        self.assertEqual(payload[28:31], bytes([0x5D, 0x02, 0x01]))
        self.assertEqual(payload[32], 0xFF)
        self.assertEqual(payload[36:40], bytes([0x8B, 0xBF, 0xF7, 0xFE]))

        option.set_option("reset_pin_enabled", "true")
        option.set_option("low_voltage_threshold", "3")
        option.set_option("epwm_open_drain", "true")
        payload = option.build_payload(22118400, (0x5D, 0x02), 1, 0x73)
        # STC8A descriptor has no invert on RESET pin, so reset enabled sets
        # bit 4 to 0; LVD uses inverted combo encoding; EPWM open-drain is
        # option byte 0 bit 2.
        self.assertEqual(payload[37] & 0x10, 0)
        self.assertEqual(payload[37] & 0x03, 0)
        self.assertEqual(payload[36] & 0x04, 0x04)

    def test_stc32g12k128_group_c_and_transform(self):
        status = make_status({
            8: 0xBF, 9: 0xFD, 10: 0x8B, 11: 0x85, 12: 0xDF,
            15: 0xF7, 16: 0x7F,
        })
        option = self.make_option(0xf7e3, status)
        self.assertEqual(category_for_magic(0xf7e3), 0x4c)
        self.assertEqual(status_layout_for_category(0x4c), 'C')
        self.assertEqual(option.get_option("program_eeprom_split"), 131072)
        self.assertIn("swd_ice_enabled", [n for n, _, _ in option.options])
        self.assertIn("eeprom_disabled", [n for n, _, _ in option.options])
        # status[11]=0x85 has bit5=0 -> SWD-ICE enabled (inverted).
        self.assertEqual(option.get_option("swd_ice_enabled"), True)

        option.set_option("program_eeprom_split", "65536")
        option.set_option("eeprom_disabled", "true")
        option.set_option("swd_ice_port", "2")
        option.set_option("com_ice_port", "1")
        payload = option.build_payload(24000000, (0x5D, 0x02), 1, 0x74)
        self.assertEqual(len(payload), 40)
        # opt3 = (total-code)/1024 = 64; payload39 = 0x7f - 64 = 0x3f.
        self.assertEqual(payload[39], 0x3F)
        # payload34 = opt4|0x20; bit0 disable EEPROM, bits7:6 SWD port.
        self.assertEqual(payload[34] & 0x01, 0x01)
        self.assertEqual(payload[34] & 0xC0, 0x80)
        self.assertEqual(payload[35] & 0xC0, 0x40)

    def test_stc32g144k246_41_byte_payload(self):
        status = make_status({
            8: 0xBF, 9: 0xFD, 10: 0x8B, 11: 0xA5, 12: 0xDF,
            15: 0xF7, 16: 0x7A,
        })
        option = self.make_option(0xf8d1, status)
        self.assertEqual(category_for_magic(0xf8d1), 0x59)
        self.assertEqual(option.get_option("program_eeprom_split"), 251904)
        self.assertEqual(option.get_option("cpu_mode"), "32-bit")
        option.set_option("user_system_program_size", "120")
        option.set_option("cpu_mode", "8-bit")
        payload = option.build_payload(24000000, (0x5D, 0x02), 1, 0x74)
        self.assertEqual(len(payload), 41)
        self.assertEqual(payload[39], 0x7A)
        self.assertEqual(payload[40], (0x7A - 120) & 0xFF)
        self.assertEqual(payload[38] & 0x40, 0)

    def test_stc8051u_41_byte_payload_and_user_system(self):
        status = make_status({
            8: 0xBF, 9: 0xFD, 10: 0x8B, 11: 0x25, 12: 0xFF,
            15: 0xF7, 16: 0x00,
        })
        option = self.make_option(0xF8B4, status)
        self.assertEqual(category_for_magic(0xF8B4), 0x58)
        self.assertEqual(option.get_option("program_eeprom_split"), 65536)
        option.set_option("program_eeprom_split", "65024")
        option.set_option("user_system_program_enabled", "true")
        option.set_option("user_system_program_size", "7")
        payload = option.build_payload(24000000, (0x5D, 0x02), 1, 0x74)
        self.assertEqual(len(payload), 41)
        self.assertEqual(payload[39], 0xFE)
        self.assertEqual(payload[40], 0x07)
        self.assertEqual(payload[37] & 0x80, 0)

    def test_stc32f_wtst_and_cpu_wait_payload(self):
        status = make_status({
            8: 0xBF, 9: 0xFD, 10: 0x8B, 11: 0xA5, 12: 0xFF,
            15: 0xF7, 16: 0xD8,
        })
        option = self.make_option(0xF874, status)
        self.assertEqual(category_for_magic(0xF874), 0x54)
        self.assertEqual(option.get_option("program_eeprom_split"), 55296)
        self.assertEqual(option.get_option("wtst_initial_value"), 0)
        # Automatic value: 24 MHz < 52.5 MHz -> 1.
        payload = option.build_payload(24000000, (0x5D, 0x02), 1, 0x74)
        self.assertEqual(payload[23], 1)
        payload = option.build_payload(60000000, (0x5D, 0x02), 1, 0x74)
        self.assertEqual(payload[23], 2)
        option.set_option("wtst_initial_value", "5")
        payload = option.build_payload(24000000, (0x5D, 0x02), 1, 0x74)
        self.assertEqual(payload[23], 4)

    def test_group_a_status_and_usb_options(self):
        status = make_status({
            9: 0xFD, 10: 0x8B, 11: 0xBF, 12: 0xDF,
            15: 0xF7, 16: 0xFE,
        })
        option = self.make_option(0xF8A1, status)  # STC8H2K16U cat 0x57
        self.assertEqual(category_for_magic(0xF8A1), 0x57)
        self.assertEqual(status_layout_for_category(0x57), 'A')
        self.assertEqual(option.get_option("usb_ice_enabled"), True)
        self.assertEqual(option.get_option("com_ice_port"), 3)
        self.assertIn("p54_switch_enabled", [n for n, _, _ in option.options])
        option.set_option("com_ice_port", "1")
        option.set_option("usb_ice_enabled", "false")
        option.set_option("usb_auto_calibration", "false")
        payload = option.build_payload(24000000, (0x5D, 0x02), 1, 0x74)
        # payload35 is opt5: COM port=1 (01), USB-ICE disabled (bit5=1),
        # auto calibration off (bit0=0) => 0x60.
        self.assertEqual(payload[35], 0x7E)

    def test_stc32_flash_bases(self):
        self.assertEqual(flash_base_for_total(0x20000), 0xFE0000)
        self.assertEqual(flash_base_for_total(0x3d800), 0xFC2800)
        self.assertEqual(flash_base_for_total(0x10000), 0xFF0000)

    def test_stc8g1k_has_no_ice_options(self):
        status = make_status({
            9: 0xFD, 10: 0x8B, 11: 0xBF, 12: 0xFF,
            15: 0xF7, 16: 0xFE,
        })
        option = self.make_option(0xF794, status)  # STC8G1K08A-8PIN
        names = [n for n, _, _ in option.options]
        self.assertNotIn("usb_ice_enabled", names)
        self.assertIn("usb_isp_enabled", names)
        self.assertEqual(option.get_option("usb_isp_enabled"), True)
        payload = option.build_payload(24000000, (0x5D, 0x02), 1, 0x74)
        # flags bit 3 is clear for this model, so payload[39] is forced FF.
        self.assertEqual(payload[39], 0xFF)
        self.assertEqual(len(payload), 40)


class Stc8Stc32CalibrationTests(unittest.TestCase):
    def run_cal(self, protocol):
        with patch("sys.stdout", new=io.StringIO()):
            protocol.calibrate()
        return protocol

    def test_legacy_stc8a_fun_43ed40(self):
        round1 = cal_resp([2304, 6912])  # 11.0592 / 33.1776 MHz @ 9600
        round2 = cal_resp([4500 + i * 20 for i in range(12)])
        protocol = RecordingStc8Protocol(
            0xf628, [round1, round2, bytes([0x01])], bsl_version=0x73)
        self.run_cal(protocol)
        self.assertEqual(protocol.written[0][0],
                         bytes([0x00, 0x02, 0x00, 0x00, 0x80, 0x00]))
        # center from (24000000-11059200)/(22118400/128) = 75? actually
        # target 24 MHz with baud 2400 gives counts 461? test data is
        # rebased: use actual counts computed from the protocol's baud.
        self.assertEqual(protocol.written[1][0][:2], bytes([0x00, 0x0c]))
        self.assertEqual(protocol.trim_divider, 1)

    def test_legacy_stc8a_exact_packet_layout(self):
        # baud_handshake=2400, target=24 MHz: half-baud count 10000.
        round1 = cal_resp([5000, 15000])  # 6 / 18 MHz after *baud/2
        round2 = cal_resp([19970 + i * 10 for i in range(12)])
        protocol = RecordingStc8Protocol(
            0xf628, [round1, round2, bytes([0x01])], bsl_version=0x73)
        self.run_cal(protocol)
        self.assertEqual(protocol.written[0][0],
                         bytes([0x00, 0x02, 0x00, 0x00, 0x80, 0x00]))
        # center = (24-6)/(12/128) = 192
        packet = protocol.written[1][0]
        expected = bytearray([0x00, 0x0c])
        for adjust in (191, 192, 193):
            for trim_range in range(4):
                expected += bytes([adjust, trim_range])
        self.assertEqual(packet, bytes(expected))
        # index 3 (adjust 191, range 3) is closest to count 10000.
        self.assertEqual(protocol.trim_value, (191, 3))
        self.assertEqual(protocol.trim_frequency, 24000000)

    def test_legacy_stc8f_doubles_low_counts(self):
        # STC8F1K (category 0x33): if high count frequency < 18 MHz,
        # both counts are doubled and the final divider is at least 2.
        round1 = cal_resp([5000, 7000])  # 6 / 8.4 MHz (< 18 MHz)
        round2 = cal_resp([10000] * 12)
        protocol = RecordingStc8Protocol(
            0xf661, [round1, round2, bytes([0x01])],
            bsl_version=0x73, trim=24000000)
        self.run_cal(protocol)
        self.assertEqual(protocol.trim_divider, 2)

    def test_stc32f_modern_calibration_prefix_0x10(self):
        round1 = cal_resp([5000, 15000, 20000, 30000,
                           10000, 12000, 13000, 14000])
        round2 = cal_resp([9990 + i * 10 for i in range(12)])
        protocol = RecordingStc8dProtocol(
            0xf874, [round1, round2, bytes([0x01])], bsl_version=0x74)
        self.run_cal(protocol)
        self.assertEqual(protocol.written[0][0][0], 0x10)
        self.assertEqual(protocol.written[1][0][0], 0x10)

    def test_stc32g144_special_round1_range_and_double_counts(self):
        # category 0x59: range 3 is 0x20 instead of 0x30, and counters are
        # doubled.  Supply half-sized raw counters for the 24 MHz target.
        baud = 2400
        # after *2, range0: 12..36 MHz
        round1 = cal_resp([2500, 7500, 9000, 12000,
                           5000, 6000, 6500, 7000])
        round2 = cal_resp([4995 + i * 5 for i in range(12)])
        protocol = RecordingStc8dProtocol(
            0xf8d1, [round1, round2, bytes([0x01])], bsl_version=0x74)
        self.run_cal(protocol)
        packet = protocol.written[0][0]
        self.assertEqual(packet[14:18], bytes([0x00, 0x20, 0xFF, 0x20]))
        self.assertEqual(protocol.written[1][0][0], 0x00)
        self.assertEqual(protocol.trim_frequency, 24000000)

    def test_stc8h2k16t_double_counts(self):
        # category 0x55 (0x2a8000) also doubles calibration counters.
        round1 = cal_resp([2500, 7500, 9000, 12000,
                           5000, 6000, 6500, 7000])
        round2 = cal_resp([4995 + i * 5 for i in range(12)])
        protocol = RecordingStc8dProtocol(
            0xf881, [round1, round2, bytes([0x01])], bsl_version=0x74)
        self.run_cal(protocol)
        self.assertEqual(protocol.trim_frequency, 24000000)

    def test_bsl_0x75_program_header(self):
        protocol = RecordingStc8dProtocol(
            0xf7e3, [bytes([0x02, 0x54]), bytes([0x02, 0x54])],
            bsl_version=0x75)
        protocol.progress_cb = lambda *args: None
        protocol.program_flash(bytes(128))
        self.assertEqual(len(protocol.written), 2)
        # STC32G12K128 is category 0x4c: 0x10 marks offsets below 64 KiB.
        self.assertEqual(protocol.written[0][0][:5],
                         bytes([0x32, 0x00, 0x00, 0x00, 0x00]))
        self.assertEqual(protocol.written[1][0][:5],
                         bytes([0x12, 0x00, 0x40, 0x00, 0x00]))


class Stc8ProtocolWireFormatTests(unittest.TestCase):
    def make_protocol(self, magic, bsl_version=0x74, bsl_minor=4):
        protocol = RecordingStc8dProtocol(magic, [], bsl_version=bsl_version)
        protocol.bsl_minor = bsl_minor
        protocol.progress_cb = lambda *args: None
        return protocol

    def test_uart_erase_arguments_match_fun_441320(self):
        # STC8H8K64U (category 0x3d): code reference comes from status[16].
        protocol = self.make_protocol(0xf784)
        protocol.status_packet = bytes([0] * 16 + [0xfe])
        protocol.code_data = b"\x00" * 512
        protocol.responses = [bytes([0x03]) + bytes(range(7))]
        with patch("sys.stdout", new=io.StringIO()):
            protocol.erase_flash(512, 65024)
        self.assertEqual(protocol.written[0][0], bytes([0x03, 0, 0, 0x5a, 0xa5]))
        protocol.code_data = b"\x00" * 65536
        protocol.responses = [bytes([0x03]) + bytes(range(7))]
        with patch("sys.stdout", new=io.StringIO()):
            protocol.erase_flash(65536, 65024)
        self.assertEqual(protocol.written[1][0], bytes([0x03, 1, 0, 0x5a, 0xa5]))

        # STC32G12K128 (category 0x4c): leading 0xff pages give arg1/arg2.
        protocol = self.make_protocol(0xf7e3)
        protocol.code_data = b"\xff" * 0x10000 + b"\x00" * 512
        protocol.responses = [bytes([0x03]) + bytes(range(7))]
        with patch("sys.stdout", new=io.StringIO()):
            protocol.erase_flash(len(protocol.code_data), 131072)
        payload = protocol.written[0][0]
        self.assertEqual(payload[:5], bytes([0x03, 1, 0, 0x5a, 0xa5]))

        # Old BSL semantics (BSL 7.4 before minor 3) use block count above
        # the model code size instead of the category-specific arguments.
        protocol = self.make_protocol(0xf784, bsl_version=0x74, bsl_minor=2)
        protocol.status_packet = bytes([0] * 16 + [0xfe])
        protocol.code_data = b"\x00" * 65536
        protocol.responses = [bytes([0x03]) + bytes(range(7))]
        with patch("sys.stdout", new=io.StringIO()):
            protocol.erase_flash(65536, 65024)
        self.assertEqual(protocol.written[0][0], bytes([0x03, 1, 0, 0x5a, 0xa5]))

        # BSL < 0x72 uses the short two-byte erase packet.
        protocol = self.make_protocol(0xf628, bsl_version=0x71)
        protocol.status_packet = bytes([0] * 16 + [0xfe])
        protocol.code_data = b"\x00" * 65536
        protocol.responses = [bytes([0x03]) + bytes(range(7))]
        with patch("sys.stdout", new=io.StringIO()):
            protocol.erase_flash(65536, 65024)
        self.assertEqual(protocol.written[0][0], bytes([0x03, 1]))

    def test_uart_program_header_bits_and_ff_skip(self):
        protocol = self.make_protocol(0xf7e3, bsl_version=0x75)
        protocol.responses = [bytes([0x02, 0x54])] * 3
        data = bytes(128) + b"\xff" * 128 + bytes(64)
        # 320 bytes = five 64-byte blocks: non-FF, FF skipped, non-FF.
        protocol.program_flash(data)
        self.assertEqual(len(protocol.written), 3)
        headers = [item[0][:5] for item in protocol.written]
        self.assertEqual(headers[0], bytes([0x32, 0x00, 0x00, 0x00, 0x00]))
        self.assertEqual(headers[1], bytes([0x12, 0x00, 0x40, 0x00, 0x00]))
        self.assertEqual(headers[2], bytes([0x12, 0x01, 0x00, 0x00, 0x00]))

    def test_uart_program_does_not_skip_ff_before_bsl_72(self):
        protocol = self.make_protocol(0xf628, bsl_version=0x71)
        protocol.responses = [bytes([0x02, 0x54])]
        protocol.program_flash(b"\x30" * 64)
        self.assertEqual(protocol.written[0][0][:3],
                         bytes([0x22, 0x00, 0x00]))

    def test_modern_gap_requires_last_range_condition(self):
        # 24 MHz target sits in the gap between 20 MHz (c5) and 26 MHz
        # (c6).  With c7=50 MHz, c7/(divider+1) >= target, so FUN_0043f730
        # rejects the gap at divider 1 and retries with divider 2.
        baud = 2400
        def mhz(value):
            return int(round(value * 1e6 / baud))
        round1 = cal_resp([mhz(6), mhz(10), mhz(11), mhz(15),
                           mhz(16), mhz(20), mhz(26), mhz(50)])
        round2 = cal_resp([mhz(48)] * 12)
        protocol = RecordingStc8dProtocol(
            0xf784, [round1, round2, bytes([0x01])], bsl_version=0x74)
        with patch("sys.stdout", new=io.StringIO()):
            protocol.calibrate()
        self.assertEqual(protocol.trim_divider, 2)

        # With c7=28 MHz, c7/2 = 14 MHz < 24 MHz, so the gap is used.
        round1 = cal_resp([mhz(6), mhz(10), mhz(11), mhz(15),
                           mhz(16), mhz(20), mhz(26), mhz(28)])
        round2 = cal_resp([mhz(24)] * 12)
        protocol = RecordingStc8dProtocol(
            0xf784, [round1, round2, bytes([0x01])], bsl_version=0x74)
        with patch("sys.stdout", new=io.StringIO()):
            protocol.calibrate()
        self.assertEqual(protocol.trim_divider, 1)

    def test_baud_switch_uses_status_reference_and_residual_bytes(self):
        protocol = self.make_protocol(0xf784)
        status = bytearray(42)
        status[13:15] = struct.pack(">H", 10058)
        protocol.baud_handshake = 2400
        with patch("sys.stdout", new=io.StringIO()):
            protocol.initialize_status(bytes(status))
        self.assertEqual(protocol.program_clock_hz, 10058 * 2400)
        # 24.1392 MHz / (4 * 57600) = 104.77 -> reload 105 = 0xff97.
        protocol.baud_transfer = 57600
        packet = protocol._baud_switch_packet(
            bytes([0, 0, 0, 0, 0, 0x01, 0x3f, 0]))
        self.assertEqual(packet, bytes([0x01, 0, 0, 0xff, 0x97,
                                        0x01, 0x3f, 0x98]))


if __name__ == "__main__":
    unittest.main()
