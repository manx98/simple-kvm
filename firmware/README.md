# Simple KVM · CH32X033F8P6 固件

| 镜像 | 接口和职责 |
|---|---|
| U1 · `u1-hid` | J2 USB-C 独立键鼠设备：EP1 IN 键盘、EP2 IN 相对鼠标（兼容 Boot/Report），EP3 IN 绝对坐标鼠标（0–32767，含滚轮与按键）。由 J1 供电，J2 自供电描述符且不从 J2 取电。固件不检测 J2 VBUS：U1 工作时可使能 D+ 上拉，只接已上电的目标主机。 |
| U2 · `u2-controller` | J1 USB-C 控制设备：Vendor HID，EP1 IN、EP2 OUT 各 64 B，支持 EP0 SET_REPORT；SPI 主机、SSD1306 和 RS2227XN。J1 描述符预算仍为 100 mA，包含主板与直连 J5 的全部负载。 |

**这是首板验证版本，尚未烧录或实物枚举。** 上述电流为描述符预算，不是实测。未提供自有 USB 标识时，默认产物不会连接 USB。

## 构建与验证

在项目根目录操作。DevGo 已有本地工具链与 SDK 缓存；新环境才需要前两步。不会写系统目录、检测调试器或自动烧录。

```sh
# 新环境：需要 git、GNU make、宿主 cc、sha256sum 和 RISC-V embedded GCC。
make -C firmware sdk
# 仅 Ubuntu 24.04 amd64，若没有交叉编译器可选用这一行。
bash firmware/ch32/setup-gcc-ubuntu.sh

bash scripts/test.sh
make -C firmware test
make -C firmware check
```

- `test` 在本机模拟 USBFS 令牌、配置/复位/挂起、HID 请求、DMA 帧边界、端点背压、断路和超时。试验标识仅在本机测试进程中定义，不进入目标固件。
- 只读 U 盘跨芯片数据按 128 字节分块。U1 校验分片发布记录后准备回包；U2 确认序号、地址和 CRC32 再交给 USB。启用分块读取要成对更新 U1 应用和 U2 固件，同一镜像的 U1 引导区和 U 盘文件不需要重写。
- `check` 用真实启动、链接和板级代码构建两颗 MCU 的 ELF / MAP，位于 `firmware/.build/check/`。VID/PID 为 0，USB 不上拉，不要当作可枚举固件烧录。
- 如已分配合法标识，将下方三个环境变量设为十六进制值（带 0x 前缀），两个 PID 必须非零且不同。`images` 在 `firmware/.build/images/` 生成 ELF、MAP、BIN、HEX、SHA256SUMS。可选 `OLED_ADDR=0x3d`，默认 0x3c。
- 自备工具链可传 `CROSS=/path/to/riscv-none-elf-`，SDK 可传 `SDK=/path/to/ch32x035/EVT/EXAM`。编译前核验 `ch32/sdk.sha256`。目标为 RV32IMAC + Zicsr、ILP32、48 MHz HSI、62 KiB Flash / 20 KiB SRAM，EVT 预留 2 KiB 栈。无 libc、RTOS、下载器或示例按键发生器。

```sh
make -C firmware images VID="$USB_VID" HID_PID="$USB_HID_PID" CTRL_PID="$USB_CTRL_PID"
(cd firmware/.build/images && sha256sum -c SHA256SUMS)
```

## 板级行为

- 两片的 PC16/PC17 为 D−/D+；PA4/5/6/7 为 NSS/SCK/MISO/MOSI，模式 0、8 位、MSB 先发，标称 375 kHz。U1 SPI1 RX/TX 用 DMA1 通道 2/3，NSS 上升才处理完整的 12 字节；短帧、额外字节、DMA 错误和超时丢弃。U2 每帧拉高 CS 后至少间隔 200 µs，另用 POLL 查询原命令结果。
- USBFS 使用硬件 DMA + INT_BUSY 背压，主循环轮询 SIE 标志，不依赖 WCH 专用快速中断 ABI。U2 在 SPI、I²C 和延时过程中也轮询，收到重置后不提交旧会话应答。U1 挂起时作废旧输入，恢复时先发中性报告。1 秒输入失联保护与保活见[协议](../docs/protocol.md)。
- U2 PA10/11 为 SCL/SDA，通过“输出低 / 输入悬空”模拟开漏，需外接 3.3 V 上拉。PA0=S、PA1=/OE，硬件上拉保证复位断开。J5 是 USB-A 外设，只在 J3/J4 之间切换；不切 U1 键鼠、不用 GPIO 提供 5 V。
- 仅在 CTRL USB 在线时允许新选路；PA1 直接控制 /OE，复位默认断开。U2 PB1、PA2、PA3 不接，不检测供电或 HOST1/2 插入。断开命令只切数据；控制 USB 复位不主动切断独立外设，J5 电源始终随 J1。路由是请求状态，不代表供电、导通或已枚举。直供新版固件与旧的带许可电路版不要混用。

## 首板验收

1. 按[接线与电源说明](../hardware/schematic/wiring.md)检查 CC、3.3 V、限流与反灌，首次上电先拔掉 J5 外设。保留各自 SWD 与复位；烧录前保存原固件，分别核对 U1/U2 和校验值。
2. 先测只有 J1 时 J2 无上拉，再接 J2 检查两个设备独立枚举。先用控制端 status、release、oled-init 和图案检查；示波器核对 SPI 波形、NSS 空窗与 OLED 地址。确认按住时拔线、休眠恢复和超过 1 秒无保活后均无卡键。
3. 空载确认 J5 随 J1 上电、/OE 复位默认高、切换只改数据，再验证工作/挂起电流与启动浪涌。没有板载端口限流和防反灌，首测使用外部限流电源。切换存储设备前务必卸载。

参考 [WCH 官方 EVT 固定版本](https://github.com/openwch/ch32x035/tree/af1c85f9dada11d71ceaa8866b8874399567e97e/EVT/EXAM) 的 Startup、Ld、Core、Peripheral、SPI_DMA 和 USBFS CompositeKM。使用官方启动/时钟/GPIO/RCC 源和寄存器定义，保留其许可，限沁恒 MCU；不编入示例 USB 协议栈。实际 USB 栈为 `ch32/usbfs.c`，原 `hid/ports/wch_compositekm.c` 仅保留作替代引擎适配测试。

## USB 烧录

分别经 J2 HID（U1）和 J1 CTRL（U2）使用原厂 USB ISP。接线、选片保护和命令见 [USB ISP](../docs/usb_isp.md)。

## J1 单线升级

U1 首装烧录 `u1-hid.hex`（驻留引导+偏移应用）；后续只传 `u1-hid-update.bin`。U2 在 J1 上软件进入原厂 USB ISP。见 [完整流程](../docs/j1_update.md)。
