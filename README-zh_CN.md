stcgal - STC MCU ISP 下载工具
===============================

stcgal 是面向 [STC MCU Ltd](https://www.stcmcudata.com/) 8051/MCS-251
兼容单片机的命令行在系统编程（ISP）工具，可作为 STC 官方 Windows
`STC-ISP` 图形界面的轻量、可脚本化替代品。

STC 单片机内置工厂引导程序（BSL），通过 UART、USB-CDC 或硬件 USB-HID
使用特定的数据包协议。BSL 可以擦除和烧写代码 Flash/EEPROM、配置熔丝类
硬件选项、读取工厂 RC 校准值以及更新 RC 微调值。stcgal 实现了
STC89/90/10/11/12/15/8/32 系列使用的协议，并按官方 `STC-ISP v6.96S`
补齐了完整的 STC8/AI8 与 STC32/AI32/STC8051U/AI8051U 系列支持。

功能特性
--------

* 支持 STC 89/90/10/11/12/15/8/32 以及 AI8/AI32/AI8051U/STC8051U 系列
* 支持 UART、USB-CDC（`usb15`）以及内置 `STC USB Writer`
  （VID:PID `34bf:1001`）的硬件 USB-HID ISP（`usb8`）
* 从 `STC-ISP v6.96S` 提取的完整 STC8/STC32 型号数据库和选项描述符表
* 显示芯片信息、工厂时钟频率、BSL 版本、UID 和当前硬件选项
* 支持 BIN 和 Intel HEX 镜像烧写代码 Flash/EEPROM，包括 MCS-251
  线性地址格式的 STC32 HEX
* 通过 `-o` 设置硬件选项，涵盖现代 USB/SWD-ICE、EEPROM 分区、WTST、
  CPU 模式、用户系统区等选项
* STC15/STC8/STC32 支持动态校准/微调内部 RC 振荡器；USB-HID 型号按
  官方预置 trim 表选择频率
* UART 协议自动检测
* 通过 DTR/RTS 或自定义 shell 命令自动断电重启

快速开始
--------

安装 stcgal（可能需要 root/管理员权限）：

```sh
pip3 install stcgal
# 可选：安装 hidapi 以获得推荐的 USB-HID 支持
pip3 install "stcgal[usb]"
```

查看命令行帮助：

```sh
stcgal -h
```

通过 UART 识别芯片：

```sh
stcgal -p /dev/ttyUSB0
```

烧写固件：

```sh
stcgal -p /dev/ttyUSB0 firmware.hex
```

通过 STC8/STC32 硬件 USB-HID 引导程序烧写：

```sh
stcgal -P usb8 firmware.hex
```

烧写时设置选项或校准 IRC：

```sh
stcgal -p /dev/ttyUSB0 -t 24000 \
  -o usb_isp_enabled=false \
  -o program_eeprom_split=65024 firmware.hex
```

文档
----

* [安装说明](doc/zh_CN/INSTALL.md)
* [使用指南](doc/zh_CN/USAGE.md)
* [常见问题](doc/zh_CN/FAQ.md)
* [支持的 MCU 型号](doc/zh_CN/MODELS.md)
* [逆向分析文档索引](doc/reverse-engineering/README.md)
  * [STC8/STC32 系列协议与配置字](doc/reverse-engineering/stc8-stc32-family.md)
  * [STC8/STC32 USB-HID 协议](doc/reverse-engineering/stc8-usb-hid-protocol.md)
  * [STC8H8K64U 选项逆向案例](doc/reverse-engineering/stc8h8k64u-options.md)

开发与测试
----------

无需安装即可直接运行仓库内的脚本：

```sh
./stcgal.py -h
```

运行测试（需要 PyYAML）：

```sh
pip3 install PyYAML
python3 -m unittest discover -s tests
```

测试套件包含协议轨迹模拟和 STC8/STC32 UART、USB-HID 线格式测试，
不需要实体 MCU。

许可证
------

stcgal 以 MIT 许可证发布。
