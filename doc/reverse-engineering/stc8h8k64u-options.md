# STC8H8K64U 配置字、选项与协议核对（STC-ISP v6.96S）

本文以 **STC8H8K64U**（magic `0xf784`，category `0x3d`）为例，记录
官方 `STC-ISP-v6.96S.exe`（PE 内名称 `AiCube-ISP.exe`，ImageBase
`0x00400000`）中与选项、校准、擦除、烧写相关的关键事实。整个
STC8/STC32 系列的通用结构、描述符表和协议见
[`stc8-stc32-family.md`](stc8-stc32-family.md)；USB-HID 硬件 ISP
（`-P usb8`）流程见 [`stc8-usb-hid-protocol.md`](stc8-usb-hid-protocol.md)。

> 说明：工作目录内的 `STC-ISP-v6.96S.exe` 可能是 0 字节占位文件，实际
> 分析对象是完整 PE32 程序（10,461,184 字节）。地址均按 ImageBase
> `0x00400000` 计算。

## 1. 型号记录

STC8H8K64U 在 VA `0x004fe410` 的 32 字节型号记录：

| 字段 | 值 |
|---|---|
| name | `STC8H8K64U` |
| magic | `0xf784` |
| code flash | `0xfe00` = 65024 |
| eeprom | `0x200` = 512 |
| total | `0x10000` = 65536 |
| flags | `0x001ec2db` |
| category | `(flags >> 15) & 0xff = 0x3d` |
| `flags & 8` | 非 0（支持 EEPROM/代码区划分字节） |
| `(flags >> 6) & 7` | 3（1a0，STC8/32 协议代次） |
| `(flags >> 9) & 7` | 1（1a4，现代校准/波特率切换格式） |

同表中相关型号：

* `AI8H8K64U`：magic `0x7784`，与 STC8H8K64U 选项布局相同，仅 magic 不同。
* `STC8H8K*U` / `AI8H8K*U` 共享 category 0x3d 描述符表。
* `STC8H2K16U`（`0xf8a1`，category 0x57）使用 Group A 状态布局。
* `STC32G12K128`（`0xf7e3`，category 0x4c）和 `STC32G144K246`（`0xf8d1`，
  category 0x59）使用 Group C 布局、不同 EEPROM 单位及大容量擦除参数。

## 2. 关键函数

| 函数 | 作用 |
|---|---|
| `FUN_004853c0` | 按 category 返回选项描述符表地址/条目数；0x3d -> `0x5191f8`，21 条 |
| `FUN_004867e0` | GUI 控件与 16 字节选项块之间读写映射 |
| `FUN_0043cc40` | 解析状态包；保存 BSL 主版本 `0x178`、完整 minor/特性字节 `0x17c`、`1a0`/`1a4` 等 |
| `FUN_004447e0` / `FUN_00444ca0` | category 选项状态解码，写入 `this+0x114 = (status[0x62d]<<8\|status[0x62e]) * handshake_baud`（约 24 MHz 编程时钟参考） |
| `FUN_00445260` | category 0x3d 状态包选项回读/打印解析器 |
| `FUN_0043fe40` / `FUN_0043fe20` | 按 category/BSL 选择校准流程；category 0x3d、BSL>=0x74 使用 `FUN_0043f730`，BSL<0x74 使用 `FUN_0043f210` |
| `FUN_00440110` | 切换波特率（STC8/32 默认分支） |
| `FUN_00441320` | 擦除 |
| `FUN_00441c90` | 烧写（64 字节块、跳过全 FF 块、可选 `1a0=3` 头） |
| `FUN_00442420` | 发送选项包，调用 `FUN_0044a090` 生成 payload |
| `FUN_0044a090` | 40/41 字节选项 payload 构造器 |
| `FUN_0044b0b0` | USB-HID 完整下载流程（见 USB-HID 文档） |

## 3. 选项描述符表（category 0x3d，VA 0x5191f8，21 条）

每条 8 字节：

```
u16 logical_id; u16 type; u8 opt_index; u8 mask; u8 unknown; u8 flags
```

`flags`：bit0 = 反相（checkbox/combo），bit1 = 下拉框，bit2 未使用。
写入规则（`FUN_004867e0`）：checkbox/combo 值左移对齐到 mask 最低位，
若 `flags & 1` 则与 mask 异或，再更新 `opt[idx]` 对应位。

| # | 逻辑 ID | 含义 | opt 位置 | flags | stcgal 选项 / 说明 |
|---|---|---|---|---|---|
| 0 | 0x54 | Program OR | opt15 bit7 | 0x04 | PC 侧流程控制，不进入 payload |
| 1 | 0x62 | Trim IRC Mode | opt15 bit5-6 | inv combo | PC 侧调频策略，不进入 payload |
| 2 | 0x00 | Input IRC frequency | idx=255 | 0x04 | GUI 输入，不是选项字节 |
| 3 | 0x25 | Oscillator high gain | opt0 bit1 | 0x04 | `clock_gain`（high=1） |
| 4 | 0x45 | User EEPROM / code split | opt3 | combo | `program_eeprom_split`（字节数，640=256 单位） |
| 5 | 0x07 | Longer POR latency | opt0 bit7 | 0x04 | `por_reset_delay`（long=1） |
| 6 | 0x09 | RESET pin used as I/O port | opt1 bit4 | inv | `reset_pin_enabled = not checkbox` |
| 7 | 0x0b | Enable low-voltage reset | opt1 bit6 | inv | `low_voltage_reset` |
| 8 | 0x0d | LVD detect level | opt1 bits1:0 | inv combo | `low_voltage_threshold` 0..3 = 2.0/2.4/2.7/3.0 V |
| 9 | 0x11 | Hardware enable WDT after POR | opt2 bit5 | inv | `watchdog_por_enabled` |
| 10 | 0x13 | WDT prescaler | opt2 bits2:0 | combo | `watchdog_prescale = 2^(n+1)` |
| 11 | 0x15 | WDT stop in IDLE | opt2 bit3 | inv | `watchdog_stop_idle` |
| 12 | 0x17 | Erase EEPROM next program | opt14 bit1 | inv | `eeprom_erase_enabled` |
| 13 | 0x41 | UART1 remap P3.0/P3.1 -> P3.6/P3.7 | opt0 bit6 | 0x00 | `uart1_remap` |
| 14 | 0x4e | Select COM-ICE port | opt5 bits7:6 | combo | `com_ice_port` 0..3 |
| 15 | 0x4a | Enable USB-ICE | opt5 bit5 | inv | `usb_ice_enabled`（勾选 bit5=0） |
| 16 | 0x4c | Enable USB auto calibration | opt5 bit0 | 0x00 | `usb_auto_calibration` |
| 17 | 0x5e | Enable USB-ISP next download | opt14 bit4 | 0x00 | `usb_isp_enabled` |
| 18 | 0x05 | BSL only when P3.2&&P3.3 low | opt14 bit0 | inv | `bsl_pindetect_enabled` |
| 19 | 0x3b | Fill data to space area | idx=255 | combo | PC 侧填充选项，不进入 payload |
| 20 | 0x60 | Reserved target area to FF | opt15 bit2 | 0x00 | 工具动作，不进入 payload |

LVD 取值细节：控件列表顺序为 `2.00/2.40/2.70/3.00 V`；因 flags 反相，
combo 索引 0..3 写入 opt1 bits1:0 的值为 `3,2,1,0`。`FUN_00445260`
反向显示 bit0->3.00 V、bit1->2.70 V、bit2->2.40 V、bit3->2.00 V。
stcgal 的 `low_voltage_threshold` 对外仍保持 0=2.0 V 到 3=3.0 V。

用户 EEPROM 大小控件按 256 字节步进生成选项，item data = code_size/256；
STC8H8K64U 默认 code=65024 -> `0xfe`，与 `status[16]`/`payload[39]`
一致。

## 4. 40 字节选项 payload（FUN_0044a090 分支 3）

输出先全部填 `0xff`，然后对 category 0x3d 写入：

| payload 偏移 | 值 | 说明 |
|---|---|---|
| 1 | `opt[17]` | RS485 RxPin 数据，默认 0xff |
| 3 | `((~opt[16]) & 2) << 3` | 默认 0；RS485 RxPin 选择辅助 |
| 6 | `((~opt[16]) & 4) << 2` | 默认 0；RS485 TxPin 选择辅助 |
| 7 | `opt[18]` | RS485 TxPin 数据，默认 0xff |
| 21 | `opt[10]` | 默认 0xff |
| 22 | 0 | 用户密钥长度（stcgal 不支持密钥） |
| 24..27 | `this+0x118` | 目标/校准后频率 big-endian u32 |
| 28 | `this+0x6b2` | trim adjust（`trim_value[0]`） |
| 29 | `this+0x6b3` | trim range（编码取决于校准流程） |
| 30 | `this+0x6b4` | trim divider |
| 31 | `opt[13]` | 默认 0xff（USB-ISP 时钟源等） |
| 32 | `((opt[14] \| 0xec) ^ 0x02)` 再按条件清 bit2/bit3 | 见下 |
| 33 | 0xff | |
| 34 | `opt[4] \| 0x20` | `dc==8` 时清 bit5 |
| 35 | `opt[5]` | USB-ICE/COM-ICE/USB 自动校准 |
| 36 | `opt[0]` | POR/UART1 重映射/振荡器增益 |
| 37 | `opt[1]`，BSL<0x74 时异或 `0x10` | 早期 RESET 位反相 quirk |
| 38 | `opt[2] \| 0x80`（`dc==6` 时改 `opt[2] & 0x7f`） | WDT 选项 |
| 39 | `opt[3]`（`flags & 8 == 0` 时 0xff） | EEPROM/代码区划分字节 |

`payload[32]` 规则：

```python
b = ((opt[14] | 0xec) ^ 0x02) & 0xff
if (opt[16] & 0x01) == 0:
    b &= ~0x04   # RS485 控制位
if password_protected:
    b &= ~0x08   # 用户密钥/口令标志
```

默认状态（status[9..12]=`FD 8B BF FF`，status[15..16]=`F7 FE`）下，
22.1184 MHz、trim `(0x5d, 0x02)`、divider=1 的 payload 为：

```
FFFFFF00FFFF00FFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00FF01518000 5D0201 FF FD FF FF FF 8B BF F7 FE
```

（`0x01518000 = 22118400`；实际校准后的频率字段会是测得值。）

## 5. 状态包原始选项字节（FUN_00445260）

状态包 payload 位于 `this+0x6b6`，category 0x3d 的选项回读位置：

| 状态偏移 | 对应 payload | 含义 |
|---|---|---|
| status[9] (`0x6bf`) | payload[32] | bit0 BSL 引脚检测；bit1 擦除/不擦除 EEPROM；bit2 RS485 控制；bit3 用户口令检查；bit4 USB-ISP；bit5-7 通常为 1 |
| status[10] (`0x6c0`) | payload[36] | bit1 振荡器增益；bit6 UART1 重映射；bit7 长 POR 延时 |
| status[11] (`0x6c1`) | payload[37] | bit4 RESET 脚/IO；bit6 低压中断/复位；bits1:0 LVD 档位（反向编码） |
| status[12] (`0x6c2`) | payload[35] | bit5 USB-ICE/COM-ICE；bits7:6 COM-ICE 端口；bit0 USB 自动校准 |
| status[15] (`0x6c5`) | payload[38] | bit5 上电 WDT；bits2:0 WDT 预分频；bit3 IDLE 停止；bit7 ICE 状态 |
| status[16] (`0x6c6`) | payload[39] | 用户 EEPROM 大小/代码区上限字节 |

注意：`status[13]/[14]` 还用于编程时钟参考
`program_clock_hz = (status[13]<<8 | status[14]) * handshake_baud`；
除 status[22] 外的 BSL minor 字段中，`this+0x17c` 保存完整状态字节 22
（用于旧/新擦除语义判断）。

## 6. 校准、擦除、烧写与切换波特率

以下均以 category 0x3d、`1a0=3`、`1a4=1` 为例，详细流程见
[`stc8-stc32-family.md`](stc8-stc32-family.md) §5–§6。

* **校准**：
  * BSL >= 0x74：`FUN_0043f730`，第一轮 18 字节四范围
    `0x00/0x10/0x20/0x30`，第二轮 12 对 `trim=center-7..center+4`、
    `range<<4`；间隙接受条件和重试/divider 逻辑与官方逐行一致。
  * BSL < 0x74：`FUN_0043f210`，第一轮 12 字节五计数粗测，第二轮
    3 个 trim × 4 个子范围（base 0x00/0x80）；保留 12/19 个 `0x66`
    epilogue。
  * 结果字段：`trim_frequency`、`trim_value=(adjust, range)`、
    `trim_divider`。
* **切换波特率**（`FUN_00440110` 默认分支）：
  * 包 `01 00 00 <reload_hi> <reload_lo> <residual5> <residual6> <iap>`。
  * `reload = round(program_clock_hz / (4*baud))` 的 16 位补码；
    约 24 MHz、115200 时为 `FF CC`。
  * 字节 5/6 官方不赋值，保留最后一轮校准挑战包的第 5/6 字节；
    stcgal 精确复现该残余字节。
  * `iap = FUN_0043c1f0()`；category >= 0x35 时为
    `min(63, (clock+500000)//1000000) | 0x80`（约 24 MHz -> `0x98`）。
* **擦除**（`FUN_00441320`）：
  * BSL>=0x72：`03 <arg1> <arg2> 5a a5`；BSL<0x72：`03 <arg1>`。
  * 旧 BSL（<0x73，或 0x73 minor<0x0d，或 0x74 minor<3）:
    `arg1 = ceil((size-model.code)/512) & 0xff`，`arg2=0`。
  * 新 BSL、category 0x3d（非 0x4c/0x59）：
    `code_ref=(status[16]&0xfe)*0x100`，`arg1` 为超出 `code_ref` 的
    512 字节块数，`arg2=0`；普通 512 字节对齐镜像为 `03 00 00 5a a5`。
  * 响应 8 字节 `03 <UID 7 bytes>`。
* **烧写**（`FUN_00441c90`）：
  * 64 字节块；BSL>=0x72 普通模式下全 `0xff` 块跳过。
  * category 0x3d 不置 bit4：首块 `0x22`，后续 `0x02`；STC32G12K128/
    STC32G144K246（0x4c/0x59）在 `<64 KiB` 才置 `0x10`（`0x32/0x12`）。
  * BSL 0x72..0x74 头 `[cmd, addr_hi, addr_lo, 5a, a5]`；BSL>=0x75 为
    `[cmd, addr[15:8], addr[7:0], addr[31:24], addr[23:16]]`。
  * 响应 `02 54`；数据块后不发 `0x07` finish。
* **选项包**：`04 00 00 5a a5` + 40 字节 payload，响应 `04 54`。
  旧 BSL 0x72/0x73 minor<2 的 `07` 用户密钥包未实现。

## 7. 与旧 stcgal 行为的关键差异

旧 stcgal 对 STC8H8K64U 主要存在以下问题，现已在通用 `Stc8xOption` 和
`Stc8Protocol`/`Stc8dProtocol`/`Stc8gProtocol` 中修正：

1. **RESET 脚选项位反了**：bits 反相语义需按描述符 flags 处理，
   `reset_pin_enabled=true` 应对应 opt1 bit4=1。
2. **选项编解码不完整**：旧代码仅原样复制状态字节，未处理 payload[32]
   `opt[14]` 变换、RS485/口令保护、早期 BSL bit4 异或、payload[34]
   强制 `|0x20`、status[12] 的 ICE 选项等。
3. **缺少官方选项**：现支持 `usb_isp_enabled`、`usb_ice_enabled`、
   `usb_auto_calibration`、`com_ice_port`，并由描述符表统一扩展到整个
   STC8/STC32 系列。
4. **校准流程与官方不符**：现已按 BSL<0x74 / >=0x74 选择
   `FUN_0043f210` / `FUN_0043f730`，并实现官方中心钳位、divider 搜索、
   重试、间隙条件和类别特例。
5. **误发 0x07 finish 包**：官方 `FUN_00441c90` 数据块后不发该包，
   STC8/32 协议已关闭。
6. **擦除/烧写命令位与全 FF 跳过**：已按 `FUN_00441320` 和
   `FUN_00441c90` 实现 BSL/category 相关参数、`0x10` 命令位、BSL>=0x72
   跳过全 FF 块、BSL>=0x75 烧写头和旧 BSL 短擦除包。
7. **波特率切换包**：已按 `FUN_00440110` 使用状态包编程时钟参考、正确
   重装值、残余字节 5/6 和 `FUN_0043c1f0()` IAP 字节。
8. **USB-HID 模式**：新增 `usb8` 协议，复用官方预置 trim 表 T1..T5，
   支持 64 字节 HID 报告分片、状态包选项字节重排、128 字节块烧写。

## 8. 复现分析

仓库 `doc/reverse-engineering/ghidra/`（如存在）提供过 Ghidra headless
脚本：`AddrDecomp.java`（按地址反编译函数）、`StrRefs.java`（按字符串
查找引用函数）、`FindOffsets.java`（扫描常量偏移）。典型用法：

```sh
$GHIDRA/support/analyzeHeadless /tmp/ghidra_proj stcisp \
  -import STC-ISP-v6.96S.exe -overwrite
$GHIDRA/support/analyzeHeadless /tmp/ghidra_proj stcisp \
  -process STC-ISP-v6.96S.exe -noanalysis \
  -scriptPath doc/reverse-engineering/ghidra \
  -postScript AddrDecomp.java 0x44a090 0x442420 0x445260 0x4867e0 0x4853c0 \
  -postScript FindOffsets.java 0x678 0x9c8 0x74fe8
```

本版本分析实际使用了 `/tmp/stcisp/STC-ISP-v6.96S.exe`，并通过反汇编与
脚本化协议测试核对结果；无物理 STC8/STC32 硬件，USB-HID 传输路径在
单元测试中使用 fake HID 设备验证帧格式。
