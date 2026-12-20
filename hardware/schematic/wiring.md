# 双 CH32X033F8P6 接线（设计稿，未打板）

**先认实物方向：** [模块 / 接口照片与方向](05-physical-modules.svg)；[全部 PCB 元件面焊盘](06-physical-pads.svg)。模块端与主板焊盘端不可按位置顺接，须按信号名对应。

- U1 是 USB 键鼠 Device + SPI 从机。U2 是独立 USB 控制 Device + SPI 主机 + OLED/USB 切换。
- 必须有独立的 U2 USB D+/D−；RS2227XN 不能切断命令口，否则切走后无法发切回命令。
- RS2227XN 只切换 USB-A 母座的外设数据，在两台电脑之间选一路。U1 模拟键鼠和 U2 控制 USB 均不经过该开关。
- CH32X033F8P6 本身支持 USB Device 和 SPI，不提供 USB Host 或 Type-C PD 功能。USB-A 如果作为外设插座，其数据上游必须来自真实 USB 主机；不能用 A-to-A 把两个主机供电口相连。

## 接口形式（已确认）

只有插外设的口采用 USB-A 母座；控制口、键鼠上行和其他接电脑的口都采用 USB-C。接口形状不替代 USB 角色、CC 或 VBUS 设计：控制口保持独立，USB-C 上行按 Device 端处理，USB-A 直供支路无板载限流或防反灌，首测仅用外部限流电源。已确认 J1 USB-C 控制、J2 USB-C 键鼠上行、J3/J4 USB-C 外设主机 1/2、J5 USB-A 外设、J6 内部 OLED。

图纸统一标为 D+ / D−；转接板上的 DP＝D+、DM＝D−，网表中的后缀 `_DP`、`_DM` 保持不变。

## J5：USB-A 母座（USB 2.0）

| 针号 | 定义 | 本板连接 |
|---|---|---|
| 1 | VBUS（5 V） | J1 CTRL 供电 |
| 2 | D− | U3 公共数据端 D− |
| 3 | D+ | U3 公共数据端 D+ |
| 4 | GND | 板上共地 |

[USB 接口页](02-usb.svg) 在项目[母座实物照](../components/USBA母座.jpg)的插入口正视图上标出四针：白色舌片在下时，左至右为 4 GND、3 D+、2 D−、1 VBUS。照片标的不是尾部焊脚，上电前请用万用表逐针核对；外壳焊脚不计入四针。针序参考 [USB 2.0 规范图 6-7](https://www.alsa-project.org/files/pub/datasheets/usb/usb_20.pdf#page=123)。

## U1/U2：共同引脚（TSSOP-20）

| 网络 | U2 主机方向 | U1 从机方向 | 两端引脚 |
|---|---|---|---|
| SPI_NSS | 输出，空闲高 | 输入，低有效 | PA4，19 |
| SPI_SCK | 输出 | 输入 | PA5，20 |
| SPI_MISO | 输入 | 输出，未选时高阻 | PA6，1 |
| SPI_MOSI | 输出 | 输入 | PA7，2 |
| D−（USB_DM） | 各自 USB Device | 各自 USB Device | PC16，5 |
| D+（USB_DP） | 各自 USB Device | 各自 USB Device | PC17，6 |
| GND / VDD | 共地 / 3.3 V 设计目标 | 共地 / 3.3 V 设计目标 | 7 / 9 |
| 调试接口 | 预留 | 预留 | PC18，8 / PC19，18 |
| 复位 | 预留 | 预留 | PB7，4 |

U2 预留 PA10（12）/PA11（11）给 OLED SCL/SDA，优先用 GPIO 开漏的软件 I²C 做首板验证（`firmware/shared/i2c_bitbang.c` 已有有界等待与 NACK 处理），避开与 USB 引脚共享的 I²C 复用。只接到 3.3 V 的上拉；先确认模块是否自带上拉及其供电。OLED 逻辑按 SSD1306、128×32（512 字节，4 页）；按模块实际连线确认 I²C 地址（常见 0x3C，亦可能 0x3D）。预留 PA0（14）控制 S、PA1（15）控制 /OE，可改但要同步驱动。

## 端口供电（台架原型）

J1 CTRL 是主板唯一供电入口。J1 VBUS 直连 J5.1，随 CTRL 上电，无跳线、无限流或防反灌。两颗 MCU 经 U4 共用 3.3 V；J2/J3/J4 的 VBUS 都悬空。U2 PA1 直连 U3.10 /OE，R19 10 kΩ 上拉到 3.3 V；U2 PB1 不接。

## RS2227XN（MSOP-10）

| 信号 | 引脚 | 说明 |
|---|---:|---|
| V+ / GND | 1 / 5 | 3.3 V 设计目标，共地，近端去耦 |
| S / /OE | 2 / 10 | /OE 硬件上拉，使 U2 复位时两路断开；S 给定上电默认值 |
| D+ / D− | 3 / 4 | 公共数据对，接 J5 USB-A 外设端 |
| HSD1+ / HSD1− | 7 / 6 | 通道 1，接 J3 |
| HSD2+ / HSD2− | 9 / 8 | 通道 2，接 J4 |

/OE 低时，S=0 接通 1，S=1 接通 2；/OE 高时两路均断。先禁止输出，再选路并留出重新枚举用的断开窗口，最后才使能。**不要把两个主机的 VBUS 短接**；各转接板各自处理 CC；先验证未上电的主机不会经 D± 反灌。若切换的是所插外设，其 USB-A 供电、限流和防反灌需要独立电路。RS2227XN 不承担电源切换。本版 USB 数据线无板载 ESD 阵列；阻抗和接插件具体针脚仍须与实物复核。

## 默认烧录：WCH-LinkE（第 1 页）

WCH-LinkRV 模式；J7 刷 U1、J8 刷 U2，J1 供电。J7/J8 各接 2 GND、3 DIO、4 DCK。调试器 3V3/5V 不接。详见 [烧录说明](../../docs/wch_linke.md)。

## WCH-LinkE 烧录（第 4 页）

用 J7 烧 U1、J8 烧 U2；主板单独由 J1 CTRL 供电。J7/J8 接 2 GND、3 DIO、4 DCK，烧录器 3V3/5V 不接。保留 SW2/SW4 独立复位。无外置 USB ISP/BOOT 支路。详见 [烧录接线](../../docs/wch_linke.md)。

## SPI 首板验收

SPI 约定 mode 0、MSB first，先从低速开始；每次片选只交换一帧 12 字节，从机在片选边沿预装上一处理结果，主机用独立 POLL 取回。拉高片选后留足处理/重装时间再发 POLL，不假定本帧立即应答。对比有误和正确 CRC，验证损坏帧不会产生键鼠事件；对相同序号和内容重发，确认不会重复相对位移。随后分别验证双 USB 枚举、OLED 四页显示、断路状态及两方向切换。未确认电源和接法前不连接两台电脑做切换。

参考：[WCH CH32X035/X033 数据手册（型号资源、F8P6 引脚图）](https://datasheet.lcsc.com/datasheet/pdf/2de8c5fa0d5ee2f0b9ab06a046df6bd7.pdf?productCode=C42442062)、[RUNIC RS2227 数据手册](https://www.run-ic.com/upload/goods/20240412/202404121546171776.pdf)、[Solomon Systech SSD1306](https://www.solomon-systech.com/product-category/oled-display)。

零件图中的 Type-C 转接板和主板之间只连接 VBUS、D−、D+、GND。CTRL（J1）是唯一主板供电入口，J2/J3/J4 的 VBUS 在主板端各自悬空；各端不能并接。CC 不引到主板。先确认板上 CC1、CC2 各自是否已配设备端 Rd，并验证 C 对 C 两个插入方向。不能把「引脚没引出」当成「已有 Rd」。
