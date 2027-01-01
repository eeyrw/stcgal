# STC8H8K64U 配置写入/硬件选项逆向记录（STC-ISP v6.96S）

本文记录使用官方 `STC-ISP-v6.96S.exe`（PE 内名称 `AiCube-ISP.exe`，2026-02-12）
配合 Ghidra 12.2 对 **STC8H8K64U** 的硬件选项/配置写入流程进行逆向分析
得到的事实，以及据此对 stcgal 所做的修改。地址均为 Ghidra 中的 VA
（ImageBase = `0x00400000`；`.text/.rdata/.data` 的文件偏移 = VA - `0x400000`，
`.rsrc` 另有 `0x1000` 差值）。

> 备注：工作目录里的 `STC-ISP-v6.96S.exe` 是 0 字节占位文件；实际分析对象是从
> 同目录外层的 `stc-isp6.96s.rar` 解压出的 10,461,184 字节 PE32 程序。

## 1. 程序与关键数据结构

* 官方程序是 MFC42 GUI 程序，协议、选项、GUI 高度耦合，没有独立封装好的
  CLI 下载库；其命令行模式也只是复用同一套 GUI/配置状态机。
* 全局变量 `DAT_0058c218`（`0x58c218`）指向一个位于 WinMain 栈上的巨大主窗口/
  状态对象（下称 **outer 对象**）。
* 下载器/协议对象嵌在 outer 对象内偏移 `0x73d98` 处（下称 **app 对象**）。
  例如 `app + 0x678` 是 32 字节内部选项数组指针；在 outer 对象视角下就是
  `outer + 0x74410`（反编译中显示为 `in_ECX[0x1d104]`）。
* 硬件选项页面对象嵌在 `outer + 0x8f4`（下称 **option page**）。
  option page 的 16 字节“当前选项块”位于 `+0xd4`，即 `outer + 0x9c8`
  （Ghidra 中 `in_ECX[0x272..0x275]` 四个 dword）。
* app 对象构造 `FUN_0043ac20` 分配 app 用缓冲区；其中 `app+0x678` 指向
  `operator_new(0x20)` 得到的 32 字节内部选项数组；`FUN_0043ae10` 初始化为
  `0xff`。该数组前 16 字节来自 option page 的 16 字节块，后 3 字节
  `opt[0x10..0x12]` 是 RS485 相关辅助字节（见 §5）。

### 1.1 型号表

`.rdata` 中型号记录为 32 字节：

| 偏移 | 含义 |
|---|---|
| +0x00 | flags（dword） |
| +0x04 | 型号名字符串指针 |
| +0x08 | u16 magic |
| +0x0c | u32 code flash 大小 |
| +0x10 | u32 eeprom 大小 |
| +0x18 | u32 total flash 大小 |

STC8H8K64U 的记录位于文件偏移 `0xfea90`（VA `0x4fea90`）：

* name = `STC8H8K64U`
* magic = `0xf784`
* code = `0xfe00` = 65024
* eeprom = `0x200` = 512
* total = `0x10000` = 65536
* flags = `0x1ec2db`
  * `(flags >> 15) & 0xff = 0x3d`：**选项/状态解析类别 = 0x3d**
  * `flags & 8 != 0`：payload 字节 39 使用内部 `opt[3]`（EEPROM/Code 划分字节）
  * `flags & 2 != 0`：影响 LVD 档位列表选择（见 §4）

同表还能看到 STC-ISP 6.96S 新增/改名的型号（可用于后续更新 models.py），例如：

* `STC32G144K246`: magic `0xf8d1`, flags `0x2cd2db`, code/total `0x3d800` (251904)
* `AI8051U-34K64`: magic `0x78b4`, flags `0x2c52db`, code `0x10000`
* `STC8051U-34K64`: magic `0xf8b4`
* `AI8H8K64U`: magic `0x7784`（STC8H8K64U 的 AI 别名，选项布局同 `0xf784`）
* 大量 `AI8*` / `AI32*` / `AI15H*` / `AI12H*` 别名记录

## 2. 配置写入流程（从 GUI 到串口数据包）

关键函数（均在 `.text`）：

| 函数 | 作用 |
|---|---|
| `FUN_004b3560` | “下载/编程”按钮入口：调用 `FUN_004867e0(1)` 从 GUI 控件收集选项写入 `outer+0x9c8`，备份到 `outer+0x74fe8`，再启动下载线程 |
| `FUN_004867e0` | 通用“GUI 控件 <-> option page 16 字节选项块”映射器；参数 1 = 控件 -> 字节，参数 0 = 字节 -> 控件 |
| `FUN_004853c0` | 根据型号类别 `[outer+0x75158]` 返回选项描述符表地址/条目数；0x3d -> VA `0x5191f8`，0x15 (21) 条 |
| `FUN_004b7f90` | 下载线程/主流程包装：把 `outer+0x9c8` 的 16 字节复制到 `app+0x678` 的前 16 字节，设置 `opt[0x10]=0xff` 并根据 RS485 控件改写 `opt[0x10..0x12]` |
| `FUN_0044ce40` / `0044b0b0` / `0044c0a0` | UART/下载执行流程（UART、USB 等分支） |
| `FUN_0043cc40` | 解析状态包（把状态包复制到 `this+0x620`，解析 BSL 版本、型号等） |
| `FUN_00445260` | 类别 0x3d 的状态包选项回读/打印解析器（确认状态包里原始选项字节含义） |
| `FUN_00442420` | 组装并发送选项包；对类别 0x3d 走 default 分支，调用 `FUN_0044a090` 生成 40 字节选项 payload |
| `FUN_0044a090` | **STC8H8K64U 的 40 字节选项 payload 构造器**（核心，见 §3） |

### 2.1 选项包帧格式

对 `BSL >= 0x72`（STC8H8K64U 为 7.4.x/7.3.x 等，满足）：

```
04 00 00 5a a5 <40 字节 payload>
```

`FUN_00442420` 在 default 分支中：
* 清空/初始化发送缓冲
* 发送 `04 00 00 5a a5` + `FUN_0044a090()` 返回的 40 字节
* 等待 MCU 响应 `04 54`（或检查低 4 位等）
* 若 `opt[15] & 0x80`（“Program OR” 勾选）在某些流程分支中还会再次发送选项包
  （见 `FUN_0044ce40` 对 `opt+0xf & 0x80` 的判断）

## 3. 40 字节选项 payload（FUN_0044a090，类别 0x3d）

`FUN_0044a090` 先把 40 字节输出缓冲区全部置 `0xff`，然后对 STC8H8K64U
（`uVar3 = flags & 0x7f8000 = 0x1e8000`，属于代码中的第三分支）写入：

| payload 偏移 | 值 | 说明 |
|---|---|---|
| 1 | `opt[0x11]` | RS485 RxPin 选择数据，默认 0xff |
| 3 | `((~opt[0x10]) & 2) << 3` | 默认 0；bit4 表示 RS485 RxPin 选择==0 |
| 6 | `((~opt[0x10]) & 4) << 2` | 默认 0；bit4 表示 RS485 TxPin 选择==0 |
| 7 | `opt[0x12]` | RS485 TxPin 选择数据，默认 0xff |
| 21 | `opt[10]` | 默认 0xff |
| 22 | 用户密钥长度（`this+0xf14`） | 无密钥时为 0 |
| 24..27 | 目标频率（大端 u32，`this+0x118`） | 与 stcgal 的 `trim_frequency` 一致 |
| 28 | `this+0x6b2` | trim 调整值低字节（对应 stcgal `trim_value[0]`） |
| 29 | `this+0x6b3` | trim range（对应 `trim_value[1]`） |
| 30 | `this+0x6b4` | trim divider（对应 stcgal `trim_divider`） |
| 31 | `opt[0xd]` | 默认 0xff |
| 32 | `((opt[0xe] | 0xec) ^ 0x02)`，再按条件清 bit2/bit3 | 见下 |
| 33 | 0xff | |
| 34 | `opt[4] | 0x20` | `opt[4]` 默认 0xff -> 0xff |
| 35 | `opt[5]` | USB-ICE/COM-ICE/USB 自动校准 |
| 36 | `opt[0]` | POR 延时/UART1 重映射/振荡器增益 |
| 37 | `opt[1] ^ (0x10 if bsl_version < 0x74 else 0)` | 早期 BSL 对 RESET 引脚选项位取反 |
| 38 | `opt[2] | 0x80`（UART 传输；`dc==6` 时改为 `opt[2] & 0x7f`） | WDT 选项；`dc` 是传输/工具模式（`this+0xdc`，UART 默认 1） |
| 39 | `opt[3]`，若 `(flags & 8) == 0` 则 0xff | STC8H8K64U `flags&8 != 0`，所以为 `opt[3]` |

其中 payload[32]：

```
b = ((opt[0xe] | 0xec) ^ 0x02)
if (opt[0x10] & 1) == 0: b &= ~0x04   # RS485 控制使能位
# 若配置了用户密钥/口令（flag+0xf0c 非零且 keylen+0xf14 非零）：b &= ~0x08
```

`dc==8`（另一种工具/USB 模式）还会把 payload[34] 的 bit5 清零；`dc==6` 时
payload[38] 不强制 |0x80。stcgal 目前走 UART 路径（dc=1），因此使用上表默认行为。

## 4. 选项描述符表（类别 0x3d，VA 0x5191f8，共 0x15 条）

每条 8 字节：`u16 逻辑控件ID; u16 类型; u8 opt字节索引; u8 mask; u8 未知; u8 flags`。
逻辑控件ID通过表 `0x555a90`（每条 16 字节，首 dword 为真实对话框控件ID）映射到
对话控件；控件提示/标签来自帮助表（记录 20 字节：`u32 id + 4 个字符串指针`）。
`flags`：bit0 = 反相（invert），bit1 = 下拉框（combo；用 CB_GETCURSEL 或
CB_GETITEMDATA 读值），bit2 未在该函数中使用。

`FUN_004867e0` 写入算法：checkbox 值(0/1)或 combo 值左移对齐到 mask 最低位；
若 flags&1 则 `^= mask`；然后 `opt[idx] = (opt[idx] & ~mask) | value`。

| # | 逻辑ID | 真实控件 | 帮助ID/含义 | opt 字节/位 | flags | 语义 / stcgal 选项 |
|---|---|---|---|---|---|---|
| 0 | 0x54 | 0x60f | 0x887 Program OR / OR programming control | opt[15] bit7 | 0x04 | 工具流程控制，不进入 payload；未暴露 |
| 1 | 0x62 | 0x453 | 0xa0c Trim IRC Mode（Always trim / preset / last trim） | opt[15] bit5-6 | 0x07 inv combo | PC 侧调频策略，不进入 payload；stcgal 有自己的 trim 流程 |
| 2 | 0x00 | 0x415 | 0x880 Input IRC frequency | idx=255 | 0x04 | GUI 频率输入，不是选项字节 |
| 3 | 0x25 | 0x605 | 0x897 Oscillator high gain | opt[0] bit1 | 0x04 | `clock_gain`（high=1） |
| 4 | 0x45 | 0x423 | 0x8b3 Set user EEPROM size | opt[3] bit0-7 | 0x06 combo | `program_eeprom_split`（item data = code 大小/256，见下） |
| 5 | 0x07 | 0x60d | 0x885 Enable longer power-on-reset latency | opt[0] bit7 | 0x04 | `por_reset_delay`（long=1） |
| 6 | 0x09 | 0x612 | 0x878 RESET pin used as I/O port | opt[1] bit4 | 0x05 inv | `reset_pin_enabled`：bit4=1 表示复位脚；勾选 I/O 时为 0 |
| 7 | 0x0b | 0x613 | 0x88b Enable Low-Voltage reset | opt[1] bit6 | 0x05 inv | `low_voltage_reset`：bit6=0 时使能低压复位 |
| 8 | 0x0d | 0x41b | 0x88d LVD detect level | opt[1] bit0-1 | 0x07 inv combo | `low_voltage_threshold`：UI 索引 0..3 = 2.0/2.4/2.7/3.0V；写入位 = 3-index（反相） |
| 9 | 0x11 | 0x615 | 0x88f Hardware enable WDT after power-on-reset | opt[2] bit5 | 0x05 inv | `watchdog_por_enabled`：bit5=0 使能 |
| 10 | 0x13 | 0x41d | 0x890 Watch-Dog-Timer prescaler | opt[2] bit0-2 | 0x06 combo | `watchdog_prescale`：索引 n -> 2^(n+1) |
| 11 | 0x15 | 0x616 | 0x892 WDT stop count while MCU in idle mode | opt[2] bit3 | 0x05 inv | `watchdog_stop_idle`：bit3=0 表示空闲停止 |
| 12 | 0x17 | 0x602 | 0x894 Erase all EEPROM data next time program code | opt[14] bit1 | 0x05 inv | `eeprom_erase_enabled`：勾选清 bit1 -> payload bit1=1 |
| 13 | 0x41 | 0x61f | 0x8ab Switch UART1 [RxD,TxD] P3.0/P3.1 -> P3.6/P3.7 | opt[0] bit6 | 0x00 | `uart1_remap` |
| 14 | 0x4e | 0x418 | 0x8b0 Select COM-ICE port | opt[5] bit6-7 | 0x02 combo | `com_ice_port`（0..3） |
| 15 | 0x4a | 0x621 | 0x8ad Enable USB-ICE function | opt[5] bit5 | 0x01 inv | `usb_ice_enabled`：bit5=0 表示 USB-ICE |
| 16 | 0x4c | 0x623 | 0x8af Enable USB auto calibration | opt[5] bit0 | 0x00 | `usb_auto_calibration` |
| 17 | 0x5e | 0x674 | 0x9a0 Enable USB-ISP mode for next download | opt[14] bit4 | 0x00 | `usb_isp_enabled` |
| 18 | 0x05 | 0x603 | 0x895 Next time can program only when P3.2&&P3.3 LOW | opt[14] bit0 | 0x05 inv | `bsl_pindetect_enabled`（True=需要检测/拉低） |
| 19 | 0x3b | 0x425 | 0x8a4 Fill data to space area | idx=255 | 0x06 combo | GUI 填充选项，不是选项字节 |
| 20 | 0x60 | 0x675 | 0x9a1 Reserved target area to FF automatically | opt[15] bit2 | 0x00 | 工具动作，不进入 payload |

### 4.1 下拉框取值细节

* **LVD 档位**（控件 0x41b）：列表来自表 `0x5520cc + index*65*4`；对
  STC8H8K64U（类别 0x3d，flags&2）列表索引 21，顺序为
  `["2.00 V", "2.40 V", "2.70 V", "3.00 V"]`。因为 flags 反相，combo 索引
  0..3 写入 opt[1] bit0-1 的值是 `3,2,1,0`。状态包解析函数 `FUN_00445260`
  用表 `0x553620..0x55362c` 反向显示：bit 0 -> 3.00V，bit 1 -> 2.70V，
  bit 2 -> 2.40V，bit 3 -> 2.00V。也就是说**硬件选项编码与 STC8H 手册
  RSTCFG 寄存器 LVDS 位定义方向相反**（手册：00=2.0V..11=3.0V；这里选项
  位 0=3.0V..3=2.0V）。stcgal 的 `low_voltage_threshold` 0..3 语义仍保持为
  0=2.0V、1=2.4V、2=2.7V、3=3.0V。
* **用户 EEPROM 大小/代码区上限**（控件 0x423）：代码 `0x486163` 循环从总容量
  开始每步减 0x200 生成标签，CB_SETITEMDATA 写入的 item data 初值 0、每步 +2，
  即 item data = code_flash / 256（偶数 0..254），标签从 64.0K 到 0.5K。对
  STC8H8K64U（total=65536）：code=65024（63.5K, 默认）时 item data = `0xFE`，
  对应 status[16] / payload[39] = `0xFE`，与 stcgal `program_eeprom_split=65024`
  一致。
* **WDT 预分频**（控件 0x41d）：combo 选中索引 0..7 直接写入 opt[2] bit0-2，
  WDT 预分频 = 2^(index+1)（状态回读也是 `2^((bits&7)+1)`）。
* **COM-ICE 端口**（控件 0x418）：选中索引 0..3 写入 opt[5] bit6-7；状态解析
  在 status[12] bit5=1 时打印 `ICE using COM port [...]`，bit5=0 打印
  `Enable USB-ICE function`（bit5=0 对应 USB-ICE 勾选）。
* **RS485 辅助字节**（opt[0x10..0x12]）：来自主界面 RS485 子对话框控件
  0x630（RS485 控制使能）及 RxPin/TxPin 下拉框（`FUN_004c8ff0` 取
  CB_GETITEMDATA）；`FUN_004b7f90` 默认 `opt[0x10]=0xff`，若勾选 RS485 控制：
  清 bit0，RxPin/TxPin 索引为 0 时清 bit1/bit2，并把索引写入 opt[0x11]/opt[0x12]。
  默认未勾选时 payload[1]=0xff, [3]=0, [6]=0, [7]=0xff，正好与旧 stcgal
  硬编码的默认值一致。

## 5. 状态包原始选项字节的含义（FUN_00445260 / 0x6bf..0x6c6）

状态包在 `this+0x6b6`，对应选项的字节：

| 状态包偏移 | 对应 payload 字节 | 状态解析函数中的消息/含义 |
|---|---|---|
| status[9] (0x6bf) | payload[32] | bit0 -> 0x5246/0x5245 P3.2/P3.3 需同时为低 / 不检测；bit1 -> 0x5239/0x5238 擦除/不擦除用户 EEPROM；bit2 -> 0x5251/0x5250 下次用 IO 控制 485 / 不控制 485；bit3 -> 0x5253/0x5252 需要/不需要检查用户口令；bit4 对应 USB-ISP（帮助 0x9a0）；bit5-7 通常为 1 |
| status[10] (0x6c0) | payload[36] | bit1 -> 0x5227/0x5228 振荡器增益 HIGH/LOW；bit7 -> 0x5240/0x523f 额外上电复位延时/普通延时；bit6 对应 UART1 重映射（帮助 0x8ab） |
| status[11] (0x6c1) | payload[37] | bit4 -> 0x5241/0x5242 RESET 脚/IO（注意早期 BSL<7.4 时 payload 需异或 0x10）；bit6 -> 0x5248/0x5247 低压时中断/复位；bit0-1 为 LVD 档位（编码反向，0=3.00V..3=2.00V，消息 0x5249） |
| status[12] (0x6c2) | payload[35] | bit5 -> 0x5260 USB-ICE 使能（bit5=0）或 0x525f COM-ICE（bit5=1）；bit6-7 选择 COM-ICE 端口；bit0 USB 自动校准 |
| status[15] (0x6c5) | payload[38] | bit5 -> 0x522c/0x522b 上电硬件使能/不使能 WDT；bit0-2 WDT 预分频（0x522d）；bit3 -> 0x522f/0x522e 空闲停止/继续计数；bit7 -> 0x525d/0x525e ICE 功能 disabled/enabled 显示 |
| status[16] (0x6c6) | payload[39] | 用户 EEPROM 大小/代码区上限字节；解析器用 `model.total - byte*256` 显示 EEPROM 大小 |

常见默认示例（文档里 STC8A 协议 trace 的选项字节，格式与 STC8H8K64U 相同）：
`status[9..12]=FD 8B BF FF, status[15..16]=F7 FE`；在 22.1184MHz、trim
`5D 02`、divider=1 时，旧 stcgal 与官方默认 payload 都是：

```
FFFFFF00FFFF00FFFFFFFFFFFFFFFFFFFFFFFFFFFFFF00FF01518000 5D0201 FF FD FF FF FF 8B BF F7 FE
```

（上例频率为 0x01518000=22118400；旧文档 trace 里 0x01516D40 是实际测量值。）

## 6. 与手册（STC8H-cn.pdf）对照

* 手册 §6.3.3 RSTCFG：bit6 ENLVR（1=使能低压复位）、bit4 P54RST
  （1=RST 脚用作复位脚）、bit1:0 LVDS（手册寄存器值 00=2.0V,01=2.4V,
  10=2.7V,11=3.0V）。官方 STC-ISP 选项位对 ENLVR/P54RST 的勾选做了反相
  （见描述符 flags invert），但最终写进选项字节的值与状态回读一致；
  LVD 档位的选项字节编码与手册 RSTCFG 寄存器位方向相反，以官方 exe 行为为准。
* 手册说明 STC8H 系列复位脚电平极性与 STC8A/8F 相反；官方 exe 中
  `FUN_0044a090` 还专门对 BSL<7.4 的 STC8H8K64U 做 payload[37] bit4 异或，
  说明早期固件的该选项位也有反向 quirk。
* 手册提到 STC8H8K64U-B/C/D 支持 USB ISP（硬件 USB，USB-HID 协议，不能动态
  调 IRC，只能选内部预置频率）；官方 exe 的 USB 分支会在 `dc==6` 时改变
  payload[38] 的 bit7 处理，stcgal 当前仅实现 UART 路径，因此沿用 UART 分支。

## 7. 旧 stcgal 的问题与本次修改

1. **RESET 脚选项位反了**：旧 `Stc8Option` 用 `not bool(bit4)` 表示
   `reset_pin_enabled`，但官方描述符（类别 0x3d，控件 0x612，flags 0x05
   invert）表明：勾选“RESET pin used as I/O port”=1 -> opt[1] bit4=0；
   不勾选（复位脚）=0 -> bit4=1。因此 bit4=1 才是复位脚使能。旧的写选项
   `-o reset_pin_enabled=true` 会清掉 bit4，实际关闭复位脚。
   *注：旧类别（如 STC8A 类别 0x2f）描述符 flags=0x04 无反相，旧
   `Stc8Option` 对旧型号不一定错，因此本次只为 STC8H8K64U 新建独立选项类，
   不改动旧型号行为。*
2. **缺少 STC8H8K64U 选项字节解码/编码模型**：旧代码直接把 status[9/10/11/15/16]
   原样塞进 payload[32/36/37/38/39]，只对“不改选项”的默认情况碰巧正确；
   没有处理 opt[14] 变换、早期 BSL 的 bit4 异或、payload[35](status[12])、
   payload[34] 的强制 bit5、RS485/口令保护位保留等。
3. **缺少官方支持的选项**：新增
   `usb_isp_enabled`、`usb_ice_enabled`、`usb_auto_calibration`、`com_ice_port`。
   同时把原来错误的 `reset_pin_enabled` 语义按官方修正。
4. 旧代码还暴露了若干官方 STC8H8K64U 描述符里没有的选项
   （`rstout_por_state`、`uart2_passthrough`、`uart2_pin_mode`、
   `epwm_open_drain` 等属于其它 STC8 型号/旧类别），STC8H8K64U 新选项类不再
   暴露这些字段，但底层未涉及字节会被保留。
5. 修复 `BaseOption.get_option()` 调用 getter 时多传 `name` 参数的 bug
   （该函数原本不可用）。

### 实现位置

* `stcgal/options.py`: 新增 `Stc8h8k64uOption`，内部维护 19 字节 STC-ISP
  内部选项数组 `opt[0..18]`，从状态包解码，并实现官方描述符对应的 getter/setter。
* `stcgal/protocols.py`:
  * `Stc8Protocol.initialize_options()`：当 `model.magic == 0xf784` 时使用
    `Stc8h8k64uOption(status_packet)`。
  * `Stc8Protocol.build_options_stc8h8k64u()`：逐行移植官方
    `FUN_0044a090` 的 STC8H8K64U 分支；`Stc8Protocol.build_options()` 和
    `Stc8dProtocol.build_options()` 在检测到该选项类型时调用它。
* 保留的原始状态位：未暴露的 `opt[4]/opt[10]/opt[13]` 保持 0xff；
  `opt[13]/opt[10]` 如需从配置/状态扩展可继续在选项中加字段；
  `password_protected` 与 `opt[16]` 的 RS485 控制位由状态包反推保留，
  避免 stcgal 写选项时误改口令检查/RS485 控制位。
* `stcgal/models.py` 增加官方 6.96S 中的 `AI8H8K64U`（magic `0x7784`，与
  STC8H8K64U 同尺寸）别名；`StcAutoProtocol` 增加 `AI8H` 匹配。
* 测试：`tests/test_stc8h8k64u_options.py`。

## 8. 复现 Ghidra 分析

`doc/reverse-engineering/ghidra/` 放了本次使用的 Ghidra headless 脚本：

* `AddrDecomp.java`：按地址反编译所在函数，用于 `FUN_0044a090`、`FUN_004867e0` 等
* `StrRefs.java`：按字符串子串查找数据引用并反编译引用函数
* `FindOffsets.java`：扫描指令中的常量偏移，用于定位 `app+0x678`、`outer+0x9c8` 等

示例命令：

```
$GHIDRA/support/analyzeHeadless /tmp/ghidra_proj stcisp \
  -import STC-ISP-v6.96S.exe -overwrite
$GHIDRA/support/analyzeHeadless /tmp/ghidra_proj stcisp \
  -process STC-ISP-v6.96S.exe -noanalysis \
  -scriptPath doc/reverse-engineering/ghidra \
  -postScript AddrDecomp.java 0x44a090 0x442420 0x445260 0x4867e0 0x4853c0 \
  -postScript FindOffsets.java 0x678 0x9c8 0x74fe8
```
