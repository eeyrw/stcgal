stcgal - STC MCU ISP 下载工具
=============================

stcgal 是面向 STC 8051/MCS-251 兼容单片机的轻量命令行在系统编程（ISP）
工具，可作为 STC 官方 Windows `STC-ISP` 图形界面的开源替代品，适合
交互使用和自动化脚本。

功能：

* 支持 STC 89/90/10/11/12/15/8/32 以及 AI8/AI32/AI8051U/STC8051U 系列
* 支持 UART（自动协议检测）、USB-CDC（`usb15`）和硬件 USB-HID ISP
  （`usb8`，STC USB Writer，VID:PID `34bf:1001`）
* 来自 STC-ISP v6.96S 的完整 STC8/STC32 型号与选项元数据
* 支持 BIN 和 Intel HEX 烧写代码 Flash/EEPROM，包括 MCS-251 线性
  地址格式的 STC32 HEX
* 读取/写入硬件选项（`-o`）、校准 RC 频率（`-t`）、读取 UID，支持
  DTR/RTS 或自定义命令自动断电复位
* USB-HID 优先使用 hidapi（`stcgal[hid]` / `stcgal[usb]`），同时支持
  pyusb 回退

快速开始：

```sh
pip3 install stcgal
stcgal -p /dev/ttyUSB0 firmware.hex
stcgal -P usb8 firmware.hex
```

安装、使用、支持型号、常见问题和逆向分析文档请参考项目仓库文档。

[项目主页](https://github.com/grigorig/stcgal)
