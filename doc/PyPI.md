stcgal - STC MCU ISP flash tool
===============================

stcgal is a portable command-line in-system programming (ISP) tool for
STC MCU 8051/MCS-251 compatible microcontrollers. It is an open-source
replacement for STC's Windows `STC-ISP` programming GUI, suitable for
interactive use and automation.

Features:

* STC 89/90/10/11/12/15/8/32 and AI8/AI32/AI8051U/STC8051U families
* UART ISP with automatic protocol detection, USB-CDC (`usb15`), and
  hardware USB-HID ISP (`usb8`, STC USB Writer VID:PID `34bf:1001`)
* Full STC8/STC32 model and option metadata from STC-ISP v6.96S
* BIN and Intel HEX programming, including MCS-251 linear-addressed
  STC32 HEX images, code Flash and EEPROM
* Device option read/write (`-o`), RC frequency calibration (`-t`), UID
  readout, DTR/RTS or command-based auto power cycling
* USB-HID via hidapi (recommended, `stcgal[hid]` / `stcgal[usb]`) or
  pyusb fallback

Quick start:

```sh
pip3 install stcgal
stcgal -p /dev/ttyUSB0 firmware.hex
stcgal -P usb8 firmware.hex
```

See the project documentation for installation, usage, supported models,
FAQ and reverse-engineering notes.

[Project page](https://github.com/grigorig/stcgal)
