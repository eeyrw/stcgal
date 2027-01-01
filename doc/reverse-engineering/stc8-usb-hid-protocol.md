# STC8 / STC32 USB-HID ISP 协议（STC USB Writer，STC-ISP v6.96S）

本文记录官方 `STC-ISP-v6.96S.exe` 中内置硬件 USB ISP（“USB(HID)模式”，
设备管理器显示为 `STC USB-ISP` / `STC USB Writer`，VID:PID `34bf:1001`）
的传输与命令流程，以及据此在 stcgal 中实现的 `usb8` 协议
（`StcUsb8Protocol`）。地址均为 PE32 ImageBase `0x00400000` 下的 VA。
STC8/STC32 UART 通用协议见
[`stc8-stc32-family.md`](stc8-stc32-family.md)。

## 目录

1. [设备与传输](#1-设备与传输)
2. [连接与状态包重排](#2-连接与状态包重排fun_0044b0b0)
3. [握手、擦除、烧写、选项、退出](#3-握手擦除烧写选项退出)
4. [相关但不同的官方 USB 路径](#4-相关但不同的官方-usb-路径)
5. [stcgal 实现与限制](#5-stcgal-实现与限制)
6. [验证方式](#6-验证方式)

## 1. 设备与传输

* 官方在设备扫描/连接列表中把 VID `0x34bf`、PID `0x1001` 标为
  `(HID%d) USB-Writer`；字符串资源也写明 `VID:34BF, PID (ISP:1001,
  ICE:1002)`。
* 传输实现为 HID 类设备，接口 1 个，HID 报告 64 字节，无 Report ID
  （描述符长度 23；中断端点 64 字节 IN/OUT）。hidapi 在写入时要求首字节
  为 Report ID `0x00`，随后才是 64 字节报告数据。
* 应用层仍然是标准 STC 帧：
  `46 b9 6a <size_hi> <size_lo> <payload...> <checksum_hi> <checksum_lo> 16`
  其中 `size = len(payload) + 6`，校验和为从 `0x6a` 开始到 payload 结束的
  16 位累加和（大端）。响应方向字节为 `0x68`。
* 一个 STC 帧可以跨多个 64 字节 HID 报告连续发送，最后一个报告补 `0x00`；
  响应始终在一个 64 字节报告内（状态包 payload 最长 56 字节）。
* 关键函数：
  * `FUN_0044a5c0` / `FUN_004dfbb0`：用 `SetupDiGetClassDevs(HID GUID)`、
    `HidD_GetAttributes` 匹配 VID/PID，`HidD_GetPreparsedData` +
    `HidP_GetCaps` 取得输入/输出报告长度，`HidD_SetNumInputBuffers(0x200)`。
  * `FUN_0044a6e0`：构造 `46 b9 6a ... 16` 帧并按 64 字节 HID 报告分片
    写入（Windows `WriteFile` 缓冲区首字节为 Report ID 0）。
  * `FUN_0044a600`：读取 64 字节 HID 报告，检查 `46 b9 68 00 <size> ...`
    与 16 位校验和 / `0x16`，把 payload 复制到状态缓冲区。
  * `FUN_0044b0b0`：USB(HID) 模式完整下载流程。

## 2. 连接与状态包重排（FUN_0044b0b0）

1. 发送命令 `0x00`（payload 长度 1：`00`），读取状态包。要求响应
   `payload[0] == 0x00`。状态包其余布局与 UART STC8 状态包一致（频率在
   `[1:5]`、BSL 版本在 `[17]`/`[22]`、型号 magic 在 `[20:22]`），但
   **选项字节在 HID 状态包中的位置不同**：
   * HID 状态包在 `status[13]`、`status[14]` 上报选项字节 0/1（即
     `opt0 = payload[36]`、`opt1 = payload[37]`）。
   * 官方在进入通用状态解析前把 `status[13] -> status[10]`，并把
     `status[14] -> status[11]`；对 category `0x4c/0x54/0x58/0x59`
     （Group C）则写 `status[8]`。
   * 随后把 `status[13]/[14]` 覆盖为 `24000000 / handshake_baud` 的
     16 位大端值（默认握手 2400 baud -> `0x2710`）；通用解析器据此算出
     `[0x114] = 24 MHz`。
2. HID 模式不做动态 IRC 校准。频率/trim 选择使用官方预置表：
   * `FUN_0043d580` 根据型号 flags (`(flags & 0x3000) != 0x1000` 与
     `(flags & 0x4000) == 0`) 和 `flags & 0x7f8000` 选择 5 张表之一
     （T1..T5，见 `stcgal/stc8meta.py` `PRESET_TRIM_TABLES`）。表项为
     `(基准频率, 状态包 trim 字节偏移)`。
   * 按 `基准频率 / 目标频率` 取整数 `divider`（1..255，误差 <0.005），
     取第一个匹配表项；trim adjust 从状态包该偏移读取。
   * BSL >= 0x74 使用 `FUN_0043da10` 新路径，`trim_range` 对 T2/T3 在
     35 MHz 以下为 `0x20`、以上为 `0x30`；T4/T5 在 33 MHz 以下为 `0x10`、
     以上为 `0x20`；T2/T3 表项索引 >=2 且 BSL minor>=8 时再用状态字节 50
     的位选择 `0x20/0x30`。T1 未初始化新路径字段，BSL>=0x74 会报错。
   * BSL 7.3.12+ 使用旧路径：T2/T3/T1 从表项索引读 trim，range 在低于
     27 MHz 时为 `0x80`、否则 `0x00`；T4/T5 未初始化该路径字段会报错。
   * 更老 BSL 回退 `FUN_0043d430`：直接沿用状态包当前频率 `status[1:5]`
     和 trim `status[5:7]`。
   * 选项负载中的频率字段使用上表算出的目标频率（`基准频率 / divider`），
     trim 三字节为 `(adjust, range, divider)`。

## 3. 握手、擦除、烧写、选项、退出

1. **握手**：
   * 命令 `0x01`，payload 8 字节：
     `01 00 00 00 00 00 00 80`；响应必须为 1 字节 `01`。
   * 命令 `0x05`，payload 5 字节：`05 00 00 5a a5`（如配置用户密钥则
     追加数据）；成功响应 1 字节 `05`；2 字节响应 `0e`/`0f` 表示口令/
     锁定错误。官方无 UART 的波特率切换步骤。
2. **擦除**：
   * 命令 `0x03`，payload 5 字节：
     `03 <arg1> <arg2> 5a a5`；响应必须为 8 字节：
     `03 <UID 7 bytes>`。
   * 擦除参数：
     * 旧 BSL（<7.3.13 或 7.4.0..7.4.2）：`arg1 = ceil((镜像大小 -
       型号 code 区大小)/512)`，`arg2=0`。
     * 新 BSL 且型号 category 不是 `0x4c`/`0x59`：
       `code_ref = (status[16] & 0xfe) * 256`，同样计算超出 code 区的
       512 字节块数写入 `arg1`，`arg2=0`。
     * 新 BSL 且型号 category 为 `0x4c`/`0x59`（STC32G 大容量）：
       官方 `FUN_00448e70(0,1)` 返回镜像缓冲区开头连续 `0xff` 的字节数
       （即线性 HEX 映射到 Flash 窗口后代码起始偏移）；`arg1/arg2` 为
       `((leading_ff & 0xfffe00) >> 8)` 的 16 位大端。
3. **烧写**：
   * 块大小固定 **128 字节**；整块全为 `0xff` 时跳过发送。
   * 命令字节：
     `base=0x22`；偏移 0 置 bit5（`0x32`），其余清 bit5；偏移 <64 KiB
     置 bit4（得到 `0x12`），偏移 >=64 KiB 或 `dc==7` 清 bit4（得到
     `0x02`）。
   * BSL < 0x75 包头 5 字节：
     `[cmd, offset>>8, offset&0xff, 0x5a, 0xa5]`。
   * BSL >= 0x75 包头 5 字节：
     `[cmd, (offset>>8)&0xff, offset&0xff, (offset>>24)&0xff,
     (offset>>16)&0xff]`（与 UART 路径相同）。
   * 响应 2 字节：`[(cmd & 0x0f), 0x54]`（低 4 位恒为 2）。
   * 数据块之后**不发** `0x07` finish 包。
4. **选项**：
   * 命令 `0x04`，payload：
     `04 00 00 5a a5` + `FUN_0044a090` 生成的 40/41 字节选项负载
     （布局与 UART 相同，频率/trim 来自第 2 节的预置表计算）。
   * 响应 2 字节：`04 54`。
   * 若配置了用户密钥（`this+0xf0c != 0 && this+0xf14 != 0`），官方会在
     选项后发送命令 `0x07` + 密钥数据；stcgal 不实现用户密钥。
5. **退出**：
   * 发送命令 `0xff`（payload 1 字节 `ff`），等待 50 ms，关闭 HID 设备，
     不读取响应。
6. 其他官方仅用于特殊工具模式的分支未实现：
   * 擦除后若 `this+0x2e != 0` 发送的 `0x26/0x06` 4×64 字节数据块。
   * `dc==7`（AP/工具）相关命令位。

## 4. 相关但不同的官方 USB 路径

`STC-ISP v6.96S` 还有两条容易混淆的路径，均不是内置 STC USB Writer
(34bf:1001) 的 HID ISP：

* `FUN_0044ce40`（USB-CDC/串口模式）遇到 PID `ff11` 时直接用
  `FUN_0044a5c0` 打开 HID，使用 64 字节报告中带 `5a` 头的分段协议
  （`FUN_0044a950`，子命令 `0x40..0x4d`）；遇到 PID
  `1003/1004/1005/ff09/ff0f` 时打开 HID 接口并用 `0x5a` 分段承载普通
  46 b9 帧（字符 `this+0x25 = 1`）。这些是 USB-CDC/复合设备的辅助 HID
  接口，不是 `34bf:1001` 的 STC USB Writer 协议。
* `FUN_0044c0a0` 通过 `\\.\usbscan%d` + `DeviceIoControl(0x80002018 /
  0x80002024)` 的专用驱动路径，20 字节请求头，16 字节烧写块；用于
  官方 USB 下载器/调试器硬件，不是 MCU 内置 USB-HID BSL。

## 5. stcgal 实现与限制

* `StcUsb8Protocol` 继承 `Stc8dProtocol`，复用 `Stc8xOption` 的通用
  选项/状态解析及 40/41 字节负载构造器；协议名 `-P usb8`（命令行
  `-t` 在 USB-HID 下按频率选择预置 trim，省略 `-t` 时沿用状态包当前
  频率/trim）。
* 传输优先使用 hidapi（`import hid`，支持 cython-hidapi / pyhidapi），
  没有 hidapi 时回退到 pyusb 的中断端点。Linux 需要相应的 udev 权限：
  * hidapi/hidraw：`KERNEL=="hidraw*", ATTRS{idVendor}=="34bf",
    ATTRS{idProduct}=="1001", MODE="666"`
  * pyusb：`SUBSYSTEM=="usb", ATTR{idVendor}=="34bf",
    ATTR{idProduct}=="1001", MODE="666"`
* 官方没有动态校准；`-t` 只能使用预置表能够通过整数分频得到的频率
  （例如 STC8H8K64U/T3：24 MHz、12 MHz、40 MHz 等），不支持的频率会
  在 `initialize_status` 报错。
* 未实现：用户密钥 `07` 包、`0x26/0x06` 数据块、USB-CDC 复合 HID
  `0x5a` 分段协议、`usbscan` 专用驱动路径、`dc==7` 工具模式。


## 6. 验证方式

* 协议帧、状态包重排、预置 trim 表选择、256 字节分支逻辑均通过
  `STC-ISP-v6.96S.exe` 反汇编/反编译核对。
* `tests/test_usb8_hid.py` 使用 fake HID 设备验证：64 字节报告分片、
  长帧跨报告发送、帧头/长度/校验和/结尾、状态包变换、预设 trim 选择
  与错误、BSL minor 字节、10 ms 握手时序、擦除参数、128 字节烧写块、
  全 FF 跳过、命令位与 BSL>=0x75 头、选项包和退出命令。
* 当前环境没有实体 STC8/STC32 USB-HID 硬件，且测试虚拟环境未安装
  `hidapi`，因此 hidapi 打开/读写路径只通过 fake 设备对象验证，pyusb
  回退路径通过代码审查验证。
