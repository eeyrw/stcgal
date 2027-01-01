使用指南
========

运行 `stcgal -h` 可查看全部命令行参数：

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
```

常用参数：

* `-p PORT`：串口设备，Linux 例如 `/dev/ttyUSB0`，Windows 例如 `COM3`。
* `-b BAUD`：传输波特率，默认 115200。
* `-l HANDSHAKE`：握手波特率，默认 2400；部分 USB 转串口不稳定时可尝试 `-l 1200`。
* `-P PROTOCOL`：指定协议；UART 默认 `auto` 自动检测。
* `-o KEY=VALUE`：设置硬件选项，可重复使用。
* `-t TRIM`：目标 RC 频率，单位 kHz。
* `-e`：仅擦除。
* `-a`、`-A`、`-r`：自动断电/复位。
* `-D`：输出原始数据包调试信息。

串口选择
--------

默认端口为 `/dev/ttyUSB0`，使用 `-p` 修改。传输波特率默认 115200，
STC15 及更新系列、STC12C5A56S2 等支持该速率；更老型号或兼容性较差的
USB 转串口芯片建议使用 `-b 19200`。握手波特率默认 2400，若协议自动
检测或握手失败可尝试 `-l 1200`。

协议选择
--------

STC 不同系列使用多种相似但不兼容的 BSL 协议，`-P` 用于指定协议。
UART 默认 `auto`，读取状态包后自动判断；USB 模式需显式指定 `usb15`
或 `usb8`。

| 协议 | 适用系列 / 说明 |
|---|---|
| `auto` | UART 协议自动检测（默认，不能用于 USB） |
| `stc89` | STC89/90 系列 |
| `stc89a` | BSL 7.2.5C 的 STC89/90 系列 |
| `stc12a` | STC12x052 等型号 |
| `stc12b` | STC12x52、STC12x56 等型号 |
| `stc12` | 多数 STC10/11/12 系列 |
| `stc15a` | STC15x104E、STC15x204E(A) 系列 |
| `stc15` | 多数 STC15 系列（UART） |
| `stc8` | STC8A/STC8F（经典 STC8 选项布局与校准流程） |
| `stc8d` | STC8A8K64D4、STC8C/STC8H（非 1K）、AI8C/H/A/S、STC32/AI32、STC8051U/AI8051U |
| `stc8g` | STC8G、STC8H1Kxx(T)、AI8G、AI8H1Kxx(T) |
| `usb15` | STC15W4 系列的 USB-CDC/BSL 模式 |
| `usb8` | STC8/STC32 硬件 USB-HID ISP（STC USB Writer，VID:PID `34bf:1001`） |

`stc8`、`stc8d`、`stc8g` 的协议、选项描述符和校准流程均按官方
`STC-ISP v6.96S` 实现，包含完整的 STC8/AI8 与 STC32/AI32/STC8051U/
AI8051U 型号表、按 BSL 版本选择的校准算法，以及 STC32 MCS-251 Intel
HEX 线性地址映射。详细线格式见
[`../reverse-engineering/stc8-stc32-family.md`](../reverse-engineering/stc8-stc32-family.md)。

读取芯片信息
------------

不带镜像文件运行 stcgal 时，只连接并打印芯片信息与当前硬件选项：

```sh
stcgal -p /dev/ttyUSB0
```

输出示例（具体选项随型号和 STC-ISP 描述符表变化）：

```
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
  ...
Disconnected!
```

无法识别芯片时请参考[常见问题](FAQ.md)。

烧写 Flash 与 EEPROM
--------------------

stcgal 支持原始二进制（`.bin`）和 Intel HEX（`.hex`、`.ihx`、`.ihex`）；
HEX 格式按扩展名自动识别。

```sh
# 烧写代码 Flash
stcgal -p /dev/ttyUSB0 firmware.hex

# 同时烧写代码 Flash 和 EEPROM
stcgal -p /dev/ttyUSB0 firmware.hex eeprom.bin

# 仅擦除，不烧写也不改选项
stcgal -p /dev/ttyUSB0 -e
```

代码镜像会在烧写前按 512 字节边界用 `0xff` 补齐。对 STC32/MCS-251
芯片，Intel HEX 的 type 04/02 扩展地址会按
`flash_base = 0x1000000 - total_flash` 映射到芯片 Flash 窗口，例如
STC32G12K128 映射到 `0xFE0000..0xFFFFFF`，STC32G144K246 映射到
`0xFC2800..0xFFFFFF`；不带 type 04 的 64 KiB STC32 HEX 直接按偏移 0
处理。

UART 方式下 STC8/STC32 使用 64 字节烧写块，BSL 支持时跳过全 `0xff`
块，并按官方 `FUN_00441c90` 对 STC32G12K128/STC32G144K246 等类别使用
不同的命令字和头格式。硬件 USB-HID（`usb8`）使用 128 字节块。

硬件选项
--------

连接后会打印当前选项。使用一个或多个 `-o KEY=VALUE` 修改选项；选项在
烧写时写入芯片，`-e` 仅擦除不会写入选项。不同型号暴露的选项集合由官方
描述符表决定。

```sh
stcgal -p /dev/ttyUSB0 \
  -o reset_pin_enabled=true \
  -o program_eeprom_split=65024 \
  -o usb_isp_enabled=false firmware.bin
```

常用选项如下：

| 选项 | 取值 | 型号/协议 | 说明 |
|---|---|---|---|
| `cpu_6t_enabled` | `true`/`false` | 仅 STC89 | 6T 快速模式 |
| `bsl_pindetect_enabled` | `true`/`false` | 全部 | 仅在 P3.2/P3.3 等引脚为低时进入 BSL |
| `eeprom_erase_enabled` | `true`/`false` | 全部 | 下次下载时擦除 EEPROM |
| `clock_gain` | `low`/`high` | 带晶振引脚型号 | 外部晶振增益 |
| `ale_enabled` | `true`/`false` | 仅 STC89 | ALE 引脚使能 |
| `xram_enabled` | `true`/`false` | 仅 STC89 | 使用内部 XRAM |
| `watchdog_por_enabled` | `true`/`false` | 全部 | 上电后启动看门狗 |
| `low_voltage_reset` | `low`/`high` 或 `true`/`false` | STC12/STC15A/STC8/STC32 | 低压复位设置 |
| `clock_source` | `internal`/`external` | 带晶振的 STC12A+ | 内部 RC 或外部晶振 |
| `watchdog_stop_idle` | `true`/`false` | STC12A+ | IDLE 模式下停止看门狗 |
| `watchdog_prescale` | `2,4,...,256` | STC12A+ | 看门狗预分频 |
| `reset_pin_enabled` | `true`/`false` | STC12+ | RESET 引脚使能 |
| `oscillator_stable_delay` | `4096,...,32768` | 仅 STC11F | 晶振稳定延时 |
| `por_reset_delay` | `short`/`long` | STC12+ | 上电复位延时 |
| `low_voltage_threshold` | `0`...`3`（现代 STC8/32），`0`...`7`（STC15A） | STC15A+/STC8/STC32 | 低压检测阈值；STC8/32 中 0=2.0V、1=2.4V、2=2.7V、3=3.0V |
| `eeprom_lvd_inhibit` | `true`/`false` | STC15A+ | 低压时禁止 EEPROM 写入 |
| `rstout_por_state` | `low`/`high` | STC15+ | 上电后 RSTOUT/RSTSV 状态 |
| `uart1_remap` | `true`/`false` | STC8/部分 STC32 | UART1 映射到 P3.6/P3.7 |
| `uart2_passthrough` | `true`/`false` | STC15+ | UART1 到 UART2 直通 |
| `uart2_pin_mode` | `push-pull`/`normal` | STC15+ | UART2 TX 输出模式 |
| `cpu_core_voltage` | `low`/`mid`/`high` | STC15W+ | CPU 内核电压 |
| `epwm_open_drain` | `true`/`false` | STC8 | EPWM 开漏输出 |
| `program_eeprom_split` | 字节数 | STC8/STC32 | 代码区大小；单位随型号为 256B/1KiB/2KiB |
| `usb_isp_enabled` | `true`/`false` | 带 USB 的 STC8/STC32 | 下次下载启用 USB-ISP |
| `usb_ice_enabled` | `true`/`false` | 带 USB-ICE 的 STC8H/STC32 | 使用 USB 端口进行 ICE |
| `usb_auto_calibration` | `true`/`false` | 带 USB 的 STC8H/STC32 | USB 自动校准 |
| `com_ice_port` | `0`...`3` | 带 COM-ICE 的 STC8H/STC32 | COM-ICE 端口 |
| `swd_ice_enabled` | `true`/`false` | 带 SWD-ICE 的 STC32 | 使用 SWD 端口进行 ICE |
| `swd_ice_port` | `0`...`3` | 带 SWD-ICE 的 STC32 | SWD-ICE 端口 |
| `eeprom_disabled` | `true`/`false` | STC32/STC8A-D4 等 | 禁用 EEPROM |
| `cpu_mode` | `8-bit`/`32-bit` | STC8051U/AI8051U/STC32G144 | CPU 指令模式 |
| `wtst_initial_value` | `0`...`255` | STC32F | WTST 初值（0=按频率自动） |
| `user_system_program_enabled` | `true`/`false` | STC8051U/STC32G144 | 使能用户系统区 |
| `user_system_program_size` | `0`...`255` | STC8051U/STC32G144 | 用户系统区大小字段 |
| `p54_switch_enabled` | `true`/`false` | STC8H2KxxU/AI8H2KxxU | P5.4 切换为 P1.2 |
| `p10_p11_swap_enabled` | `true`/`false` | STC8H2KxxU/AI8H2KxxU | 交换 P1.0/P1.1 引脚 |
| `usb_isp_clock_source` | `0`...`3` | 带该描述符的型号 | USB-ISP 时钟源 |

说明：

* `program_eeprom_split` 表示代码区字节数。STC8H8K64U（64 KiB）设为
  65024 表示保留 512 字节 EEPROM；STC32G12K128（128 KiB）的选项单位为
  1 KiB，STC32G144K246 为 2 KiB，stcgal 会自动换算。
* 选项键和取值范围来自官方描述符表；不支持的键或越界值会在烧写前报错。
* 不支持用户密钥/口令（`0x07` 数据包），只会保留状态包中已有的口令保护
  标志位，不能设置新密钥。

RC 频率校准
-----------

使用内部 RC 振荡器时，可通过 `-t` 指定目标频率（单位 kHz）进行校准：

```sh
stcgal -p /dev/ttyUSB0 -t 24000 firmware.hex
```

STC15 和 UART 方式的 STC8/STC32 会按型号类别和 BSL 版本选择官方
STC-ISP v6.96S 算法：

* STC8A/STC8F：`FUN_0043ed40`，两范围粗测 + 3×4 trim 细调。
* STC8/STC32，BSL < 7.4：`FUN_0043f210` 紧凑流程。
* STC8/STC32，BSL >= 7.4：`FUN_0043f730` 新流程，包含官方整数间隙判断
  以及 STC32F 前缀 `0x10`、STC32G144K246 计数翻倍/范围 `0x20`、
  STC8H2K16T 计数翻倍等特例。

校准失败时 stcgal 会中止。动态校准以握手波特率为时间基准，USB 转串口
时钟不准也可能导致校准失败。

### USB-HID 预置 trim

硬件 USB-HID（`-P usb8`）没有动态校准命令。官方工具使用按型号 flags
选择的预置表 T1..T5：不带 `-t` 时保留芯片当前频率和 trim；带 `-t` 时
目标频率必须能由预置基准频率通过整数分频得到（例如 STC8H8K64U 支持
24 MHz、12 MHz、40 MHz 等），不支持的频率会在烧写前报错。

自动断电/复位
-------------

STC 芯片需要上电复位才能进入 BSL。`-a` 会让 DTR（或 `-A rts` 指定
RTS，支持 `dtr_inverted`/`rts_inverted`）拉低约 500 ms，需要外部电路
实际切换供电或复位。推荐使用 [FAQ](FAQ.md) 中的 N 沟道 MOSFET 低边
供电开关电路，以避免 I/O 寄生供电问题。

也可以使用 `-a -r COMMAND` 执行自定义命令：

```sh
stcgal -p /dev/ttyUSB0 -a -r "echo 1 > /sys/class/gpio/gpio666/value"
stcgal -p /dev/ttyUSB0 -a -r "./powercycle.sh"
```

USB 支持
--------

### STC15W4 USB-CDC（`usb15`）

STC15W4 系列支持可选的 USB BSL，使用 `-P usb15`。该模式仍属实验性，
会忽略 `-p` 和波特率参数，不支持 RC 频率微调。

### STC8/STC32 硬件 USB-HID（`usb8`）

带工厂硬件 USB 引导程序的 STC8/STC32 上电后会枚举为 `STC USB-ISP` /
`STC USB Writer`（VID:PID `34bf:1001`），使用 `usb8` 协议：

```sh
stcgal -P usb8 firmware.hex
```

该模式忽略 `-p`、`-b`、`-l`，不进行 UART 波特率切换和动态 RC 校准；
底层使用 64 字节 HID 报告承载标准 `46 b9 6a/68` STC 帧，按 128 字节
块烧写。

传输支持：

* 优先使用 `hidapi`（`import hid`，兼容 cython-hidapi/pyhidapi），
  可安装 `pip3 install "stcgal[hid]"` 或 `"stcgal[usb]"`。
* 没有 `hidapi` 时回退到 `pyusb` 中断端点，安装 `"stcgal[usb]"` 即可。

Linux 下需要授予设备权限：

```sh
echo 'SUBSYSTEM=="usb", ATTR{idVendor}=="34bf", ATTR{idProduct}=="1001", MODE="666"' | sudo tee /etc/udev/rules.d/99-STC-ISP.rules
echo 'KERNEL=="hidraw*", ATTRS{idVendor}=="34bf", ATTRS{idProduct}=="1001", MODE="666"' | sudo tee -a /etc/udev/rules.d/99-STC-ISP.rules
sudo udevadm control --reload-rules
```

进入硬件 USB 引导模式的方法通常是按住 P3.2 拉低后重新接入 USB，或
按开发板的 BOOT 操作。未实现的可选功能包括用户密钥 `0x07` 包和特殊
工具模式 `0x26/0x06` 数据块。协议细节与限制见
[`../reverse-engineering/stc8-usb-hid-protocol.md`](../reverse-engineering/stc8-usb-hid-protocol.md)。

调试与退出状态
--------------

`-D` 会打印原始串口/HID 数据包。成功返回 0；协议错误、I/O 错误、选项
错误返回 1；Ctrl-C 中断返回 2。
