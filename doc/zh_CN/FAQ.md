常见问题
========

### 能否从芯片中读回代码（或 EEPROM）？

STC 引导程序协议按设计不提供读回代码 Flash 的功能，这是 STC 的安全
特性，目前没有已知绕过方法。部分型号可以在不擦除 EEPROM 的情况下擦除
代码 Flash，因此可以借助芯片内程序导出 EEPROM，但 stcgal 本身没有该
命令。

### 哪些串口/转换芯片经过测试？

stcgal 适用于常见 16550 兼容 UART 以及 FT232、CH340/CH341、PL2303、
CP2102 等 USB 转串口芯片。树莓派 Mini UART 不支持奇偶校验，已知无法
使用，请改用 PL011 UART。协议对波特率时序和奇偶校验要求较高。

### 启动报错 `module 'serial' has no attribute 'PARITY_NONE'`

这是 PyPI 包 `serial` 与 `pyserial` 重名冲突。卸载 `serial` 并重新安装
`pyserial`：

```sh
pip3 uninstall serial
pip3 install --force-reinstall pyserial
```

### 一直停留在 “Waiting for MCU”

* 检查接线（RX/TX 交叉、GND、VCC）和供电电压。未使用 `-a`/`-r` 时，
  应在运行 stcgal 后再上电，因为引导程序只在上电复位时启动。
* 避免 I/O 引脚寄生供电，可使用下方 MOSFET 电路或在 RX/TX 上串联电阻。
* 自动检测失败时可尝试用 `-P` 显式指定协议。
* USB 转串口兼容性差时尝试 `-l 1200` 降低握手波特率。

### 如何避免 I/O 引脚寄生供电？

* 在 MCU VCC 与 GND 之间并联较小电阻（<1 kΩ）泄放电流，或在 RX/TX
  上串联约 1 kΩ 电阻。
* 更好的方式是切换 GND 而不是 VCC，使用 DTR 驱动 N 沟道 MOSFET（推荐
  自动复位电路）：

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
          ||-| (N-MOSFET)
             |
GND ---------o
```

上拉电阻保证 DTR 悬空时 MCU 通电；DTR 有效时将 GND 拉低断电。

### RC 频率校准失败

`-t` 的单位是 kHz（例如 `-t 24000`）。UART 动态校准以握手波特率为
基准，USB 转串口时钟不准会导致校准失败；可尝试更换串口芯片或降低
握手波特率。硬件 USB-HID（`usb8`）不支持动态校准：`-t` 必须是该型号
官方预置 trim 表能够整数分频得到的频率；省略 `-t` 会保留当前频率和
trim。

### 切换波特率或烧写失败

线缆较长或 USB 转串口时序较差时，高波特率可能失败。可降低传输波特率
（如 `-b 19200`）和/或握手波特率（`-l 1200`）。默认传输波特率为
115200，老型号通常需要 `-b 19200`。

### USB-HID（`usb8`）找不到设备或打不开

* 确认设备枚举为 `STC USB-ISP` / `STC USB Writer`，VID:PID 为
  `34bf:1001`（Linux 可用 `lsusb` 查看）。
* 按住 P3.2 拉低后重新接入 USB 进入引导模式，或按开发板 BOOT 方法操作。
* Linux 下按[使用指南](USAGE.md)配置 udev 规则，或以 root 运行。
* 建议安装 `hidapi`（`pip3 install "stcgal[hid]"` 或 `"stcgal[usb]"`），
  未安装时会自动回退到 pyusb。
* 必须显式指定 `-P usb8`，UART 自动检测不会探测 USB-HID。

### 为什么 USB-HID 拒绝 `-t` 指定的频率？

硬件 USB-ISP 引导程序不能进行动态 RC 校准。STC-ISP 使用按型号 flags
选择的固定预置表 T1..T5，对基准频率做整数分频。例如 STC8H8K64U 可
选择 24 MHz、12 MHz、40 MHz 等。可省略 `-t` 保留引导程序当前报告的
频率和 trim，或选择预置表支持的频率。

### stcgal 支持用户密钥/口令吗？

不支持。尚未实现可选的 `0x07` 用户密钥包。写选项时会保留状态包中已有
的口令保护标志位，但不能设置新密钥。

### 为什么 STC32 Intel HEX 地址不对或被拒绝？

STC32/MCS-251 HEX 使用靠近 24 位地址空间顶部的 type 04 线性地址。
stcgal 按 `flash_base = 0x1000000 - total_flash` 映射（例如
STC32G12K128 -> `0xFE0000`，STC32G144K246 -> `0xFC2800`）；不带 type 04
的 64 KiB STC32 HEX 按偏移 0 处理。

### 如何使用自动复位？

使用 `-a`（默认 DTR，也可用 `-A rts|dtr_inverted|rts_inverted`），或
`-a -r "命令"`。启动时 DTR 有效约 500 ms，需要外部电路实际断电/复位；
推荐使用上方 MOSFET 电路。
