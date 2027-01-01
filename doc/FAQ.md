Frequently Asked Questions
==========================

### Is it possible to read code (or EEPROM) memory out of a chip?

By design, STC bootloader protocols do not allow reading back code flash.
STC considers this a security feature; there is no known workaround. On
some STC MCUs code flash can be erased without erasing EEPROM, which can
be used by a program running on the MCU to dump EEPROM, but stcgal has no
native command for this.

### Which serial interfaces have been tested?

stcgal works with common 16550-compatible UARTs and USB-UART adapters
such as FT232, CH340/CH341, PL2303 and CP2102. Raspberry Pi Mini UART is
known not to work because it lacks parity support; enable the PL011 UART
instead. Accurate baud timing and parity support are required.

### `module 'serial' has no attribute 'PARITY_NONE'`

There is a module name conflict between the PyPI package `serial` and
`pyserial`. Uninstall `serial` and reinstall `pyserial`:

```sh
pip3 uninstall serial
pip3 install --force-reinstall pyserial
```

### stcgal is stuck at "Waiting for MCU"

* Check wiring (RX/TX cross-connected, GND, VCC) and supply voltage.
  Without `-a`/`-r`, apply power only after stcgal starts, because the BSL
  runs on power-on reset.
* Avoid parasitic powering through I/O pins; use the MOSFET circuit below
  or series resistors on RX/TX.
* Try forcing a protocol with `-P` if autodetection fails.
* Try lowering the handshake baud rate with `-l 1200`, especially with
  low-quality USB-UART adapters.

### How can I avoid parasitic powering?

* Connect a resistor (< 1 kΩ) from MCU VCC to GND to bleed injected
  current, or put series resistors (~1 kΩ) on RX/TX.
* Better: switch GND instead of VCC with an N-channel MOSFET driven by DTR
  (the author's recommended autoreset circuit):

```
VCC --o      o-- MCU GND
      |      |
     .-.     |
     | | 1k  |
     | |     |
     '_'     |
      |      |
      |   ||-+
DTR --o --||<- BS170/BSS138
          ||-| (N-CH MOSFET)
             |
GND ---------o
```

The pull-up keeps the MCU powered when DTR floats; DTR asserted pulls GND
low for the off phase.

### RC frequency trimming fails

The `-t` value is in kHz (for example `-t 24000`). For UART dynamic
calibration the handshake baud rate is the timing reference, so an
inaccurate USB-UART adapter can break a trim that otherwise works. Try
another adapter or lower handshake baud. On USB-HID (`usb8`) there is no
dynamic calibration: `-t` must match a frequency reachable from the
model's official preset trim table; omit `-t` to keep the current
frequency/trim.

### Baud-rate switching or programming fails

High transfer baud rates can fail with long cables or poor USB-UART
timing. Lower `-b` (for example `-b 19200`) and/or `-l 1200`. The default
transfer rate is 115200; older MCUs often need `-b 19200`.

### USB-HID (`usb8`) device is not found or cannot be opened

* Confirm the device enumerates as `STC USB-ISP` / `STC USB Writer`,
  VID:PID `34bf:1001`, using `lsusb` on Linux.
* Enter the bootloader by reconnecting USB with P3.2 held low, or follow
  the board's BOOT procedure.
* On Linux install the udev rules from [USAGE](USAGE.md#usb-support) or
  run as root.
* For better reliability install `hidapi` (`pip3 install "stcgal[hid]"` or
  `"stcgal[usb]"`); pyusb is used automatically as a fallback otherwise.
* `-P usb8` is required; UART autodetection does not probe USB-HID.

### Why does USB-HID reject my `-t` frequency?

Hardware USB-ISP bootloaders cannot run dynamic RC calibration. STC-ISP
uses fixed factory trim tables T1..T5 selected by model flags, with an
integer divider applied to a base frequency. For example STC8H8K64U
supports 24 MHz, 12 MHz and 40 MHz through that table. Omit `-t` to keep
the bootloader-reported frequency and trim, or choose a supported preset
frequency.

### Can stcgal program user keys/passwords?

No. The optional `0x07` user-key packet is not implemented. Existing
password-protection status bits are preserved when writing options, but a
new key cannot be set.

### Why is my STC32 Intel HEX file rejected or placed at the wrong address?

STC32/MCS-251 HEX files use type 04 linear addresses near the top of the
24-bit space. stcgal maps them using
`flash_base = 0x1000000 - total_flash` (for example STC32G12K128 ->
`0xFE0000`, STC32G144K246 -> `0xFC2800`). A 64 KiB STC32 HEX without type
04 records is accepted as offset zero.

### How can I use the autoreset feature?

Use `-a` (DTR by default; `-A rts`, `dtr_inverted` or `rts_inverted` are
also available) or `-a -r "command"`. DTR is asserted for about 500 ms at
startup. External circuitry must actually cycle power/reset; the MOSFET
circuit above is recommended.
