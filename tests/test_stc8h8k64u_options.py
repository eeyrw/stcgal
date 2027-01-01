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

"""Tests for STC8H8K64U option decoding/encoding (STC-ISP v6.96S layout)"""

import unittest
from unittest.mock import patch
import stcgal.protocols
from stcgal.models import MCUModelDatabase
from stcgal.options import Stc8h8k64uOption


def make_status(option_bytes):
    """Build a minimal STC8 status packet with option bytes at the official positions."""
    raw9, raw10, raw11, raw12, raw15, raw16 = option_bytes
    packet = bytearray(42)
    packet[9] = raw9
    packet[10] = raw10
    packet[11] = raw11
    packet[12] = raw12
    packet[15] = raw15
    packet[16] = raw16
    return bytes(packet)


class Stc8h8k64uOptionTests(unittest.TestCase):
    def setUp(self):
        # Option bytes from the STC8 protocol trace (default-ish settings)
        self.status = make_status((0xFD, 0x8B, 0xBF, 0xFF, 0xF7, 0xFE))
        self.option = Stc8h8k64uOption(self.status)
        self.protocol = stcgal.protocols.Stc8dProtocol("", 2400, 115200, 0)
        self.protocol.model = MCUModelDatabase.find_model(0xf784)
        self.protocol.options = self.option
        self.protocol.trim_frequency = 22118400
        self.protocol.trim_value = (0x5D, 0x02)
        self.protocol.trim_divider = 1
        self.protocol.bsl_version = 0x74

    def test_decode_defaults(self):
        self.assertEqual(self.option.get_option("reset_pin_enabled"), True)
        self.assertEqual(self.option.get_option("clock_gain"), "high")
        self.assertEqual(self.option.get_option("watchdog_por_enabled"), False)
        self.assertEqual(self.option.get_option("watchdog_stop_idle"), True)
        self.assertEqual(self.option.get_option("watchdog_prescale"), 256)
        self.assertEqual(self.option.get_option("low_voltage_reset"), True)
        self.assertEqual(self.option.get_option("low_voltage_threshold"), 0)
        self.assertEqual(self.option.get_option("eeprom_erase_enabled"), False)
        self.assertEqual(self.option.get_option("bsl_pindetect_enabled"), False)
        self.assertEqual(self.option.get_option("por_reset_delay"), "long")
        self.assertEqual(self.option.get_option("uart1_remap"), False)
        self.assertEqual(self.option.get_option("program_eeprom_split"), 65024)
        self.assertEqual(self.option.get_option("usb_isp_enabled"), True)
        self.assertEqual(self.option.get_option("usb_ice_enabled"), False)
        self.assertEqual(self.option.get_option("usb_auto_calibration"), True)
        self.assertEqual(self.option.get_option("com_ice_port"), 3)

    def test_build_default_payload(self):
        packet = self.protocol.build_options()
        self.assertEqual(len(packet), 40)
        # Official STC-ISP v6.96S defaults for STC8H8K64U:
        expected = bytearray(40 * [0xFF])
        expected[3] = 0x00
        expected[6] = 0x00
        expected[22] = 0x00
        expected[24:28] = (22118400).to_bytes(4, "big")
        expected[28:30] = bytes([0x5D, 0x02])
        expected[30] = 0x01
        expected[32] = 0xFD
        expected[34] = 0xFF
        expected[35] = 0xFF
        expected[36] = 0x8B
        expected[37] = 0xBF
        expected[38] = 0xF7
        expected[39] = 0xFE
        self.assertEqual(packet, bytes(expected))

    def test_modify_hardware_options(self):
        self.option.set_option("reset_pin_enabled", "false")
        self.assertEqual(self.protocol.build_options()[37], 0xAF)
        self.option.set_option("reset_pin_enabled", "true")
        self.assertEqual(self.protocol.build_options()[37], 0xBF)

        self.option.set_option("low_voltage_threshold", "3")
        self.assertEqual(self.protocol.build_options()[37], 0xBC)
        self.assertEqual(self.option.get_option("low_voltage_threshold"), 3)

        self.option.set_option("low_voltage_reset", "false")
        self.assertEqual(self.protocol.build_options()[37], 0xFC)

        self.option.set_option("usb_isp_enabled", "false")
        self.assertEqual(self.protocol.build_options()[32], 0xED)

        self.option.set_option("eeprom_erase_enabled", "true")
        self.assertEqual(self.protocol.build_options()[32], 0xEF)

        self.option.set_option("usb_ice_enabled", "true")
        self.assertEqual(self.protocol.build_options()[35], 0xDF)
        self.option.set_option("com_ice_port", "1")
        self.assertEqual(self.protocol.build_options()[35], 0x5F)
        self.option.set_option("usb_auto_calibration", "false")
        self.assertEqual(self.protocol.build_options()[35], 0x5E)

        self.option.set_option("program_eeprom_split", "61440")
        self.assertEqual(self.protocol.build_options()[39], 0xF0)
        self.assertEqual(self.option.get_option("program_eeprom_split"), 61440)

    def test_ai_alias_magic(self):
        self.protocol.model = MCUModelDatabase.find_model(0x7784)
        self.assertEqual(self.protocol.build_options()[37], 0xBF)

    def test_early_bsl_reset_pin_quirk(self):
        self.protocol.bsl_version = 0x73
        self.assertEqual(self.protocol.build_options()[37], 0xAF)

    def test_password_and_rs485_preserved(self):
        # bit 2 = 0 (RS485 control enabled), bit 3 = 0 (password check required)
        status = make_status((0xF1, 0x8B, 0xBF, 0xFF, 0xF7, 0xFE))
        option = Stc8h8k64uOption(status)
        self.protocol.options = option
        payload = self.protocol.build_options()
        self.assertEqual(payload[32], 0xF1)


if __name__ == "__main__":
    unittest.main()
