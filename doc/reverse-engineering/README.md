逆向分析文档索引
================

本目录记录 stcgal 所实现协议和配置字的逆向分析资料。早期文档主要是
按型号抓包整理，较新的 STC8/STC32 系列文档基于官方
`STC-ISP-v6.96S.exe` 反编译整理。

STC8 / STC32 / USB-HID（推荐先读）
----------------------------------

* [`stc8-stc32-family.md`](stc8-stc32-family.md)
  STC8/AI8、STC32/AI32、STC8051U/AI8051U 全系列：型号表、flags、
  选项描述符与 40/41 字节 payload、Group A/B/C 状态布局、三套校准
  流程、握手/波特率切换/擦除/烧写、MCS-251 Intel HEX 线性地址映射
  以及实现/测试/限制。
* [`stc8-usb-hid-protocol.md`](stc8-usb-hid-protocol.md)
  内置硬件 USB-HID ISP（`STC USB Writer`，VID:PID `34bf:1001`，
  `-P usb8`）：64 字节 HID 报告分片、`46 b9 6a/68` 帧、状态包选项
  字节重排、预置 trim 表 T1..T5、握手/擦除/烧写/选项/退出流程，以及与
  USB-CDC 复合 HID/`usbscan` 路径的区别。
* [`stc8h8k64u-options.md`](stc8h8k64u-options.md)
  STC8H8K64U 单型号案例：描述符表逐项语义、选项 payload 逐字节核对、
  状态包回读、校准/擦除/烧写/切换波特率要点及旧 stcgal 差异。

早期系列抓包与协议整理
----------------------

* STC89/90：`stc89-protocol.txt`、`stc89-options.txt`、
  `stc89c52rc.txt`、`stc89a-c52rc.txt`
* STC10/11/12：`stc12-protocol.txt`、`stc12-options.txt`、
  `stc12a-protocol.txt`、`stc12a-options.txt`、`stc11f08xe.txt`、
  `stc12c2052ad.txt`、`stc12c5a60s2.txt`
* STC15：`stc15-protocol.txt`、`stc15-options.txt`、
  `stc15a-protocol.txt`、`stc15a-options.txt`、`stc15-usb-protocol.txt`、
  `usb15-protocol.txt`、`iap15f2k61s2.txt`、`stc15l104w.txt`、
  `stc15w4.txt`、`stc15w4k56s4.txt`
* 旧 STC8：`stc8-protocol.txt`、`stc8-options.txt`、`stc8-new.txt`
* 通用/表格：`stc-mcu.txt`、`mcudb_flags.txt`、`untrimmed.txt`、
  `mcu-flags-meaning.ods`、`mcu-models+flags.ods`、`dump-mcu.c`

说明
----

* 旧 `.txt` 抓包文档中的部分结论已被 `STC-ISP v6.96S` 行为修正；
  STC8/STC32 系列请以 `stc8-stc32-family.md` 和
  `stc8-usb-hid-protocol.md` 为准。
* `ghidra/` 目录包含本次分析使用的 headless 脚本。
