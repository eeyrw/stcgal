[![Build Status](https://github.com/grigorig/stcgal/workflows/Python%20package/badge.svg?branch=master)](https://github.com/grigorig/stcgal/actions?query=workflow%3A%22Python+package%22)
[![Coverage Status](https://coveralls.io/repos/github/grigorig/stcgal/badge.svg?branch=master)](https://coveralls.io/github/grigorig/stcgal?branch=master)
[![PyPI version](https://badge.fury.io/py/stcgal.svg)](https://badge.fury.io/py/stcgal)

stcgal - STC MCU ISP flash tool
===============================

stcgal is a command-line in-system programming (ISP) tool for
[STC MCU Ltd](https://www.stcmcudata.com/) 8051/MCS-251 compatible
microcontrollers. It is a portable, scriptable replacement for STC's
Windows-only `STC-ISP` programming GUI.

STC microcontrollers contain a factory bootloader (BSL) that speaks a
packet protocol over UART, USB-CDC or hardware USB-HID. The BSL can erase
and program code flash/EEPROM, configure fuse-like device options, report
the factory RC calibration, and update the RC trim. stcgal implements the
protocols used by the STC89/90/10/11/12/15/8/32 families, including the
complete STC8/AI8 and STC32/AI32/STC8051U/AI8051U families as described by
official `STC-ISP v6.96S`.

Features
--------

* Support for STC 89/90/10/11/12/15/8/32 and AI8/AI32/AI8051U/STC8051U
  series
* UART, USB-CDC (`usb15`), and hardware USB-HID ISP (`usb8` for the
  built-in `STC USB Writer`, VID:PID `34bf:1001`)
* Full STC8/STC32 model database and option descriptor tables extracted
  from `STC-ISP v6.96S`
* Display part information, factory clock, BSL version, UID and options
* Program code flash and EEPROM from BIN or Intel HEX images, including
  MCS-251 linear-addressed STC32 HEX files
* Set device options with `-o`, including modern USB/SWD-ICE, EEPROM
  partition, WTST, CPU mode and user-system-area options
* Calibrate/trim the internal RC oscillator on STC15/STC8/STC32, or select
  the factory preset trim table on USB-HID parts
* Automatic protocol detection over UART
* Automatic power cycling through DTR/RTS or a custom shell command

Quickstart
----------

Install stcgal (root/administrator privileges may be required):

```sh
pip3 install stcgal
# Optional: USB-HID support with hidapi (recommended)
pip3 install "stcgal[usb]"
```

Show command-line help:

```sh
stcgal -h
```

Identify a connected MCU over UART:

```sh
stcgal -p /dev/ttyUSB0
```

Program a firmware image:

```sh
stcgal -p /dev/ttyUSB0 firmware.hex
```

Program an STC8/STC32 device through its hardware USB-HID bootloader:

```sh
stcgal -P usb8 firmware.hex
```

Set options or trim the IRC while programming:

```sh
stcgal -p /dev/ttyUSB0 -t 24000 \
  -o usb_isp_enabled=false \
  -o program_eeprom_split=65024 firmware.hex
```

Documentation
-------------

* [Installation](doc/INSTALL.md)
* [Usage guide](doc/USAGE.md)
* [Frequently asked questions](doc/FAQ.md)
* [Supported MCU models](doc/MODELS.md)
* [Reverse-engineering index](doc/reverse-engineering/README.md)
  * [STC8/STC32 family protocol and options](doc/reverse-engineering/stc8-stc32-family.md)
  * [STC8/STC32 USB-HID protocol](doc/reverse-engineering/stc8-usb-hid-protocol.md)
  * [STC8H8K64U options case study](doc/reverse-engineering/stc8h8k64u-options.md)
* [中文文档](README-zh_CN.md)

Development and tests
---------------------

Run from a checkout without installing:

```sh
./stcgal.py -h
```

Run the test suite (PyYAML is required):

```sh
pip3 install PyYAML
python3 -m unittest discover -s tests
```

The test suite contains scripted protocol traces and wire-format tests for
the STC8/STC32 UART and USB-HID paths. No physical MCU is required.

License
-------

stcgal is published under the MIT license.
