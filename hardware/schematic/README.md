# Simple KVM A1 · 原理图

**[台架飞线总图（单张 SVG）](00-wiring-overview.svg)** · [六页 PDF（A3 横版）](simple-kvm.pdf) · [逐针表](netlist.csv) · [候选 BOM](bom.csv) · [简明接线表](wiring.md)

**这是面向台架的电路设计稿，不是已验证的 PCB。J5 的 5 V 直连 J1 CTRL，不设跳线，也没有板载 USB-A 限流或反灌保护。** 上电前确认限流电源和总电流预算，J2/J3/J4 不并入 CTRL 5 V。板上共地，无电气隔离。

| 端口 | 类型 | 数据路径 | 电源 |
|---|---|---|---|
| J1 CTRL | USB-C 母座 | 控制电脑 ↔ U2，独立命令口 | CTRL_5V 为板载逻辑唯一电源 |
| J2 HID | USB-C 母座 | U1 键盘/鼠标 ↔ 目标电脑 | VBUS 不接；U1 由 J1 供电 |
| J3 HOST 1 | USB-C 母座 | 主机 1 ↔ U3 HSD1 ± | VBUS 不接 |
| J4 HOST 2 | USB-C 母座 | 主机 2 ↔ U3 HSD2 ± | VBUS 不接 |
| J5 PERIPHERAL | USB-A 母座 | 外设 ↔ U3 D±（公共端） | J5.1 直接接 J1 CTRL_5V |
| J6 / J7 / J8 | 内部接点 | OLED / U1 调试 / U2 调试 | 3.3 V；调试器只读参考电压，不向板上注电 |

这是**一组外设数据切换**，不是两个 USB 主机控制器，也不是 Hub。U1 和 U2 均为 USB Device。J2 的键鼠输出不会随 J3/J4 切换。需让同一电脑同时看到模拟键鼠和所选外设时，该电脑要分别接 J2 及对应的 J3 或 J4。

## 看图

台架飞线先开总图。每行两端直接接通，同网分支并接；`U2.19` 表示 U2 的封装 19 脚。3V3、GND、NC 和主芯片顶视方向单独列出。总图依据 A1 逐针表，未改变电路。

1. [01 双 MCU、SPI 与显示](01-logic.svg)：芯片按实际封装顶视排列，1 脚朝左上；SPI 按同名网接。两颗 CH32X033F8P6 共用 U4 的 3V3；PA4/5/6/7 分别为 NSS/SCK/MISO/MOSI。PA7 与 PB0 共用焊脚，不独立占用 PB0。U2 PA10/11 作软件 I²C，模块供电和上拉必须兼容 3.3 V。J6 按丝印接，不按图中顺序猜焊盘。J7/J8 为自定测试点顺序，不是调试器标准线序；PB7 作为 RST 要核对选项字节。
2. [02 USB 与开关](02-usb.svg)：J1–J4 图纸统一用 VBUS、D−、D+、GND；按小板丝印对应，不按主板排针顺序照抄；CC1/CC2 仅在转接小板内部各经独立 5.1 kΩ Rd 接地，不进主板，不装板载 R6–R13；无法确认或补齐时换小板。核实 A6/B6、A7/B7 两组同极数据端分别相连，正反插都须测试。J5 四触点按 1=VBUS、2=D−、3=D+、4=GND 校线；外壳焊盘不作为数据针脚。本版不装 USB 数据线 ESD 阵列，D± 网络按图直连。外壳屏蔽、CC/VBUS 防护及 PCB 封装待核。
3. [03 供电与开关控制](03-power.svg)：U4 给逻辑稳压；J5 VBUS 直连 J1。U2 PA1 直驱 U3 /OE，R19 以 10 kΩ 上拉至 3.3 V，R20 让 S 默认低。
4. [04 WCH-LinkE 烧录与复位](04-wch-linke.svg)：J7 刷 U1、J8 刷 U2。J1 供电，J2 不参与烧录。保留两个独立 RESET，移除两组 USB ISP 启动支路。

5. [05 实物模块定位](05-physical-modules.svg)：按照片定位 USB-C 小板、RS2227 转接板与 USB-A 正面触点。OLED 尺寸图无端子丝印，USB-A 尾端无已核实的对应关系；按本页方法确认，不能按图示视角猜。
6. [06 全部 PCB 焊盘](06-physical-pads.svg)：按 44×23 mm 板的元件面显示全部 31 个位号，包含电阻、电容、按键、调试焊盘；PCB 端与模块端分别读图。U4 两个 3.3 V 料号同脚位；图纸 BOM 仍保留原型号。

### 数据切换和直供电

| 条件 | 数据 | J5 电源 |
|---|---|---|
| U2 复位或未驱动 PA1 | R19 拉高 /OE，两路均断 | 随 J1 |
| 断开命令 | PA1 高，两路均断 | 随 J1 |
| 通道 1 / 2 | PA1 低，PA0 低选 J3、高选 J4；先断后接 | 随 J1 |

U2 PB1 不接。没有 USB-A 电源许可或故障反馈，不检测 HOST1/2 插入，不能证明对端上电、供电正常或已经枚举。新版硬件需要直供版固件。

### 上板前仍要确认

- **J2 只接 D− / D+ / GND。** U1 自供电，不检测 J2 VBUS。本版不保证目标机断电时 D+ 不驱动；首次台架只把 J2 接到已上电的主机。

- **先核 J1 总预算。** 新版 J5 一随 J1 上电。保留的 CTRL USB 描述符是 100 mA 的整套负载预算（不是给 J5 额外 100 mA）。四针转接板不能读取 Type-C 电流公告，不把普通电脑口视为已授权供电。本版不加板载限流和防反灌，仅在外部限流且已核实电源、线缆、启动浪涌和挂起条件的台架使用。禁止从 J5 回灌或用 A 对 A 连接主机。
- **这不是通用 USB 供电合规方案。** J3/J4 的数据枚举不能授权从 J1 取电。C10 只是 J5 附近的去耦，外设上电浪涌、掉电、压降和短路均未实物验证。U3 /OE 只切数据，不能切 5 V。

- **核对实物和失电。** [零件图](../components/)未确认所有封装、CC 终端和开口位置。按手册 U3 的模拟输入范围与 V+ 有关，3V3 方案要核查最差数据高电平和瞬态裕量。掉电泄漏指标明确针对公共 D±，不涵盖全部 HSD 端。先用限流测试夹具核对 J1 掉电而其他口有电、各单口及热插拔时的数据线与 VBUS 反灌，必要时增加满足全部端口 Ioff 要求的隔离。未经验证不接多台日常主机。
- **信号和布局。** D± 按 USB 2.0 差分线布线，目标 90 Ω、连续参考地，尽量短且无分叉残桩；不可把示意图跨页网标理解为长飞线。去耦贴近相应电源脚；保留台架静电防护措施。U3 的标称传输能力不代表整机已通过高速信号质量测试。先确认单路 USB 枚举，再做 SPI 边界、OLED 与切换，见 [上板清单](../../docs/bringup.md)。

## 编辑和复查

沿用参考项目的 SVG 形式。主源是 [draw.py](draw.py)，不是 KiCad 文件；修改逻辑符号、网络或引脚后重新导出。PDF 为查看版，不是另一个定义源。图上用 `CTRL D+` 等标注 USB 数据线，CSV 中仍保留 `CTRL_DP` 等原始网名。CSV 是本项目逐引脚核对表与候选物料表，不是 PCB 布线指令或采购清单；小板内 Rd 不列入主板 BOM；条件上拉和测试点仍列位号。

```sh
cd hardware/schematic
python3 draw_wiring_overview.py          # 从网表生成单张飞线总图
python3 draw_wiring_overview.py --check  # 校验 SVG 与逐针表
python3 draw.py --check          # 只核对源、SVG、逐针表和 BOM
python3 -B test_schematic.py -v  # 正常、故障注入与固件引脚对照
python3 draw.py --pdf            # 再生成全部文件；需 rsvg-convert 和可用中文字体
```

仅生成 SVG 和 CSV 可用 `python3 draw.py`，只需 Python 标准库。PDF 在 librsvg 2.58.0 和 Noto Sans CJK SC 上检查。静态检查对照符号端子、网络、供电分离、开关映射、默认状态及固件常量；不替代完整 EDA 电气检查、PCB 规则、信号仿真和实物测试。

## 核对资料

- [WCH CH32X035/X033 数据手册，F8P6 见印刷页 13](https://datasheet.lcsc.com/datasheet/pdf/2de8c5fa0d5ee2f0b9ab06a046df6bd7.pdf?productCode=C42442062)；[RUNIC RS2227 Rev B.5，第 5、8 页](https://www.run-ic.com/upload/goods/20240528/202405281640498677.pdf)。
- [USB-IF Type-C，表 3-5 与 Sink 模型](https://www.usb.org/sites/default/files/USB%20Type-C%20Spec%20R2.0%20-%20August%202019.pdf#page=156)。
- [TI TLV755P](https://www.ti.com/lit/ds/symlink/tlv755p.pdf)。

## A1：首次烧录和救援使用 WCH-LinkE

默认接 J7 刷 U1、J8 刷 U2；调试器置 WCH-LinkRV，J1 供电，调试器供电脚不接。详见 [烧录接线](../../docs/wch_linke.md)。

移除 SW1/SW3（BOOT）、R27/R28（D+ 启动上拉）；保留 SW2/SW4（各 MCU 独立复位）和两颗 MCU 间的 SPI 通信。
