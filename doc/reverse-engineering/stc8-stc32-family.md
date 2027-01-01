# STC8 / AI8 / STC32 / AI32 / STC8051U 系列协议与配置字（STC-ISP v6.96S）

本文整理 `STC-ISP-v6.96S.exe`（PE 内名称 `AiCube-ISP.exe`，ImageBase
`0x00400000`）中整个 STC8/AI8 和 STC32/AI32/STC8051U/AI8051U 系列的
型号表、硬件选项描述符、状态包、校准、握手/波特率切换、擦除、烧写以及
MCS-251 线性地址处理。地址若无特别说明均为 VA；`.text/.rdata/.data`
的文件偏移 = VA - `0x400000`。

相关文档：

* [`stc8-usb-hid-protocol.md`](stc8-usb-hid-protocol.md)：内置硬件
  USB-HID ISP（`STC USB Writer`，VID:PID `34bf:1001`，`-P usb8`）。
* [`stc8h8k64u-options.md`](stc8h8k64u-options.md)：STC8H8K64U 单型号
  选项/校准/协议案例与逐字节核对。
* [`README.md`](README.md)：全部逆向文档索引。

## 目录

1. [型号表与分类](#1-型号表与分类)
2. [选项描述符与通用选项类](#2-选项描述符与通用选项类)
3. [40/41 字节选项 payload](#3-4041-字节选项-payload)
4. [状态包选项布局](#4-状态包选项布局)
5. [校准流程](#5-校准流程)
6. [握手、波特率切换、擦除与烧写](#6-握手波特率切换擦除与烧写)
7. [STC32/MCS-251 Intel HEX 线性地址](#7-stc32mcs-251-intel-hex-线性地址)
8. [实现位置与测试](#8-实现位置与测试)
9. [已知边界与验证限制](#9-已知边界与验证限制)

## 1. 型号表与分类

型号记录位于 VA `0x004fe410`，每条 32 字节：

| 偏移 | 含义 |
|---|---|
| +0x00 | flags（dword） |
| +0x04 | 型号名字符串指针 |
| +0x08 | u16 magic |
| +0x0c | u32 code flash 大小 |
| +0x10 | u32 eeprom 大小 |
| +0x18 | u32 total flash 大小 |

`stcgal/stc8meta.py` 的 `MODEL_FLAGS` 收录了表中 387 条记录的
`magic -> flags`；`stcgal/models.py` 补齐了 STC-ISP v6.96S 中的全部
STC8/STC32/AI8/AI32/AI8051U/STC8051U 型号和别名，包括：

* STC32G144K246（`0xf8d1`，total/code=251904）
* STC32G12K64（`0xf7e4`）、STC32CL8K64（`0xf856`）
* AI32G*、AI32F*、AI8051U-34K*、STC8051U-34K*
* STC8H2K*U、STC8H2K16T 及大量 AI8H/AI8G/AI8C/AI8A/AI8S 别名
* AI8H8K*U 与 STC8H8K*U 同选项布局，仅 magic 不同

`flags` 关键字段：

* `category = (flags >> 15) & 0xff`，也等价于 `(flags & 0x7f8000) >> 15`
* `flags & 8`：表示型号支持用户 EEPROM/代码区划分字节（builder 的
  `payload[39]`）；不支持时该字节写 `0xff`
* `(flags >> 6) & 7`（官方 `this+0x1a0`）：协议代次；STC8/STC32 为 3
* `(flags >> 9) & 7`（官方 `this+0x1a4`）：校准/波特率切换格式；本文
  涵盖的 STC8/STC32 型号均为 1

## 2. 选项描述符与通用选项类

### 2.1 描述符表

`FUN_004853c0` 根据 category 返回选项描述符表地址和条目数。每条 8 字节：

```
u16 logical_id; u16 type; u8 opt_index; u8 mask; u8 unknown; u8 flags
```

`flags`：bit0 = 反相（checkbox/combo），bit1 = 下拉框，bit2 未使用。
`type` 用于 GUI 读取；`opt_index == 0xff` 表示 PC 侧动作/输入项，不写入
MCU payload（如输入 IRC 频率、填充空白 Flash、自动保留区域、Program OR、
Trim IRC Mode 等）。

| 类别 | 系列/示例 | 描述符表 VA | 条目 |
|---|---|---|---|
| 0x2e..0x30 | STC8F8K/STC8A8K/STC8A4K S4/S2 | `0x519500` | 22 |
| 0x31,0x32 | STC8F2K S4/S2 | `0x519458` | 21 |
| 0x33,0x34 | STC8F1K S2/STC8F1K | `0x5193c0` | 19 |
| 0x35 | STC8C1K / AI8C1K | `0x519338` | 17 |
| 0x36..0x3c,0x40..0x45,0x50 | STC8S/STC8G/STC8H1K/STC8H3K/STC8C2K/AI8* | `0x5192a0` | 19 |
| 0x3d | STC8H8KxxU / AI8H8KxxU | `0x5191f8` | 21 |
| 0x3e,0x3f | STC8G1K / AI8G1K（8/16/20 pin） | `0x519048` | 17 |
| 0x47..0x4b,0x4d,0x4e,0x51,0x52,0x53,0x55 | STC8A D4、STC8H TL/LCD/TLR/2K 等 | `0x5190d0` | 19 |
| 0x4c,0x4f | STC32G12K128/64、STC32G8K*、STC32CL8K64 | `0x518ec0` | 23 |
| 0x54 | STC32F12K* / AI32F12K* | `0x518d48` | 24 |
| 0x56,0x57 | STC8H2KxxU / AI8H2KxxU | `0x518e08` | 23 |
| 0x58 | STC8051U/AI8051U-34K* | `0x518f78` | 26 |
| 0x59 | STC32G144K246 | `0x518c78` | 26 |

说明：

* 0x2e..0x34 使用旧 STC8A/STC8F 选项布局（本文 §3.1）和
  `FUN_0043ed40` 校准流程。
* 0x35 及以上共享现代选项布局（§3.2），但描述符集合不同：0x3e/0x3f
  没有 ICE 选项；0x56/0x57 有 P5.4/P1.2 切换、P1.0/P1.1 交换；
  0x4c/0x4f/0x54/0x58/0x59 有 SWD-ICE 和“禁用 EEPROM”；0x58/0x59
  有 CPU 模式（8/32-bit）和用户系统区；0x54 有 WTST 初始值。
* 逻辑 ID 到实际控件 ID 的映射在 VA `0x555a90`（每项 16 字节，首
  dword 为控件 ID）。界面 help 文本记录位于文件偏移 `0x123f2c` 起
  20 字节步长区域。

### 2.2 当前通用选项类

`stcgal/options.py` 的 `Stc8xOption` 由描述符表驱动，内部维护官方
19 字节数组 `opt[0..18]`：

* 描述符的 `(idx, mask, flags)` 直接用于 checkbox/combo 读写：
  checkbox `raw_bit = checked ^ invert`；combo 反相时
  `index = raw ^ (mask >> shift)`。
* 语义修正：
  * `reset_pin_enabled`：描述符含义是“RESET pin used as I/O port”，
    所以选项值 = `not io_checkbox`。旧 STC8A 的 flags 为 `0x04`
    （不反相），STC8H 为 `0x05`（反相），同一代码按描述符自动处理。
  * `rstout_por_state`：checkbox 勾选表示上电后输出 LOW。
  * `low_voltage_threshold`：LVD 描述符反相，UI 0..3（2.0/2.4/2.7/
    3.0 V）对应硬件位 3..0。
  * `usb_ice_enabled` / `swd_ice_enabled`：反相 checkbox，勾选时对应
    位为 0。
  * `p54_switch_enabled` / `p10_p11_swap_enabled`：反相 checkbox。
  * `user_system_program_enabled`：反相 checkbox。
* 控件项映射：

| logical id | 选项 | opt 位置/掩码 | 说明 |
|---|---|---|---|
| 0x05 | `bsl_pindetect_enabled` | opt14 bit0 (inv) | P3.2&P3.3 低电平检测 |
| 0x07 | `por_reset_delay` | opt0 bit7 | long/short |
| 0x09 | `reset_pin_enabled` | opt1 bit4 | 按描述符反相决定 |
| 0x0b | `low_voltage_reset` | opt1 bit6 (inv) | 低压复位 |
| 0x0d | `low_voltage_threshold` | opt1 bits1:0 (inv combo) | 0..3 |
| 0x11 | `watchdog_por_enabled` | opt2 bit5 (inv) | 上电硬件启动 WDT |
| 0x13 | `watchdog_prescale` | opt2 bits2:0 | `2^(n+1)` |
| 0x15 | `watchdog_stop_idle` | opt2 bit3 (inv) | IDLE 停止计数 |
| 0x17 | `eeprom_erase_enabled` | opt14 bit1 (inv) | 下次下载擦除 EEPROM |
| 0x19 | `rstout_por_state` | opt0 bit3 (inv) | 上电后 LOW/HIGH |
| 0x1b | `uart2_passthrough` | opt0 bit4 | UART1 P3.6/P3.7 直通 |
| 0x1d | `uart2_pin_mode` | opt0 bit5 | P3.7 推挽/普通 |
| 0x25 | `clock_gain` | opt0 bit1 | high/low |
| 0x41 | `uart1_remap` | opt0 bit6 | UART1 重映射 |
| 0x43 | `epwm_open_drain` | opt0 bit2 | EPWM 开漏 |
| 0x45 | `program_eeprom_split` | opt3 | 代码区大小（字节），单位随模型 |
| 0x4a | `usb_ice_enabled` | opt5 bit5 (inv) | USB-ICE |
| 0x4c | `usb_auto_calibration` | opt5 bit0 | USB 自动校准 |
| 0x4e | `com_ice_port` | opt5 bits7:6 | COM-ICE 端口 0..3 |
| 0x50 | `usb_isp_clock_source` | opt13 bits1:0 | USB-ISP 时钟源 |
| 0x52 | `eeprom_disabled` | opt4 bit0 | 禁用 EEPROM 功能 |
| 0x5a | `swd_ice_enabled` | opt4 bit5 (inv) | SWD-ICE |
| 0x5c | `swd_ice_port` | opt4 bits7:6 | SWD-ICE 端口 0..3 |
| 0x5e | `usb_isp_enabled` | opt14 bit4 | 下次 USB-ISP 模式 |
| 0x64 | `wtst_initial_value` | opt12 | STC32F WTST 初值；0=自动 |
| 0x66 | `p54_switch_enabled` | opt0 bit5 (inv) | P5.4 切换为 P1.2 |
| 0x68 | `p10_p11_swap_enabled` | opt0 bit4 (inv) | P1.0/P1.1 位置交换 |
| 0x6a | `cpu_mode` | opt2 bit6 | 8-bit / 32-bit |
| 0x6c | `user_system_program_enabled` | opt1 bit7 (inv) | 用户系统区使能 |
| 0x6e | `user_system_program_size` | opt11 | 用户系统区大小字段 |

PC 侧描述符（不写入 MCU payload，`Stc8xOption` 不暴露）：

* 0x54 Program OR（opt15 bit7）
* 0x56 / 0x62 Trim IRC / Trim IRC Mode（opt15 bit5-6）
* 0x1f / 0x3d Add reset code / Add MCU ID（opt15 bit1）
* 0x60 Reserved target area to FF automatically（opt15 bit2）
* 0x00 Input IRC frequency、0x3b Fill data to space area、0x35/0x37
  Fill EEPROM、0x48 ISP Wait RS485 Time 等（`opt_index=255`）

内部未暴露的 `opt[10]`、`opt[13]`、`opt[16..18]` 等保持默认或由状态
反推；写选项时不会意外清零。RS485 辅助字节默认 `opt[16]=0xff`（仅
bit0 由 `status[9]` bit2 反推），产生的 payload 1/3/6/7 默认值与官方
默认一致。

## 3. 40/41 字节选项 payload

选项包帧头：

```
04 00 00 5a a5 + payload
```

等待响应 `04 54`。`FUN_0044a090` 先把输出缓冲区全部填 `0xff`，再按
category 分三类分支。

### 3.1 分支 1：旧 STC8A/STC8F（category 0x2d..0x34）

返回 40 字节：

* `payload[1,3,6,7]`：RS485 相关字节
* `payload[22]`：用户密钥长度（无密钥=0）
* `payload[24..27]`：目标/校准后频率大端 u32
* `payload[28..30]`：trim adjust / trim range / trim divider
* `payload[32]`：`((opt[14]|0xec)^0x02)`，按 RS485 使能清 bit2、按
  用户密钥标志清 bit3
* `payload[36..39]`：`opt[0], opt[1], opt[2], opt[3]`；若
  `flags & 8 == 0`，`payload[39]` 强制 `0xff`
* 其余字节保持 `0xff`（`payload[21]`、[23]、[31]、[33..35] 等）

### 3.2 分支 3：现代 STC8/STC32（category >= 0x35）

返回 40 字节，category 0x58/0x59 返回 41 字节：

* `payload[1,3,6,7]`：RS485 字节
* `payload[21]`：`opt[10]`（默认 0xff，预留）
* `payload[22]`：用户密钥长度（无密钥=0）
* `payload[24..27]`：校准频率大端 u32
* `payload[28..30]`：trim adjust / trim range / trim divider
* `payload[31]`：`opt[13]`（USB-ISP 时钟源等）
* `payload[32]`：同分支 1 的 `opt[14]` 变换
* `payload[34]`：`opt[4] | 0x20`；`dc==8` 时清 bit5
  （`dc` 是官方传输/工具模式，UART 默认 1）
* `payload[35]`：`opt[5]`（ICE/USB 自动校准）
* `payload[36]`：`opt[0]`
* `payload[37]`：`opt[1]`；category 0x3d 且 BSL < 0x74 时异或 `0x10`
  （早期 STC8H8K64U RESET 选项位反相 quirk）
* `payload[38]`：`opt[2] | 0x80`；`dc==6` 时改为 `opt[2] & 0x7f`
* `payload[39]`：
  * `flags & 8 == 0` -> `0xff`
  * category 0x4c -> `0x7f - opt[3]`
  * category 0x59 -> `0x7a - opt[3]`
  * 其他 -> `opt[3]`
* `payload[40]`（仅 0x58/0x59）：
  * category 0x58 -> `opt[11]`
  * category 0x59 -> `0x7a - opt[11]`
* category 0x54（STC32F）额外处理 `payload[23]`：
  * 若 `opt[12] == 0`：频率 `< 0x3216441`（52.5 MHz）写 1，否则写 2
  * 否则写 `opt[12] - 1`

### 3.3 选项字节的地址划分

* 默认类别：`opt[3]` = 代码区大小 / 256（低 8 位），用户可见
  `program_eeprom_split = opt[3] * 256`（`opt[3]==0` 且 total=64K 时解释
  为 65536）。
* category 0x4c（STC32G12K128 等）：Flash 128K，选项单位 1 KiB；
  `opt[3] = (total-code)/0x400`，硬件读回 `status[16] = 0x7f - opt[3]`，
  `program_eeprom_split = total - opt[3]*0x400`。
* category 0x59（STC32G144K246）：选项单位 2 KiB；
  `opt[3] = (total-code)/0x800`；硬件读回
  `status[16] = 0x7a - opt[3]`；`payload[40]` 对 `opt[11]` 做同样变换。
* category 0x58（STC8051U/AI8051U）：`opt[3]` 按 256 字节单位，
  `payload[39]` 原样输出；`opt[11]` 原样输出到 `payload[40]`。

## 4. 状态包选项布局

状态包 payload 存于 `this+0x6b6`；选项字节位置按 category 分三组：

| 状态字节 | Group B（多数 category） | Group A（0x3d,0x56,0x57） | Group C（0x4c,0x4f,0x54,0x58,0x59） |
|---|---|---|---|
| status[8] | - | - | opt1 / payload[37] |
| status[9] | payload[32] | payload[32] | payload[32] |
| status[10] | payload[36] | payload[36] | payload[36] |
| status[11] | payload[37] | payload[37] | payload[34]（opt4） |
| status[12] | - | payload[35]（opt5） | payload[35]（opt5） |
| status[15] | payload[38] | payload[38] | payload[38] |
| status[16] | payload[39] | payload[39] | payload[39] |

* Group B 覆盖旧 STC8A/F、STC8G/8C/8H1K/8H3K 等。
* Group A 是 STC8H8K8xU/STC8H2KxxU 等带 USB/COM-ICE 的布局。
* Group C 是 STC32/STC8051U：RSTCFG 在 `status[8]`，
  `status[11]/[12]` 用于 opt4/opt5；官方 parser 不打印 ICE/disable-EEPROM
  项，按 builder 寄存器顺序对应 `payload[34]/[35]`。
* `Stc8xOption._decode_status()` 完成逆变换：`payload[32]` 反推
  `opt[14]` 的 bit0/1/4、RS485 bit0 和口令保护标志；category
  0x4c/0x59 的 `status[16]` 按 `0x7f`/`0x7a` 反推 `opt[3]`。
* STC32F category 0x54 的 `opt[12]`（WTST）和 0x58/0x59 的 `opt[11]`
  （用户系统区大小）在状态包中没有直接回读项，分别用自动模式 (0) 和
  默认 `0xff` 保留，设置后由 builder 正确编码。
* 状态包同时提供编程时钟参考：`program_clock_hz =
  (status[13]<<8 | status[14]) * baud_handshake`（官方
  `FUN_004447e0`/`FUN_00444ca0` 写入 `this+0x114`，通常约 24 MHz），
  以及完整 `status[22]`（官方 `this+0x17c`，用于 BSL 特性判断）。

## 5. 校准流程

官方 `FUN_0043fe40` 按 category 和 BSL 版本选择：

| 类别 | BSL 条件 | 校准函数 | stcgal 实现 |
|---|---|---|---|
| 0x2d..0x34 | 全部 | `FUN_0043ed40` | `Stc8Protocol.calibrate()` |
| >= 0x35 | `< 0x74` | `FUN_0043f210` | `Stc8dProtocol._calibrate_compact()` |
| >= 0x35 | `>= 0x74` | `FUN_0043f730` | `Stc8dProtocol._calibrate_modern()` |

### 5.1 FUN_0043ed40（STC8A/STC8F）

* 第一轮 6 字节 `00 02 00 00 80 00`；响应 2 个 big-endian u16 计数，
  乘以 `baud/2` 得到 Hz。
* category 0x33/0x34（STC8F1K）若第二个计数对应频率 `< 18 MHz`，两个
  计数翻倍，最终 divider 最小为 2。
* divider 从 1 搜索到 0x40 使 `target*divider` 进入计数范围，随后钳位
  到 15；插值步长 `(high-low)>>7`，中心 trim 钳位 `1..0xfe`。
* 第二轮 26 字节 `00 0C` + 3 个连续 trim（`center-1..center+1`）×
  4 个连续子范围（`0..3`）；最多 6 次重试，中心 ±2；最终 trim range
  为 0..3，写入 `(adjust, range, divider)`。

### 5.2 FUN_0043f730（BSL >= 0x74 现代流程）

* 第一轮 18 字节，测量 4 个范围 `0x00/0x10/0x20/0x30`，每范围测
  trim `0x00/0xff`；响应 8 个 u16 计数，乘以握手波特率为 Hz。
* 第二轮 26 字节 `00 0C` + 12 对：trim `center-7..center+4`，范围字节
  `range<<4`；中心钳位 `7..0xfb`；divider 搜索最多 0x40 后钳位 15；
  插值步长 `(high-low)>>8`；最多 6 次重试，中心 ±5/±8。
* 范围间隙（range2 上限 `c5` 与 range3 下限 `c6` 之间）只有在
  `c7*divider//(divider+1) < scaled_target` 时才接受；此时选择较近的
  边界（range3/trim=0 或 range2/trim=0xff），否则继续增大 divider。
* category 特殊处理：
  * 0x54 STC32F：第一轮和第二轮首字节改为 `0x10`（类型 nibble 仍为 0）。
  * 0x59 STC32G144K246：第一轮最后一个范围 `0x30` 改为 `0x20`
    （包偏移 15/17 字节为 `0x20`），两轮计数频率 ×2。
  * 0x55 STC8H2K16T：两轮计数频率 ×2（flags `0x2a8000`）。
* 最终 `trim_value=(adjust, range_byte)`，`trim_frequency =
  measured // divider`，`trim_divider` 为钳位后的 divider。

### 5.3 FUN_0043f210（BSL < 0x74 紧凑流程）

* 第一轮 12 字节：`00 05 00 00 80 00 00 80 80 80 FF 00`；响应 5 个
  u16 计数，前 4 个为两个粗范围（0x00/0x80）的测量，第 5 个用于决定
  是否选高范围。
* divider 搜索最多 0x40 后钳位 15；插值步长 `(high-low)>>7`；中心 trim
  钳位 `1..0xfe`。
* 第二轮 26 字节：3 个 trim（`center-1..center+1`）× 4 个子范围
  `base..base+3`（`base=0x00` 或 `0x80`）；最多 6 次重试，中心 ±2。
* 保留旧 STC8G 的 epilogue 行为：第一轮帧后补 12 个 `0x66`，第二轮帧后
  补 19 个 `0x66`（官方 UART 层通过底层串口时序处理等价等待）。

### 5.4 校准结果与选项负载

最终三个校准字段写入 `this+0x6b2/0x6b3/0x6b4`，分别对应选项 payload
的 `[28] trim_adjust`、`[29] trim_range/range_byte`、`[30] divider`；
`this+0x118` 保存 `trim_frequency`。不同流程的 range 字节编码不同：

* 经典 `FUN_0043ed40`：range 为 0..3。
* 紧凑 `FUN_0043f210`：`base(0x00/0x80) + subrange(0..3)`。
* 现代 `FUN_0043f730`：`range(0..3) << 4`。

## 6. 握手、波特率切换、擦除与烧写

> 内置 USB-HID（`34bf:1001`）使用独立流程：64 字节 HID 报告承载
> `46 b9 6a/68` 帧、128 字节烧写块、无动态校准。详见
> [`stc8-usb-hid-protocol.md`](stc8-usb-hid-protocol.md)。以下为
> UART / USB-CDC 通用路径。

### 6.1 握手

* STC8/STC32 默认类别 BSL >= 0x72 发送 `05 00 00 5a a5`，响应类型
  `05`（低 4 位匹配）；若返回 `0f` 表示芯片被锁。
* BSL < 0x72 发送 1 字节 `05`，官方擦除流程也会先发该命令并等待
  `05` 响应；stcgal 在握手阶段完成同样的线序。

### 6.2 波特率切换（FUN_00440110）

所有 STC8/STC32 型号满足 `(flags>>9)&7 == 1`，走 `FUN_00440110` 默认
分支，实际只显式写入字节 0..4 和 7：

```
01 <this+0x6b0> <this+0x6b1> <reload_hi> <reload_lo> <residual5> <residual6> <iap>
```

* `this+0x6b0/0x6b1` 在 STC8/32 校准流程中保持初始化值 0。
* `reload = round(program_clock_hz / (4 * baud))` 的 16 位补码，例如
  约 24 MHz 编程时钟、115200 baud 时 `reload=52` -> `FF CC`。
* 字节 5/6 官方在该分支不赋值，保留最后一轮校准挑战包（26 字节）的
  第 5/6 字节；stcgal 精确复现这一可观察线格式。
* 字节 7 来自 `FUN_0043c1f0()`：
  * category >= 0x35：`min(63, (clock+500000)//1000000) | 0x80`
    （约 24 MHz 时为 `0x98`）
  * 其他 category：按频率阈值返回 `0x87..0x80`。

### 6.3 擦除（FUN_00441320）

* BSL >= 0x72：`03 <arg1> <arg2> 5a a5`；BSL < 0x72：短包 `03 <arg1>`。
* 响应 8 字节：`03 <UID 7 bytes>`。
* 参数计算：
  * 旧 BSL 语义（BSL < 0x73，或 BSL=0x73 且 minor < 0x0d，或 BSL=0x74
    且 minor < 3）：参考大小取型号表 `code`，
    `arg1 = ceil((size-code)/512) & 0xff`，`arg2=0`。判断使用的 minor
    是完整 `status[22]`（`this+0x17c`）。
  * 新 BSL 且 category 为 0x4c/0x59（STC32G12K128/STC32G144K246）：
    按镜像开头连续 `0xff` 的字节数 `leading_ff`：
    `pages = (leading_ff & 0xfffe00) >> 8`，`arg1 = (pages >> 8) & 0xff`，
    `arg2 = pages & 0xff`（即 `leading_ff>>16`/`leading_ff>>8`）。
  * 新 BSL 其他类别：参考代码区
    `code_ref = (status[16] & 0xfe) * 0x100`，
    `arg1 = ceil((size-code_ref)/512) & 0xff`，`arg2=0`。
* 普通镜像下常为 `03 00 00 5a a5`；镜像超出代码区时 `arg1` 为非零块数。

### 6.4 烧写（FUN_00441c90）

* 块大小 `this+0x110`：1a0>=3 的 STC8/STC32 为 **64 字节**。
* 普通模式（`param_1 & 0xc0 == 0`）且 BSL >= 0x72：全 `0xff` 块直接
  跳过，不发送也不等待响应；旧 BSL 或非普通模式仍发送。
* 命令字节：
  * 从 `0x02` 开始；首块置 bit5（`0x22`），后续清 bit5。
  * category 0x4c/0x59 且偏移 `< 0x10000` 时置 bit4：首块 `0x32`，
    64 KiB 内后续 `0x12`；64 KiB 以上及其他类别为 `0x22/0x02`。
* 包头：
  * BSL 0x72..0x74：`[cmd, addr[15:8], addr[7:0], 5a, a5]`
  * BSL >= 0x75：`[cmd, addr[15:8], addr[7:0], addr[31:24], addr[23:16]]`
* 响应 `02 54`；数据块之后不发 `0x07` finish 包。
* 官方还支持 `'Z'` 记录（由 `FUN_00448e70` 生成，命令 `0x02`）用于
  特殊数据；普通代码烧写无此记录，stcgal 不发送。
* 选项包在烧写后发送：`04 00 00 5a a5 + 40/41 字节 payload`，等待
  `04 54`。旧 BSL 0x72/0x73 minor<2 的 `07` 用户密钥包未实现。

## 7. STC32/MCS-251 Intel HEX 线性地址

* STC32 24 位地址空间顶部映射 Flash：
  `flash_base = 0x1000000 - total_flash`
  * STC32G12K128（128K）-> `0xFE0000`
  * STC32G144K246（246K）-> `0xFC2800`
  * 64K 型号 -> `0xFF0000`
  * 例如 STC32G144 地址范围 `FC:2800H~FF:FFFFH`。
* 带 type 04/02 记录的 STC32 HEX 按上述 base 映射到从 0 开始的 Flash
  偏移；没有 type 04 的 64K 型号 HEX 直接按 0 基址处理。
* `stcgal/ihex.py` 保存绝对地址 `areas`，通过
  `extract_data_mapped(base, fill=0xff)` 映射和填充稀疏空隙，修复了
  旧实现忽略类型 02/04 基址以及把空隙填 0（而不是 `0xff`）的问题。
* 前端按 24 位地址映射完成后，再按 512 字节边界用 `0xff` 补齐整个
  镜像。

## 8. 实现位置与测试

* `stcgal/stc8meta.py`：387 条 `MODEL_FLAGS`、所有选项描述符表、
  category/布局/状态布局/flash base 辅助函数、USB-HID 预置 trim 表
  T1..T5 与 `select_preset_trim`。
* `stcgal/models.py`：补齐 AI8/AI32/STC32/STC8051U/AI8051U 型号。
* `stcgal/options.py`：`Stc8xOption` 通用描述符驱动选项类与官方
  `FUN_0044a090` 三分支 builder；`Stc8h8k64uOption` 为兼容包装。
* `stcgal/protocols.py`：
  * `Stc8Protocol`：branch1 选项、`FUN_0043ed40` 校准、UART 擦除/烧写
    与波特率切换；
  * `Stc8dProtocol`/`Stc8gProtocol`：branch3 选项、BSL 相关的
    `FUN_0043f210`/`FUN_0043f730` 校准、category 特殊处理；
  * `StcUsb8Protocol`：VID:PID `34bf:1001` USB-HID ISP（见独立文档）。
* `stcgal/ihex.py`、`stcgal/frontend.py`：Intel HEX 线性基址保留、
  STC32 Flash 窗口映射、稀疏空隙 `0xff` 填充。
* 测试：
  * `tests/test_stc8_stc32_family.py`：选项 payload、UART 擦除/烧写头、
    全 FF 跳过、校准间隙/特殊类别、波特率切换包；
  * `tests/test_stc8h8k64u_protocol.py`：新旧校准流程、重试、divider、
    切换包、无 `0x07` finish；
  * `tests/test_stc8h8k64u_options.py`：STC8H8K64U 选项布局/编码；
  * `tests/test_usb8_hid.py`：USB-HID 帧/分片/状态重排/预置 trim/
    擦除/烧写/选项；
  * `tests/test_ihex.py`：HEX 类型 02/04 与映射；
  * `tests/test_program.py` 及 YAML 轨迹：完整烧写流程模拟。

## 9. 已知边界与验证限制

* 没有实体 STC8/STC32 UART 或 USB-HID 硬件可供测试；协议/线格式依据
  `STC-ISP-v6.96S.exe` 反编译和脚本化帧测试验证。
* 官方 GUI 的 `dc==6/8` 仿真/工具模式分支未实现；UART 路径按 `dc=1`
  处理，仍按官方默认行为在 `payload[34]` 强制 `|0x20`。
* 用户密钥/口令（`07` 包及 `payload[22]` 密钥内容）未实现，仅保留与
  口令保护相关的状态位。
* 状态包 Group C 的 opt4/opt5（SWD-ICE/COM-ICE/disable EEPROM）在官方
  parser 中未打印，当前按 `status[11]/[12]` 推断；若某些型号不上报这
  两个字节，设置选项时应显式指定。
* `opt[12]`（STC32F WTST）和 `opt[11]`（0x58/0x59 用户系统区大小）无
  直接回读项，分别采用自动值 0 和默认 `0xff`。
* USB-CDC 复合 HID 的 `0x5a` 分段协议、`usbscan` 专用驱动路径及
  `dc==7` 工具模式未实现。
