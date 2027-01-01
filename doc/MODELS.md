Supported MCU models
====================

stcgal implements the ISP protocols for the STC 89/90/10/11/12/15/8/32
families and the AI8/AI32/AI8051U/STC8051U aliases.

STC8 / STC32 family coverage
-----------------------------

The model database and option metadata in `stcgal/stc8meta.py` were
extracted from official `STC-ISP v6.96S` (`0x004fe410` model table, 387
records with unique magic values). The following families are supported by
the `stc8` / `stc8d` / `stc8g` profiles:

* STC8A, STC8F, STC8C, STC8G, STC8H, STC8S and AI8A/AI8C/AI8G/AI8H/AI8S
* STC32G, STC32F, STC32CL and AI32G/AI32F/AI32CL
* STC8051U-34K, AI8051U-34K and related aliases
* STC32G144K246 (`0xf8d1`, 251904-byte total flash)
* USB HID ISP (`-P usb8`) on STC8/STC32 models with the factory
  `STC USB Writer` bootloader (VID:PID `34bf:1001`), including
  STC8H8K64U, STC8H2K*U, STC32G12K128 and STC32G144K246

Option descriptor tables, status packet layouts, LVD/EEPROM/ICE/WTST/CPU
mode semantics, preset USB trim tables and MCS-251 Intel HEX flash
mapping are derived from the same official executable. See
[`reverse-engineering/stc8-stc32-family.md`](reverse-engineering/stc8-stc32-family.md).

Historically tested models
--------------------------

The following models have been tested with stcgal traces or hardware in
earlier stcgal releases. Compatibility reports, both positive and
negative, are welcome.

STC89/90 series

* STC89C52RC (BSL 4.3C/6.6C)
* STC89C54RD+ (BSL 4.3C)
* STC90C52RC (BSL 4.3C)
* STC90C58RD+ (BSL 4.3C)

STC10/11 series

* STC10F04XE (BSL 6.5J)
* STC11F02E (BSL 6.5K)
* STC11F08XE (BSL 6.5M)

STC12 series

* STC12C2052 (BSL 5.8D)
* STC12C2052AD (BSL 5.8D)
* STC12C5608AD (BSL 6.0G)
* STC12C5A16S2 (BSL 6.2I)
* STC12C5A60S2 (BSL 6.2I/7.1I)
* STC12C5204AD (BSL 6.6H)

STC15 series

* STC15F104E (BSL 6.7Q)
* STC15F204EA (BSL 6.7R)
* STC15L104W (BSL 7.1.4Q)
* STC15F104W (BSL 7.1.4Q/7.2.5Q)
* IAP15F2K61S2 (BSL 7.1.4S)
* STC15L2K16S2 (BSL 7.2.4S)
* IAP15L2K61S2 (BSL 7.2.5S)
* STC15W408AS (BSL 7.2.4T/7.2.5T)
* STC15W4K56S4 (BSL 7.3.4T/7.3.7T, UART and USB mode)

STC8 series

* STC8A8K64S4A12 (BSL 7.3.9U/7.3.12U)
* STC8F2K08S2 (BSL 7.3.10U)
* STC8A8K64D4 (BSL 7.4.2U)
* STC8G1K08A-8PIN (BSL 7.3.12U)
* STC8G1K08-20/16PIN (BSL 7.3.12U)
* STC8G1K17-20/16PIN (BSL 7.3.12U)
* STC8G2K64S4 (BSL 7.3.11U)
* STC8H1K08 (BSL 7.3.12U)
* STC8H1K17T (BSL 7.4.5U)
* STC8H3K64S2 (BSL 7.4.1U)
* STC8H3K64S4 (BSL 7.4.1U)
* STC8H4K64TL (BSL 7.4.3U)
* STC8H8K64U (BSL 7.4.4U, UART and USB HID mode)

STC32 series

* STC32G12K128-Beta (BSL 7.4.4U)

Notes
-----

* Newer STC8/STC32 support is verified with decompiled official logic and
  scripted wire-format tests; no physical hardware is required for the
  test suite.
* Some very small or older parts may require a lower transfer baud rate
  (`-b 19200`) or handshake baud rate (`-l 1200`).
* User key/password programming is not implemented for any family.
