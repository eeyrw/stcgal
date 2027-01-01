Usage
=====

Run stcgal with `-h` to list all options:

```
usage: stcgal [-h] [-a] [-A {dtr,rts,dtr_inverted,rts_inverted}]
              [-r RESETCMD]
              [-P {stc89,stc89a,stc12a,stc12b,stc12,stc15a,stc15,stc8,stc8d,stc8g,usb15,usb8,auto}]
              [-p PORT] [-b BAUD] [-l HANDSHAKE] [-o OPTION] [-t TRIM] [-D]
              [-V]
              [-e | code_image] [eeprom_image]

stcgal 1.10 - an STC MCU ISP flash tool
(C) 2014-2018 Grigori Goronzy and others
https://github.com/grigorig/stcgal

positional arguments:
  code_image            code segment file to flash (BIN/HEX)
  eeprom_image          eeprom segment file to flash (BIN/HEX)

options:
  -h, --help            show this help message and exit
  -e, --erase           only erase flash memory
  -a, --autoreset       cycle power automatically by asserting DTR
  -A, --resetpin {dtr,rts,dtr_inverted,rts_inverted}
                        pin to hold down when using --autoreset (default: DTR)
  -r, --resetcmd RESETCMD
                        shell command for board power-cycling (instead of DTR
                        assertion)
  -P, --protocol {stc89,stc89a,stc12a,stc12b,stc12,stc15a,stc15,stc8,stc8d,stc8g,usb15,usb8,auto}
                        protocol version (default: auto)
  -p, --port PORT       serial port device
  -b, --baud BAUD       transfer baud rate (default: 115200)
  -l, --handshake HANDSHAKE
                        handshake baud rate (default: 2400)
  -o, --option OPTION   set option (can be used multiple times, see
                        documentation)
  -t, --trim TRIM       RC oscillator frequency in kHz (STC15+ series only)
  -D, --debug           enable debug output
  -V, --version         print version info and exit
```

Serial port selection
---------------------

Use `-p` to select the serial port, for example `-p /dev/ttyUSB0` on
Linux or `-p COM3` on Windows. The default is `/dev/ttyUSB0`.

The transfer baud rate defaults to 115200 baud and is supported by STC15
and newer families, and by STC12C5A56S2 and similar parts. For older MCUs
or unreliable USB-UART adapters use a lower rate such as `-b 19200`.
The handshake baud rate is 2400 baud by default; `-l 1200` can help with
some USB-UART chips that have poor timing compatibility.

Protocol selection
------------------

STC MCUs use several related but incompatible BSL protocol variants.
`-P` selects the protocol; over UART the default `auto` performs protocol
autodetection after reading the status packet.

| Protocol | Target families / notes |
|---|---|
| `auto` | Automatic UART protocol detection (default). Not used for USB. |
| `stc89` | STC89/90 series |
| `stc89a` | STC89/90 series with BSL 7.2.5C |
| `stc12a` | STC12x052 and similar parts |
| `stc12b` | STC12x52, STC12x56 and similar parts |
| `stc12` | Most STC10/11/12 series |
| `stc15a` | STC15x104E and STC15x204E(A) series |
| `stc15` | Most STC15 series (UART) |
| `stc8` | STC8A/STC8F (classic STC8 option layout and calibration) |
| `stc8d` | STC8A8K64D4, STC8C/STC8H (non-1K), AI8C/H/A/S, STC32/AI32, STC8051U/AI8051U |
| `stc8g` | STC8G, STC8H1Kxx(T), AI8G, AI8H1Kxx(T) |
| `usb15` | USB-CDC/BSL mode on STC15W4 series |
| `usb8` | Hardware USB-HID ISP on STC8/STC32 (STC USB Writer, VID:PID `34bf:1001`) |

`stc8`, `stc8d` and `stc8g` implement the STC8/STC32 family protocol from
`STC-ISP v6.96S`: descriptor-driven hardware options, BSL-dependent RC
calibration, category-specific erase/program commands, and STC32 linear
addressing for MCS-251 Intel HEX images. See
[`reverse-engineering/stc8-stc32-family.md`](reverse-engineering/stc8-stc32-family.md)
for the detailed wire format.

Getting MCU information
-----------------------

Run stcgal without a code image to dump information about the target.

```
$ stcgal -P stc15
Waiting for MCU, please cycle power: done
Target model:
  Name: IAP15F2K61S2
  Magic: F449
  Code flash: 61.0 KB
  EEPROM flash: 0.0 KB
Target frequency: 10.046 MHz
Target BSL version: 7.1S
Target wakeup frequency: 34.771 KHz
Target options:
  reset_pin_enabled=False
  clock_source=internal
  clock_gain=high
  watchdog_por_enabled=False
  watchdog_stop_idle=True
  watchdog_prescale=256
  low_voltage_reset=True
  low_voltage_threshold=3
  eeprom_lvd_inhibit=True
  eeprom_erase_enabled=False
  bsl_pindetect_enabled=False
  por_reset_delay=long
  rstout_por_state=high
  uart2_passthrough=False
  uart2_pin_mode=normal
Disconnected!
```

The exact list of reported options depends on the MCU family and its
STC-ISP option descriptor table. If identification fails, see the
[FAQ](FAQ.md).

Programming flash and EEPROM
----------------------------

stcgal accepts raw binary (`.bin`) and Intel HEX (`.hex`, `.ihx`, `.ihex`)
files. Intel HEX is detected from the extension.

```sh
# Program code flash
stcgal -p /dev/ttyUSB0 firmware.hex

# Program code flash and EEPROM
stcgal -p /dev/ttyUSB0 firmware.hex eeprom.bin

# Erase only, without programming or options
stcgal -p /dev/ttyUSB0 -e
```

Code images are padded to a 512-byte boundary with `0xff` before
programming. For STC32/MCS-251 devices, Intel HEX type 04/02 extended
address records are mapped from the top of the 24-bit address space to
the model's flash window (`flash_base = 0x1000000 - total_flash`). For
example an STC32G12K128 uses `0xFE0000..0xFFFFFF`, and STC32G144K246 uses
`0xFC2800..0xFFFFFF`. A 64 KiB STC32 HEX without type 04 records is also
accepted and treated as offset zero.

Over UART, STC8/STC32 parts use 64-byte program blocks, skip all-`0xff`
blocks when supported by the BSL, and send the official command bit/header
variants for categories such as STC32G12K128 and STC32G144K246. Hardware
USB-HID (`usb8`) uses 128-byte blocks instead.

Device options
--------------

Options are read from the status packet and printed after connecting. Use
one or more `-o key=value` flags to modify them. Options are stored while
programming; they are not written by erase-only (`-e`) runs.

```sh
stcgal -p /dev/ttyUSB0 \
  -o reset_pin_enabled=true \
  -o program_eeprom_split=65024 \
  -o usb_isp_enabled=false firmware.bin
```

Not all parts expose all options; the actual set is generated from the
official STC-ISP option descriptor table for the detected model.

| Option key | Values | Models / protocol | Description |
|---|---|---|---|
| `cpu_6t_enabled` | `true`/`false` | STC89 only | 6T fast mode |
| `bsl_pindetect_enabled` | `true`/`false` | All | BSL only enabled when P3.2/P3.3 (or model-specific pins) are low |
| `eeprom_erase_enabled` | `true`/`false` | All | Erase EEPROM on next programming cycle |
| `clock_gain` | `low`/`high` | All with XTAL pins | External crystal oscillator gain |
| `ale_enabled` | `true`/`false` | STC89 only | ALE pin enabled (otherwise GPIO) |
| `xram_enabled` | `true`/`false` | STC89 only | Use internal XRAM |
| `watchdog_por_enabled` | `true`/`false` | All | Enable watchdog after power-on reset |
| `low_voltage_reset` | `low`/`high` | STC12A/STC12 | Low-voltage reset level (older parts) |
| `low_voltage_reset` | `true`/`false` | STC12/STC15A/STC8/STC32 | Enable low-voltage reset/brownout |
| `clock_source` | `internal`/`external` | STC12A+ with XTAL | Use internal RC or external crystal clock |
| `watchdog_stop_idle` | `true`/`false` | STC12A+ | Stop watchdog in IDLE mode |
| `watchdog_prescale` | `2,4,8,...,256` | STC12A+ | Watchdog timer prescaler (power of two) |
| `reset_pin_enabled` | `true`/`false` | STC12+ | RESET pin enabled (otherwise GPIO) |
| `oscillator_stable_delay` | `4096,...,32768` | STC11F only | Crystal stabilization delay in clocks |
| `por_reset_delay` | `short`/`long` | STC12+ | Power-on reset delay |
| `low_voltage_threshold` | `0`...`3` (modern), `0`...`7` (STC15A) | STC15A+/STC8/STC32 | LVD threshold; on STC8/STC32 0=2.0 V, 1=2.4 V, 2=2.7 V, 3=3.0 V |
| `eeprom_lvd_inhibit` | `true`/`false` | STC15A+ | Ignore EEPROM writes at low voltage |
| `rstout_por_state` | `low`/`high` | STC15+ | RSTOUT/RSTSV state after power-on reset |
| `uart1_remap` | `true`/`false` | STC8/some STC32 | Remap UART1 from P3.0/P3.1 to P3.6/P3.7 |
| `uart2_passthrough` | `true`/`false` | STC15+ | Pass through UART1 to UART2 pins |
| `uart2_pin_mode` | `push-pull`/`normal` | STC15+ | UART2 TX output mode |
| `cpu_core_voltage` | `low`/`mid`/`high` | STC15W+ | CPU core voltage selection |
| `epwm_open_drain` | `true`/`false` | STC8 | EPWM pins open-drain after reset |
| `program_eeprom_split` | bytes | STC8/STC32 | Code-area size; unit depends on model (256 B / 1 KiB / 2 KiB) |
| `usb_isp_enabled` | `true`/`false` | STC8/STC32 with USB | Enable USB-ISP mode for next download |
| `usb_ice_enabled` | `true`/`false` | STC8H/STC32 with USB-ICE | Use USB port for ICE instead of COM port |
| `usb_auto_calibration` | `true`/`false` | STC8H/STC32 with USB | Enable USB auto calibration |
| `com_ice_port` | `0`...`3` | STC8H/STC32 with COM-ICE | COM-ICE port selection |
| `swd_ice_enabled` | `true`/`false` | STC32 with SWD-ICE | Use SWD port for ICE |
| `swd_ice_port` | `0`...`3` | STC32 with SWD-ICE | SWD-ICE port selection |
| `eeprom_disabled` | `true`/`false` | STC32/STC8A-D4 and similar | Disable EEPROM function |
| `cpu_mode` | `8-bit`/`32-bit` | STC8051U/AI8051U/STC32G144 | CPU instruction mode |
| `wtst_initial_value` | `0`...`255` | STC32F | WTST initial value (`0` = automatic by frequency) |
| `user_system_program_enabled` | `true`/`false` | STC8051U/STC32G144 | Enable user system program area |
| `user_system_program_size` | `0`...`255` | STC8051U/STC32G144 | User system area size field |
| `p54_switch_enabled` | `true`/`false` | STC8H2KxxU/AI8H2KxxU | Switch P5.4 pin to P1.2 |
| `p10_p11_swap_enabled` | `true`/`false` | STC8H2KxxU/AI8H2KxxU | Swap P1.0 and P1.1 pins |
| `usb_isp_clock_source` | `0`...`3` | Models exposing the USB-ISP clock option | USB-ISP clock source selection |

Notes:

* `program_eeprom_split` is the code-area size in bytes. For STC8H8K64U
  (64 KiB total), `65024` leaves 512 bytes for EEPROM. For STC32G12K128
  (128 KiB total), the option unit is 1 KiB; for STC32G144K246 it is
  2 KiB. stcgal converts the byte value to the model's native field.
* Option values are verified through the official descriptor table rather
  than hard-coded per model. Unknown keys or out-of-range values abort
  before programming.
* User key/password packets (`0x07`) are not implemented. Existing
  password-protection status bits are preserved but no new key can be
  set.

Frequency trimming and calibration
----------------------------------

If the internal RC oscillator is used, stcgal can calibrate it to a target
frequency. Use `-t` with the target frequency in kHz:

```sh
stcgal -p /dev/ttyUSB0 -t 24000 firmware.hex
```

For STC15 and UART STC8/STC32 parts the calibration algorithm is selected
from the model category and BSL version, matching STC-ISP v6.96S:

* STC8A/STC8F: `FUN_0043ed40` two-range coarse + 3×4 trim refinement.
* STC8/STC32 with BSL < 7.4: `FUN_0043f210` compact flow.
* STC8/STC32 with BSL >= 7.4: `FUN_0043f730` modern flow, including the
  official integer range-gap condition and category-specific quirks
  (STC32F prefix `0x10`, STC32G144K246 doubled counters and range `0x20`,
  STC8H2K16T doubled counters).

If trimming fails, stcgal aborts. Dynamic trimming uses the UART
handshake baud rate as the timing reference, so an inaccurate USB-UART
adapter can cause calibration errors.

### USB-HID preset trim

Hardware USB-HID (`-P usb8`) has no dynamic calibration command. The
official tool selects a preset trim from tables T1..T5 keyed by model
flags. Without `-t`, stcgal keeps the frequency and trim currently
reported by the bootloader. With `-t`, the requested frequency must be
reachable from the model's preset table through an integer divider, for
example 24 MHz, 12 MHz or 40 MHz on STC8H8K64U. Unsupported frequencies are
rejected before programming starts.

Automatic power-cycling
-----------------------

STC MCUs require a power-on reset to enter the bootloader. stcgal can
assert DTR (or RTS with `-A`) for about 500 ms when `-a` is used. This
requires external circuitry to actually switch power or drive the reset
circuit. The MOSFET low-side power switch circuit from the [FAQ](FAQ.md)
is recommended to avoid parasitic powering through I/O pins.

As an alternative, `-a -r COMMAND` runs a custom shell command to cycle
power or reset the board:

```sh
stcgal -p /dev/ttyUSB0 -a -r "echo 1 > /sys/class/gpio/gpio666/value"
stcgal -p /dev/ttyUSB0 -a -r "./powercycle.sh"
```

USB support
-----------

### STC15W4 USB-CDC (`usb15`)

STC15W4 series have an optional USB-based BSL. Select `usb15` with `-P`.
This mode is experimental; `-p` and baud-rate flags are ignored, and RC
frequency trimming is not supported.

### STC8/STC32 hardware USB-HID (`usb8`)

STC8/STC32 parts with the factory hardware USB bootloader enumerate as
`STC USB-ISP` / `STC USB Writer` with VID:PID `34bf:1001`. Select `usb8`:

```sh
stcgal -P usb8 firmware.hex
```

`-p`, `-b` and `-l` are ignored for USB-HID. No UART baud-rate switching
or dynamic RC calibration is performed; the protocol uses 64-byte HID
reports carrying standard `46 b9 6a/68` STC frames, and 128-byte program
blocks.

Transport selection:

* `hidapi` (`import hid`; cython-hidapi or pyhidapi) is preferred. Install
  it with `pip3 install "stcgal[hid]"` or `"stcgal[usb]"`.
* If `hidapi` is unavailable, stcgal falls back to `pyusb` interrupt
  endpoint transfers (`pip3 install "stcgal[usb]"`).

On Linux grant access to the device:

```sh
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="34bf", ATTR{idProduct}=="1001", MODE="666"' | sudo tee /etc/udev/rules.d/99-STC-ISP.rules
echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="34bf", ATTRS{idProduct}=="1001", MODE="666"' | sudo tee -a /etc/udev/rules.d/99-STC-ISP.rules
sudo udevadm control --reload-rules
```

To enter the factory USB bootloader, reconnect USB with P3.2 held low (or
follow the board's BOOT procedure). Standard `46 b9` frames are used for
status, handshake, erase, program and options. stcgal does not implement
the optional user-key (`0x07`) packet or the special `0x26/0x06` tool-mode
data blocks. See
[`reverse-engineering/stc8-usb-hid-protocol.md`](reverse-engineering/stc8-usb-hid-protocol.md)
for protocol details.

Debugging and exit status
-------------------------

Use `-D` to dump raw packets. Protocol errors, I/O errors and option errors
return exit status 1; interrupting with Ctrl-C returns 2; success returns
0.
