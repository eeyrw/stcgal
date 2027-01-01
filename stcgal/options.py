#
# Copyright (c) 2013-2016 Grigori Goronzy <greg@chown.ath.cx>
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#

import struct
from abc import ABC
from stcgal.utils import Utils
from stcgal.stc8meta import (
    flags_for_magic, category_for_magic, layout_for_magic,
    is_legacy_stc8, status_layout_for_category, split_unit_for_category,
    OPTION_LAYOUTS,
)

class BaseOption(ABC):
    """Base class for options"""

    def __init__(self):
        self.options = ()
        self.msr = None

    def print(self):
        """Print current configuration to standard output"""
        print("Target options:")
        for name, get_func, _ in self.options:
            print("  %s=%s" % (name, get_func()))

    def set_option(self, name, value):
        """Set value of a specific option"""
        for opt, _, set_func in self.options:
            if opt == name:
                print("Option %s=%s" % (name, value))
                set_func(value)
                return
        raise ValueError("unknown")

    def get_option(self, name):
        """Get option value for a specific option"""
        for opt, get_func, _ in self.options:
            if opt == name:
                return get_func()
        raise ValueError("unknown")

    def get_msr(self):
        """Get array of model-specific configuration registers"""
        return bytes(self.msr)


class Stc89Option(BaseOption):
    """Manipulation STC89 series option byte"""

    def __init__(self, msr):
        super().__init__()
        self.msr = msr
        self.options = (
            ("cpu_6t_enabled", self.get_t6, self.set_t6),
            ("bsl_pindetect_enabled", self.get_pindetect, self.set_pindetect),
            ("eeprom_erase_enabled", self.get_ee_erase, self.set_ee_erase),
            ("clock_gain", self.get_clock_gain, self.set_clock_gain),
            ("ale_enabled", self.get_ale, self.set_ale),
            ("xram_enabled", self.get_xram, self.set_xram),
            ("watchdog_por_enabled", self.get_watchdog, self.set_watchdog),
        )

    def get_msr(self):
        return self.msr

    def get_t6(self):
        return not bool(self.msr & 1)

    def set_t6(self, val):
        val = Utils.to_bool(val)
        self.msr &= 0xfe
        self.msr |= 0x01 if not bool(val) else 0x00

    def get_pindetect(self):
        return not bool(self.msr & 4)

    def set_pindetect(self, val):
        val = Utils.to_bool(val)
        self.msr &= 0xfb
        self.msr |= 0x04 if not bool(val) else 0x00

    def get_ee_erase(self):
        return not bool(self.msr & 8)

    def set_ee_erase(self, val):
        val = Utils.to_bool(val)
        self.msr &= 0xf7
        self.msr |= 0x08 if not bool(val) else 0x00

    def get_clock_gain(self):
        gain = bool(self.msr & 16)
        return "high" if gain else "low"

    def set_clock_gain(self, val):
        gains = {"low": 0, "high": 0x10}
        if val not in gains.keys():
            raise ValueError("must be one of %s" % list(gains.keys()))
        self.msr &= 0xef
        self.msr |= gains[val]

    def get_ale(self):
        return bool(self.msr & 32)

    def set_ale(self, val):
        val = Utils.to_bool(val)
        self.msr &= 0xdf
        self.msr |= 0x20 if bool(val) else 0x00

    def get_xram(self):
        return bool(self.msr & 64)

    def set_xram(self, val):
        val = Utils.to_bool(val)
        self.msr &= 0xbf
        self.msr |= 0x40 if bool(val) else 0x00

    def get_watchdog(self):
        return not bool(self.msr & 128)

    def set_watchdog(self, val):
        val = Utils.to_bool(val)
        self.msr &= 0x7f
        self.msr |= 0x80 if not bool(val) else 0x00


class Stc12AOption(BaseOption):
    """Manipulate STC12A series option bytes"""

    def __init__(self, msr):
        super().__init__()
        assert len(msr) == 4
        self.msr = bytearray(msr)

        """list of options and their handlers"""
        self.options = (
            ("low_voltage_reset", self.get_low_voltage_detect, self.set_low_voltage_detect),
            ("clock_source", self.get_clock_source, self.set_clock_source),
            ("watchdog_por_enabled", self.get_watchdog, self.set_watchdog),
            ("watchdog_stop_idle", self.get_watchdog_idle, self.set_watchdog_idle),
            ("watchdog_prescale", self.get_watchdog_prescale, self.set_watchdog_prescale),
            ("eeprom_erase_enabled", self.get_ee_erase, self.set_ee_erase),
            ("bsl_pindetect_enabled", self.get_pindetect, self.set_pindetect),
        )

    def get_low_voltage_detect(self):
        lvd = bool(self.msr[3] & 64)
        return "high" if not lvd else "low"

    def set_low_voltage_detect(self, val):
        lvds = {"low": 1, "high": 0}
        if val not in lvds.keys():
            raise ValueError("must be one of %s" % list(lvds.keys()))
        self.msr[3] &= 0xbf
        self.msr[3] |= lvds[val] << 6

    def get_clock_source(self):
        source = bool(self.msr[0] & 2)
        return "external" if source else "internal"

    def set_clock_source(self, val):
        sources = {"internal": 0, "external": 1}
        if val not in sources.keys():
            raise ValueError("must be one of %s" % list(sources.keys()))
        self.msr[0] &= 0xfd
        self.msr[0] |= sources[val] << 1

    def get_watchdog(self):
        return not bool(self.msr[1] & 32)

    def set_watchdog(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0xdf
        self.msr[1] |= 0x20 if not val else 0x00

    def get_watchdog_idle(self):
        return not bool(self.msr[1] & 8)

    def set_watchdog_idle(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0xf7
        self.msr[1] |= 0x08 if not val else 0x00

    def get_watchdog_prescale(self):
        return 2 ** (((self.msr[1]) & 0x07) + 1)

    def set_watchdog_prescale(self, val):
        val = Utils.to_int(val)
        wd_vals = {2: 0, 4: 1, 8: 2, 16: 3, 32: 4, 64: 5, 128: 6, 256: 7}
        if val not in wd_vals.keys():
            raise ValueError("must be one of %s" % list(wd_vals.keys()))
        self.msr[1] &= 0xf8
        self.msr[1] |= wd_vals[val]

    def get_ee_erase(self):
        return not bool(self.msr[2] & 2)

    def set_ee_erase(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xfd
        self.msr[2] |= 0x02 if not val else 0x00

    def get_pindetect(self):
        return not bool(self.msr[2] & 1)

    def set_pindetect(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xfe
        self.msr[2] |= 0x01 if not val else 0x00


class Stc12Option(BaseOption):
    """Manipulate STC10/11/12 series option bytes"""

    def __init__(self, msr):
        super().__init__()
        assert len(msr) == 4
        self.msr = bytearray(msr)

        """list of options and their handlers"""
        self.options = (
            ("reset_pin_enabled", self.get_reset_pin_enabled, self.set_reset_pin_enabled),
            ("low_voltage_reset", self.get_low_voltage_detect, self.set_low_voltage_detect),
            ("oscillator_stable_delay", self.get_osc_stable_delay, self.set_osc_stable_delay),
            ("por_reset_delay", self.get_por_delay, self.set_por_delay),
            ("clock_gain", self.get_clock_gain, self.set_clock_gain),
            ("clock_source", self.get_clock_source, self.set_clock_source),
            ("watchdog_por_enabled", self.get_watchdog, self.set_watchdog),
            ("watchdog_stop_idle", self.get_watchdog_idle, self.set_watchdog_idle),
            ("watchdog_prescale", self.get_watchdog_prescale, self.set_watchdog_prescale),
            ("eeprom_erase_enabled", self.get_ee_erase, self.set_ee_erase),
            ("bsl_pindetect_enabled", self.get_pindetect, self.set_pindetect),
        )

    def get_reset_pin_enabled(self):
        return bool(self.msr[0] & 1)

    def set_reset_pin_enabled(self, val):
        val = Utils.to_bool(val)
        self.msr[0] &= 0xfe
        self.msr[0] |= 0x01 if bool(val) else 0x00

    def get_low_voltage_detect(self):
        return not bool(self.msr[0] & 64)

    def set_low_voltage_detect(self, val):
        val = Utils.to_bool(val)
        self.msr[0] &= 0xbf
        self.msr[0] |= 0x40 if not val else 0x00

    def get_osc_stable_delay(self):
        return 2 ** (((self.msr[0] >> 4) & 0x03) + 12)

    def set_osc_stable_delay(self, val):
        val = Utils.to_int(val)
        osc_vals = {4096: 0, 8192: 1, 16384: 2, 32768: 3}
        if val not in osc_vals.keys():
            raise ValueError("must be one of %s" % list(osc_vals.keys()))
        self.msr[0] &= 0xcf
        self.msr[0] |= osc_vals[val] << 4

    def get_por_delay(self):
        delay = not bool(self.msr[1] & 128)
        return "long" if delay else "short"

    def set_por_delay(self, val):
        delays = {"short": 1, "long": 0}
        if val not in delays.keys():
            raise ValueError("must be one of %s" % list(delays.keys()))
        self.msr[1] &= 0x7f
        self.msr[1] |= delays[val] << 7

    def get_clock_gain(self):
        gain = bool(self.msr[1] & 64)
        return "high" if gain else "low"

    def set_clock_gain(self, val):
        gains = {"low": 0, "high": 1}
        if val not in gains.keys():
            raise ValueError("must be one of %s" % list(gains.keys()))
        self.msr[1] &= 0xbf
        self.msr[1] |= gains[val] << 6

    def get_clock_source(self):
        source = bool(self.msr[1] & 2)
        return "external" if source else "internal"

    def set_clock_source(self, val):
        sources = {"internal": 0, "external": 1}
        if val not in sources.keys():
            raise ValueError("must be one of %s" % list(sources.keys()))
        self.msr[1] &= 0xfd
        self.msr[1] |= sources[val] << 1

    def get_watchdog(self):
        return not bool(self.msr[2] & 32)

    def set_watchdog(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xdf
        self.msr[2] |= 0x20 if not val else 0x00

    def get_watchdog_idle(self):
        return not bool(self.msr[2] & 8)

    def set_watchdog_idle(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xf7
        self.msr[2] |= 0x08 if not val else 0x00

    def get_watchdog_prescale(self):
        return 2 ** (((self.msr[2]) & 0x07) + 1)

    def set_watchdog_prescale(self, val):
        val = Utils.to_int(val)
        wd_vals = {2: 0, 4: 1, 8: 2, 16: 3, 32: 4, 64: 5, 128: 6, 256: 7}
        if val not in wd_vals.keys():
            raise ValueError("must be one of %s" % list(wd_vals.keys()))
        self.msr[2] &= 0xf8
        self.msr[2] |= wd_vals[val]

    def get_ee_erase(self):
        return not bool(self.msr[3] & 2)

    def set_ee_erase(self, val):
        val = Utils.to_bool(val)
        self.msr[3] &= 0xfd
        self.msr[3] |= 0x02 if not val else 0x00

    def get_pindetect(self):
        return not bool(self.msr[3] & 1)

    def set_pindetect(self, val):
        val = Utils.to_bool(val)
        self.msr[3] &= 0xfe
        self.msr[3] |= 0x01 if not val else 0x00


class Stc15AOption(BaseOption):
    def __init__(self, msr):
        super().__init__()
        assert len(msr) == 13
        self.msr = bytearray(msr)

        self.options = (
            ("reset_pin_enabled", self.get_reset_pin_enabled, self.set_reset_pin_enabled),
            ("watchdog_por_enabled", self.get_watchdog, self.set_watchdog),
            ("watchdog_stop_idle", self.get_watchdog_idle, self.set_watchdog_idle),
            ("watchdog_prescale", self.get_watchdog_prescale, self.set_watchdog_prescale),
            ("low_voltage_reset", self.get_lvrs, self.set_lvrs),
            ("low_voltage_threshold", self.get_low_voltage, self.set_low_voltage),
            ("eeprom_lvd_inhibit", self.get_eeprom_lvd, self.set_eeprom_lvd),
            ("eeprom_erase_enabled", self.get_ee_erase, self.set_ee_erase),
            ("bsl_pindetect_enabled", self.get_pindetect, self.set_pindetect),
        )

    def set_trim(self, val):
        self.msr[3:5] = struct.pack(">H", val)

    def get_reset_pin_enabled(self):
        return bool(self.msr[0] & 16)

    def set_reset_pin_enabled(self, val):
        val = Utils.to_bool(val)
        self.msr[0] &= 0xef
        self.msr[0] |= 0x10 if bool(val) else 0x00

    def get_watchdog(self):
        return not bool(self.msr[2] & 32)

    def set_watchdog(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xdf
        self.msr[2] |= 0x20 if not val else 0x00

    def get_watchdog_idle(self):
        return not bool(self.msr[2] & 8)

    def set_watchdog_idle(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xf7
        self.msr[2] |= 0x08 if not val else 0x00

    def get_watchdog_prescale(self):
        return 2 ** (((self.msr[2]) & 0x07) + 1)

    def set_watchdog_prescale(self, val):
        val = Utils.to_int(val)
        wd_vals = {2: 0, 4: 1, 8: 2, 16: 3, 32: 4, 64: 5, 128: 6, 256: 7}
        if val not in wd_vals.keys():
            raise ValueError("must be one of %s" % list(wd_vals.keys()))
        self.msr[2] &= 0xf8
        self.msr[2] |= wd_vals[val]

    def get_lvrs(self):
        return bool(self.msr[1] & 64)

    def set_lvrs(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0xbf
        self.msr[1] |= 0x40 if val else 0x00

    def get_eeprom_lvd(self):
        return bool(self.msr[1] & 128)

    def set_eeprom_lvd(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0x7f
        self.msr[1] |= 0x80 if val else 0x00

    def get_low_voltage(self):
        return self.msr[1] & 0x07

    def set_low_voltage(self, val):
        val = Utils.to_int(val)
        if val not in range(0, 8):
            raise ValueError("must be one of %s" % list(range(0, 8)))
        self.msr[1] &= 0xf8
        self.msr[1] |= val

    def get_ee_erase(self):
        return not bool(self.msr[12] & 2)

    def set_ee_erase(self, val):
        val = Utils.to_bool(val)
        self.msr[12] &= 0xfd
        self.msr[12] |= 0x02 if not val else 0x00

    def get_pindetect(self):
        return not bool(self.msr[12] & 1)

    def set_pindetect(self, val):
        val = Utils.to_bool(val)
        self.msr[12] &= 0xfe
        self.msr[12] |= 0x01 if not val else 0x00


class Stc15Option(BaseOption):
    def __init__(self, msr):
        super().__init__()
        assert len(msr) >= 4
        self.msr = bytearray(msr)

        self.options = (
            ("reset_pin_enabled", self.get_reset_pin_enabled, self.set_reset_pin_enabled),
            ("clock_source", self.get_clock_source, self.set_clock_source),
            ("clock_gain", self.get_clock_gain, self.set_clock_gain),
            ("watchdog_por_enabled", self.get_watchdog, self.set_watchdog),
            ("watchdog_stop_idle", self.get_watchdog_idle, self.set_watchdog_idle),
            ("watchdog_prescale", self.get_watchdog_prescale, self.set_watchdog_prescale),
            ("low_voltage_reset", self.get_lvrs, self.set_lvrs),
            ("low_voltage_threshold", self.get_low_voltage, self.set_low_voltage),
            ("eeprom_lvd_inhibit", self.get_eeprom_lvd, self.set_eeprom_lvd),
            ("eeprom_erase_enabled", self.get_ee_erase, self.set_ee_erase),
            ("bsl_pindetect_enabled", self.get_pindetect, self.set_pindetect),
            ("por_reset_delay", self.get_por_delay, self.set_por_delay),
            ("rstout_por_state", self.get_p33_state, self.set_p33_state),
            ("uart2_passthrough", self.get_uart_passthrough, self.set_uart_passthrough),
            ("uart2_pin_mode", self.get_uart_pin_mode, self.set_uart_pin_mode),
        )

        if len(msr) > 4:
            self.options += (("cpu_core_voltage", self.get_core_voltage, self.set_core_voltage),)

    def get_reset_pin_enabled(self):
        return not bool(self.msr[2] & 16)

    def set_reset_pin_enabled(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xef
        self.msr[2] |= 0x10 if not bool(val) else 0x00

    def get_clock_source(self):
        source = bool(self.msr[2] & 0x01)
        return "internal" if source else "external"

    def set_clock_source(self, val):
        sources = {"internal": 1, "external": 0}
        if val not in sources.keys():
            raise ValueError("must be one of %s" % list(sources.keys()))
        self.msr[2] &= 0xfe
        self.msr[2] |= sources[val]

    def get_clock_gain(self):
        gain = bool(self.msr[2] & 0x02)
        return "high" if gain else "low"

    def set_clock_gain(self, val):
        gains = {"low": 0, "high": 1}
        if val not in gains.keys():
            raise ValueError("must be one of %s" % list(gains.keys()))
        self.msr[2] &= 0xfd
        self.msr[2] |= gains[val] << 1

    def get_watchdog(self):
        return not bool(self.msr[0] & 32)

    def set_watchdog(self, val):
        val = Utils.to_bool(val)
        self.msr[0] &= 0xdf
        self.msr[0] |= 0x20 if not val else 0x00

    def get_watchdog_idle(self):
        return not bool(self.msr[0] & 8)

    def set_watchdog_idle(self, val):
        val = Utils.to_bool(val)
        self.msr[0] &= 0xf7
        self.msr[0] |= 0x08 if not val else 0x00

    def get_watchdog_prescale(self):
        return 2 ** (((self.msr[0]) & 0x07) + 1)

    def set_watchdog_prescale(self, val):
        val = Utils.to_int(val)
        wd_vals = {2: 0, 4: 1, 8: 2, 16: 3, 32: 4, 64: 5, 128: 6, 256: 7}
        if val not in wd_vals.keys():
            raise ValueError("must be one of %s" % list(wd_vals.keys()))
        self.msr[0] &= 0xf8
        self.msr[0] |= wd_vals[val]

    def get_lvrs(self):
        return not bool(self.msr[1] & 64)

    def set_lvrs(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0xbf
        self.msr[1] |= 0x40 if not val else 0x00

    def get_eeprom_lvd(self):
        return bool(self.msr[1] & 128)

    def set_eeprom_lvd(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0x7f
        self.msr[1] |= 0x80 if val else 0x00

    def get_low_voltage(self):
        return self.msr[1] & 0x07

    def set_low_voltage(self, val):
        val = Utils.to_int(val)
        if val not in range(0, 8):
            raise ValueError("must be one of %s" % list(range(0, 8)))
        self.msr[1] &= 0xf8
        self.msr[1] |= val

    def get_ee_erase(self):
        return bool(self.msr[3] & 2)

    def set_ee_erase(self, val):
        val = Utils.to_bool(val)
        self.msr[3] &= 0xfd
        self.msr[3] |= 0x02 if val else 0x00

    def get_pindetect(self):
        return not bool(self.msr[3] & 1)

    def set_pindetect(self, val):
        val = Utils.to_bool(val)
        self.msr[3] &= 0xfe
        self.msr[3] |= 0x01 if not val else 0x00

    def get_por_delay(self):
        delay = bool(self.msr[2] & 128)
        return "long" if delay else "short"

    def set_por_delay(self, val):
        delays = {"short": 0, "long": 1}
        if val not in delays.keys():
            raise ValueError("must be one of %s" % list(delays.keys()))
        self.msr[2] &= 0x7f
        self.msr[2] |= delays[val] << 7

    def get_p33_state(self):
        return "high" if self.msr[2] & 0x08 else "low"

    def set_p33_state(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xf7
        self.msr[2] |= 0x08 if val else 0x00

    def get_uart_passthrough(self):
        return bool(self.msr[2] & 0x40)

    def set_uart_passthrough(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xbf
        self.msr[2] |= 0x40 if val else 0x00

    def get_uart_pin_mode(self):
        return "push-pull" if bool(self.msr[2] & 0x20) else "normal"

    def set_uart_pin_mode(self, val):
        delays = {"normal": 0, "push-pull": 1}
        if val not in delays.keys():
            raise ValueError("must be one of %s" % list(delays.keys()))
        self.msr[2] &= 0xdf
        self.msr[2] |= 0x20 if val else 0x00

    def get_core_voltage(self):
        if self.msr[4] == 0xea: return "low"
        elif self.msr[4] == 0xf7: return "mid"
        elif self.msr[4] == 0xfd: return "high"
        return "unknown"

    def set_core_voltage(self, val):
        volt_vals = {"low": 0xea, "mid": 0xf7, "high": 0xfd}
        if val not in volt_vals.keys():
            raise ValueError("must be one of %s" % list(volt_vals.keys()))
        self.msr[4] = volt_vals[val]

class Stc8Option(BaseOption):
    def __init__(self, msr):
        super().__init__()
        assert len(msr) >= 5
        self.msr = bytearray(msr)

        self.options = (
            ("reset_pin_enabled", self.get_reset_pin_enabled, self.set_reset_pin_enabled),
            ("clock_gain", self.get_clock_gain, self.set_clock_gain),
            ("watchdog_por_enabled", self.get_watchdog, self.set_watchdog),
            ("watchdog_stop_idle", self.get_watchdog_idle, self.set_watchdog_idle),
            ("watchdog_prescale", self.get_watchdog_prescale, self.set_watchdog_prescale),
            ("low_voltage_reset", self.get_lvrs, self.set_lvrs),
            ("low_voltage_threshold", self.get_low_voltage, self.set_low_voltage),
            ("eeprom_erase_enabled", self.get_ee_erase, self.set_ee_erase),
            ("bsl_pindetect_enabled", self.get_pindetect, self.set_pindetect),
            ("por_reset_delay", self.get_por_delay, self.set_por_delay),
            ("rstout_por_state", self.get_p20_state, self.set_p20_state),
            ("uart1_remap", self.get_uart1_remap, self.set_uart1_remap),
            ("uart2_passthrough", self.get_uart_passthrough, self.set_uart_passthrough),
            ("uart2_pin_mode", self.get_uart_pin_mode, self.set_uart_pin_mode),
            ("epwm_open_drain", self.get_epwm_pp, self.set_epwm_pp),
            ("program_eeprom_split", self.get_flash_split, self.set_flash_split),
        )

    def get_reset_pin_enabled(self):
        return not bool(self.msr[2] & 16)

    def set_reset_pin_enabled(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xef
        self.msr[2] |= 0x10 if not bool(val) else 0x00

    def get_clock_gain(self):
        gain = bool(self.msr[1] & 0x02)
        return "high" if gain else "low"

    def set_clock_gain(self, val):
        gains = {"low": 0, "high": 1}
        if val not in gains.keys():
            raise ValueError("must be one of %s" % list(gains.keys()))
        self.msr[1] &= 0xfd
        self.msr[1] |= gains[val] << 1

    def get_watchdog(self):
        return not bool(self.msr[3] & 32)

    def set_watchdog(self, val):
        val = Utils.to_bool(val)
        self.msr[3] &= 0xdf
        self.msr[3] |= 0x20 if not val else 0x00

    def get_watchdog_idle(self):
        return not bool(self.msr[3] & 8)

    def set_watchdog_idle(self, val):
        val = Utils.to_bool(val)
        self.msr[3] &= 0xf7
        self.msr[3] |= 0x08 if not val else 0x00

    def get_watchdog_prescale(self):
        return 2 ** (((self.msr[3]) & 0x07) + 1)

    def set_watchdog_prescale(self, val):
        val = Utils.to_int(val)
        wd_vals = {2: 0, 4: 1, 8: 2, 16: 3, 32: 4, 64: 5, 128: 6, 256: 7}
        if val not in wd_vals.keys():
            raise ValueError("must be one of %s" % list(wd_vals.keys()))
        self.msr[3] &= 0xf8
        self.msr[3] |= wd_vals[val]

    def get_lvrs(self):
        return not bool(self.msr[2] & 64)

    def set_lvrs(self, val):
        val = Utils.to_bool(val)
        self.msr[2] &= 0xbf
        self.msr[2] |= 0x40 if not val else 0x00

    def get_low_voltage(self):
        return 3 - self.msr[2] & 0x03

    def set_low_voltage(self, val):
        val = Utils.to_int(val)
        if val not in range(0, 4):
            raise ValueError("must be one of %s" % list(range(0, 4)))
        self.msr[2] &= 0xfc
        self.msr[2] |= 3 - val

    def get_ee_erase(self):
        return bool(self.msr[0] & 2)

    def set_ee_erase(self, val):
        val = Utils.to_bool(val)
        self.msr[0] &= 0xfd
        self.msr[0] |= 0x02 if val else 0x00

    def get_pindetect(self):
        return not bool(self.msr[0] & 1)

    def set_pindetect(self, val):
        val = Utils.to_bool(val)
        self.msr[0] &= 0xfe
        self.msr[0] |= 0x01 if not val else 0x00

    def get_por_delay(self):
        delay = bool(self.msr[1] & 128)
        return "long" if delay else "short"

    def set_por_delay(self, val):
        delays = {"short": 0, "long": 1}
        if val not in delays.keys():
            raise ValueError("must be one of %s" % list(delays.keys()))
        self.msr[1] &= 0x7f
        self.msr[1] |= delays[val] << 7

    def get_p20_state(self):
        return "high" if self.msr[1] & 0x08 else "low"

    def set_p20_state(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0xf7
        self.msr[1] |= 0x08 if val else 0x00

    def get_uart_passthrough(self):
        return bool(self.msr[1] & 0x10)

    def set_uart_passthrough(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0xef
        self.msr[1] |= 0x10 if val else 0x00

    def get_uart_pin_mode(self):
        return "push-pull" if bool(self.msr[1] & 0x20) else "normal"

    def set_uart_pin_mode(self, val):
        modes = {"normal": 0, "push-pull": 1}
        if val not in modes.keys():
            raise ValueError("must be one of %s" % list(modes.keys()))
        self.msr[1] &= 0xdf
        self.msr[1] |= 0x20 if modes[val] else 0x00

    def get_epwm_pp(self):
        return bool(self.msr[1] & 0x04)

    def set_epwm_pp(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0xfb
        self.msr[1] |= 0x04 if val else 0x00

    def get_uart1_remap(self):
        return bool(self.msr[1] & 0x40)

    def set_uart1_remap(self, val):
        val = Utils.to_bool(val)
        self.msr[1] &= 0xbf
        self.msr[1] |= 0x40 if val else 0x00

    def get_flash_split(self):
        return self.msr[4] * 256

    def set_flash_split(self, val):
        num_val = Utils.to_int(val)
        if num_val < 512 or num_val > 65024 or (num_val % 512) != 0:
            raise ValueError("must be between 512 and 65024 bytes and a multiple of 512 bytes")
        self.msr[4] = num_val // 256


class Stc8xOption(BaseOption):
    """Generic option handling for the STC8 and STC32 families.

    The layout follows the descriptor tables and 40/41-byte payload builder
    (FUN_0044a090) of STC-ISP v6.96S.  ``opt`` is the 19-byte internal option
    array used by the official tool (16 option-page bytes plus RS485 helper
    bytes); the status packet is decoded into this representation and
    :meth:`build_payload` converts it back to the MCU option payload.
    """

    # Logical descriptor ID -> option name.  Tool-only descriptors (IRC input,
    # Program OR, trim mode, fill actions, etc.) are intentionally omitted.
    LID_NAMES = {
        0x05: "bsl_pindetect_enabled",
        0x07: "por_reset_delay",
        0x09: "reset_pin_enabled",
        0x0b: "low_voltage_reset",
        0x0d: "low_voltage_threshold",
        0x11: "watchdog_por_enabled",
        0x13: "watchdog_prescale",
        0x15: "watchdog_stop_idle",
        0x17: "eeprom_erase_enabled",
        0x19: "rstout_por_state",
        0x1b: "uart2_passthrough",
        0x1d: "uart2_pin_mode",
        0x25: "clock_gain",
        0x41: "uart1_remap",
        0x43: "epwm_open_drain",
        0x45: "program_eeprom_split",
        0x4a: "usb_ice_enabled",
        0x4c: "usb_auto_calibration",
        0x4e: "com_ice_port",
        0x50: "usb_isp_clock_source",
        0x52: "eeprom_disabled",
        0x5a: "swd_ice_enabled",
        0x5c: "swd_ice_port",
        0x5e: "usb_isp_enabled",
        0x64: "wtst_initial_value",
        0x66: "p54_switch_enabled",
        0x68: "p10_p11_swap_enabled",
        0x6a: "cpu_mode",
        0x6c: "user_system_program_enabled",
        0x6e: "user_system_program_size",
    }

    def __init__(self, status_packet, magic, bsl_version=0x74, model=None):
        super().__init__()
        self.magic = magic
        self.flags = flags_for_magic(magic)
        self.category = category_for_magic(magic)
        self.legacy = is_legacy_stc8(self.category)
        self.bsl_version = bsl_version
        self.model = model
        self.layout_name = layout_for_magic(magic)
        self.status_layout = status_layout_for_category(self.category)
        self.opt = bytearray([0xff] * 19)
        self.password_protected = False
        self.raw_status = bytes(status_packet)
        self._decode_status(status_packet)

        # Build the exposed option list from the official descriptor table.
        self._desc = {}
        options = []
        if self.layout_name and self.layout_name in OPTION_LAYOUTS:
            for lid, idx, mask, flags in OPTION_LAYOUTS[self.layout_name]:
                if idx == 255:
                    continue
                name = self.LID_NAMES.get(lid)
                if not name or name in self._desc:
                    continue
                self._desc[name] = (idx, mask, flags)
                options.append((name,
                                lambda n=name: self._get_option_value(n),
                                lambda v, n=name: self._set_option_value(n, v)))
        # Ambiguous options whose descriptor is only present in some tables
        # are added on demand by the table above; for STC8H8K64U keep the
        # historical option naming/order compatible with earlier tests.
        if self.magic in (0xf784, 0x7784):
            order = ["reset_pin_enabled", "clock_gain",
                     "watchdog_por_enabled", "watchdog_stop_idle",
                     "watchdog_prescale", "low_voltage_reset",
                     "low_voltage_threshold", "eeprom_erase_enabled",
                     "bsl_pindetect_enabled", "por_reset_delay",
                     "uart1_remap", "program_eeprom_split",
                     "usb_isp_enabled", "usb_ice_enabled",
                     "usb_auto_calibration", "com_ice_port"]
            by_name = {n: (n, g, s) for n, g, s in options}
            ordered = []
            for n in order:
                if n in by_name:
                    ordered.append(by_name[n])
            for item in options:
                if item[0] not in order:
                    ordered.append(item)
            options = ordered
        self.options = tuple(options)

    # ------------------------------------------------------------------
    # Status packet decoding
    # ------------------------------------------------------------------
    def _decode_status(self, status):
        if status is None or len(status) < 17:
            raise ValueError("status packet too short for STC8 options")
        group = self.status_layout
        # Option registers stored in the status packet.
        self.opt[0] = status[10]
        if group == "C":
            self.opt[1] = status[8]
            self.opt[4] = status[11]
            self.opt[5] = status[12]
        elif group == "A":
            self.opt[1] = status[11]
            self.opt[5] = status[12]
        else:
            self.opt[1] = status[11]

        if self.legacy:
            self.opt[2] = status[15]
        else:
            self.opt[2] = status[15] & 0x7f

        raw16 = status[16]
        if not self.legacy and (self.flags & 8):
            if self.category == 0x4c:
                self.opt[3] = (0x7f - raw16) & 0xff
            elif self.category == 0x59:
                self.opt[3] = (0x7a - raw16) & 0xff
            else:
                self.opt[3] = raw16
        else:
            self.opt[3] = raw16

        # Payload byte 32 = ((opt[14] | 0xec) ^ 0x02), with bit 2
        # controlled by RS485 option opt[16] bit 0 and bit 3 by the
        # user-key check flag.
        b = status[9]
        opt14 = 0
        if b & 0x01:
            opt14 |= 0x01
        if not (b & 0x02):
            opt14 |= 0x02
        if b & 0x10:
            opt14 |= 0x10
        self.opt[14] = opt14
        self.opt[16] = 0xff if (b & 0x04) else 0xfe
        self.opt[17] = 0xff
        self.opt[18] = 0xff
        self.password_protected = not bool(b & 0x08)

        # STC32F WTST option byte 12 is not readable from the status
        # packet; zero selects STC-ISP's automatic frequency-based value.
        if self.category == 0x54:
            self.opt[12] = 0

    # ------------------------------------------------------------------
    # Descriptor bit helpers
    # ------------------------------------------------------------------
    def _desc_for(self, name):
        return self._desc[name]

    def _raw_bit(self, name):
        idx, mask, _ = self._desc_for(name)
        return bool(self.opt[idx] & mask)

    def _checkbox(self, name):
        idx, mask, flags = self._desc_for(name)
        raw = bool(self.opt[idx] & mask)
        if flags & 1:
            return not raw
        return raw

    def _set_checkbox(self, name, val):
        idx, mask, flags = self._desc_for(name)
        checked = Utils.to_bool(val)
        if flags & 1:
            checked = not checked
        if checked:
            self.opt[idx] |= mask
        else:
            self.opt[idx] &= (~mask & 0xff)

    def _field_shift(self, mask):
        shift = 0
        while shift < 8 and not (mask & (1 << shift)):
            shift += 1
        return shift

    def _field(self, name):
        idx, mask, flags = self._desc_for(name)
        shift = self._field_shift(mask)
        value = (self.opt[idx] & mask) >> shift
        if flags & 1:
            value ^= (mask >> shift)
        return value

    def _set_field(self, name, value):
        idx, mask, flags = self._desc_for(name)
        shift = self._field_shift(mask)
        v = Utils.to_int(value)
        maxv = mask >> shift
        if v < 0 or v > maxv:
            raise ValueError("must be one of %s" % list(range(0, maxv + 1)))
        if flags & 1:
            v ^= maxv
        self.opt[idx] &= (~mask & 0xff)
        self.opt[idx] |= (v << shift) & mask

    # ------------------------------------------------------------------
    # Individual option getters/setters
    # ------------------------------------------------------------------
    def _get_option_value(self, name):
        if name == "reset_pin_enabled":
            # Descriptor is "RESET pin used as I/O port"; invert checkbox.
            return not self._checkbox(name)
        if name in ("low_voltage_reset", "watchdog_por_enabled",
                    "watchdog_stop_idle", "eeprom_erase_enabled",
                    "bsl_pindetect_enabled", "usb_isp_enabled",
                    "usb_ice_enabled", "usb_auto_calibration",
                    "swd_ice_enabled", "epwm_open_drain",
                    "uart2_passthrough", "uart1_remap",
                    "p54_switch_enabled", "p10_p11_swap_enabled",
                    "user_system_program_enabled", "eeprom_disabled"):
            return self._checkbox(name)
        if name == "clock_gain":
            return "high" if self._checkbox(name) else "low"
        if name == "por_reset_delay":
            return "long" if self._checkbox(name) else "short"
        if name == "rstout_por_state":
            return "low" if self._checkbox(name) else "high"
        if name == "uart2_pin_mode":
            return "push-pull" if self._checkbox(name) else "normal"
        if name == "watchdog_prescale":
            return 2 ** (self._field(name) + 1)
        if name == "low_voltage_threshold":
            return self._field(name)
        if name == "com_ice_port":
            return self._field(name)
        if name == "swd_ice_port":
            return self._field(name)
        if name == "usb_isp_clock_source":
            return self._field(name)
        if name == "program_eeprom_split":
            return self._get_flash_split()
        if name == "wtst_initial_value":
            return self.opt[self._desc_for(name)[0]]
        if name == "cpu_mode":
            return "32-bit" if self._raw_bit(name) else "8-bit"
        if name == "user_system_program_size":
            return self.opt[self._desc_for(name)[0]]
        raise ValueError("unknown option %s" % name)

    def _set_option_value(self, name, val):
        if name == "reset_pin_enabled":
            self._set_checkbox(name, not Utils.to_bool(val))
            return
        if name in ("low_voltage_reset", "watchdog_por_enabled",
                    "watchdog_stop_idle", "eeprom_erase_enabled",
                    "bsl_pindetect_enabled", "usb_isp_enabled",
                    "usb_ice_enabled", "usb_auto_calibration",
                    "swd_ice_enabled", "epwm_open_drain",
                    "uart2_passthrough", "uart1_remap",
                    "p54_switch_enabled", "p10_p11_swap_enabled",
                    "user_system_program_enabled", "eeprom_disabled"):
            self._set_checkbox(name, val)
            return
        if name == "clock_gain":
            gains = {"low": False, "high": True}
            if val not in gains:
                raise ValueError("must be one of %s" % list(gains.keys()))
            self._set_checkbox(name, gains[val])
            return
        if name == "por_reset_delay":
            delays = {"short": False, "long": True}
            if val not in delays:
                raise ValueError("must be one of %s" % list(delays.keys()))
            self._set_checkbox(name, delays[val])
            return
        if name == "rstout_por_state":
            states = {"high": False, "low": True}
            if val not in states:
                raise ValueError("must be one of %s" % list(states.keys()))
            self._set_checkbox(name, states[val])
            return
        if name == "uart2_pin_mode":
            modes = {"normal": False, "push-pull": True}
            if val not in modes:
                raise ValueError("must be one of %s" % list(modes.keys()))
            self._set_checkbox(name, modes[val])
            return
        if name == "watchdog_prescale":
            v = Utils.to_int(val)
            wd_vals = {2: 0, 4: 1, 8: 2, 16: 3, 32: 4, 64: 5,
                       128: 6, 256: 7}
            if v not in wd_vals:
                raise ValueError("must be one of %s" % list(wd_vals.keys()))
            self._set_field(name, wd_vals[v])
            return
        if name == "low_voltage_threshold":
            self._set_field(name, val)
            return
        if name in ("com_ice_port", "swd_ice_port",
                    "usb_isp_clock_source"):
            self._set_field(name, val)
            return
        if name == "program_eeprom_split":
            self._set_flash_split(val)
            return
        if name == "wtst_initial_value":
            v = Utils.to_int(val)
            if v not in range(0, 256):
                raise ValueError("must be in range 0..255")
            self.opt[self._desc_for(name)[0]] = v
            return
        if name == "cpu_mode":
            if isinstance(val, str):
                key = val.strip().lower()
                mapping = {"8-bit": False, "8bit": False, "8": False,
                           "32-bit": True, "32bit": True, "32": True}
                if key not in mapping:
                    raise ValueError("must be one of 8-bit, 32-bit")
                v = mapping[key]
            else:
                v = Utils.to_bool(val)
            self._set_checkbox(name, v)
            return
        if name == "user_system_program_size":
            v = Utils.to_int(val)
            if v not in range(0, 256):
                raise ValueError("must be in range 0..255")
            self.opt[self._desc_for(name)[0]] = v
            return
        raise ValueError("unknown option %s" % name)

    def _get_flash_split(self):
        cat = self.category
        total = self.model.total if self.model else None
        if cat == 0x4c:
            if total is None: total = 0x20000
            return total - self.opt[3] * 0x400
        if cat == 0x59:
            if total is None: total = 0x3d800
            return total - self.opt[3] * 0x800
        val = self.opt[3] * 0x100
        if val == 0 and total == 0x10000:
            return total
        return val

    def _set_flash_split(self, val):
        cat = self.category
        total = self.model.total if self.model else None
        v = Utils.to_int(val)
        if cat == 0x4c:
            if total is None: total = 0x20000
            if v < 0x400 or v > total or (v % 0x400):
                raise ValueError("invalid code flash size")
            self.opt[3] = (total - v) // 0x400
            return
        if cat == 0x59:
            if total is None: total = 0x3d800
            if v < 0x800 or v > total or (v % 0x800):
                raise ValueError("invalid code flash size")
            self.opt[3] = (total - v) // 0x800
            return
        if total is None: total = 0x10000
        if v < 512 or v > total or (v % 512):
            raise ValueError("must be between 512 and %d bytes and a multiple of 512 bytes" % total)
        self.opt[3] = (v // 0x100) & 0xff

    # ------------------------------------------------------------------
    # Payload builder: port of FUN_0044a090
    # ------------------------------------------------------------------
    def build_payload(self, trim_frequency, trim_value, trim_divider,
                      bsl_version=0x74, dc=1):
        opt = self.opt
        flags = self.flags
        cat = self.category
        payload = bytearray([0xff] * 40)

        # RS485 helper bytes (payload 1/3/6/7).
        payload[1] = opt[17]
        payload[3] = ((~opt[16]) & 0x02) << 3
        payload[6] = ((~opt[16]) & 0x04) << 2
        payload[7] = opt[18]

        # Common payload byte 32 (option byte 14 transform).
        b32 = ((opt[14] | 0xec) ^ 0x02) & 0xff
        if (opt[16] & 0x01) == 0:
            b32 &= 0xfb
        if self.password_protected:
            b32 &= 0xf7

        if self.legacy:
            # FUN_0044a090 category 0x168000..0x1a0000 branch (STC8A/8F).
            payload[0x16] = 0  # user key length
            payload[0x18:0x1c] = struct.pack(">I", int(trim_frequency))
            payload[0x1c] = trim_value[0]
            payload[0x1d] = trim_value[1]
            payload[0x1e] = trim_divider
            payload[0x20] = b32
            payload[0x24] = opt[0]
            payload[0x25] = opt[1]
            payload[0x26] = opt[2]
            if dc == 6:
                payload[0x26] = opt[2] & 0x7f
            if flags & 8:
                payload[0x27] = opt[3]
            return bytes(payload)

        # Modern branch: categories >= 0x35 (0x1a8000).
        payload[0x15] = opt[10]
        payload[0x16] = 0  # user key length
        if cat == 0x54:
            # STC32F: payload byte 23 selects CPU/WTST mode.
            if opt[12] == 0:
                payload[0x17] = 1 if trim_frequency < 0x3216441 else 2
            else:
                payload[0x17] = (opt[12] - 1) & 0xff
        payload[0x18:0x1c] = struct.pack(">I", int(trim_frequency))
        payload[0x1c] = trim_value[0]
        payload[0x1d] = trim_value[1]
        payload[0x1e] = trim_divider
        payload[0x1f] = opt[13]
        payload[0x20] = b32
        payload[0x22] = opt[4] | 0x20
        if dc == 8:
            payload[0x22] &= 0xdf
        payload[0x23] = opt[5]
        payload[0x24] = opt[0]
        payload[0x25] = opt[1]
        if bsl_version < 0x74 and cat == 0x3d:
            payload[0x25] ^= 0x10
        payload[0x26] = opt[2] | 0x80
        if dc == 6:
            payload[0x26] = opt[2] & 0x7f
        if (flags & 8) == 0:
            payload[0x27] = 0xff
        elif cat == 0x4c:
            payload[0x27] = (0x7f - opt[3]) & 0xff
        elif cat == 0x59:
            payload[0x27] = (0x7a - opt[3]) & 0xff
        else:
            payload[0x27] = opt[3]
        if cat == 0x58:
            payload.append(opt[11])
        elif cat == 0x59:
            payload.append((0x7a - opt[11]) & 0xff)
        return bytes(payload)


class Stc8h8k64uOption(Stc8xOption):
    """Backwards-compatible STC8H8K64U option helper."""

    def __init__(self, status_packet):
        from stcgal.models import MCUModelDatabase
        try:
            model = MCUModelDatabase.find_model(0xf784)
        except Exception:
            model = None
        Stc8xOption.__init__(self, status_packet, 0xf784,
                             bsl_version=0x74, model=model)
