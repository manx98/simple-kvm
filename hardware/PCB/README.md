# Simple KVM A1 · 双层 PCB

当前只维护 **44 × 23 mm 双层方案**，其他旧 PCB 设计已删除。

## 44 × 23 mm 双层试布线

[嘉立创双层工程](TwoLayer-44x23/Compact-route-trial/Simple-KVM-A1-44x23-2L-TRIAL.eprj3) · [检查报告](TwoLayer-44x23/compact-route-report.json) · [USB 试走线长度](TwoLayer-44x23/usb-paths.json)。

- 原生板文件核实只有顶层和底层铜；31 个器件仍为正面安装，外形、接口和保留器件的坐标不变。已移除 USB 数据线 ESD 阵列、USB-A 电源开关、/OE 缓冲器、HID 上拉保护、SW1/SW3 与 R27/R28 的外置烧录支路及对应焊盘。
- 27/27 个网络全部连通，离线 DRC 零错误、一个未铺参考地警告（D006）。试布线共 465 条线段、66 个过孔。
- 未做 USB 阻抗、地回流或高速眼图验证，不能投板。双层线应在实际叠层上重走成差分对并尽量保留对侧连续参考地；当前 HID 那组平面 D+/D− 长度差约 0.42 mm，这只是试布线结果，不是信号验收。优先复核 USB-A 到 HOST1/2 的高速路径；若回流不满足要求，重排双层的走线和器件；必要时适当放宽板框，不增加层数。

用现有双层摆放数据重建和检查布线：

```sh
python3 route_compact.py --tool /path/to/easyeda-eprj3-skill --force
python3 verify_a1.py --tool /path/to/easyeda-eprj3-skill
```

如需从原理图同步网表及封装，先运行 `python3 build_pcb.py --tool /path/to/easyeda-eprj3-skill --force`，再重建布线。

## 电路和安装方式

- 来自上级 [A1 原理图](../schematic/README.md)和逐针表。主板 J1–J4 均为四焊盘 USB 2.0，顺序为 VBUS / D− / D+ / GND；没有第五、第六个 CC 焊盘，也没有主板 R6–R13。四针母座小板需各自处理两个独立的 CC 下拉，并确认 C 对 C 正反插。
- J1 CTRL 的 VBUS 直连 J5.1，且是主板唯一 5 V 来源；不设跳线，不具备板载限流或反灌保护。J2/J3/J4 的 VBUS 不接主板。
- J3/J4 只接 D− / D+ / GND，预留的第四焊盘接 VBUS 时也仅为悬空焊盘，不接到任何网络；不要将其短接到 J1、J2 或彼此。无 HOST 插入检测，U2 PB1 不接，PA1 直接接 U3 /OE，R19 上拉确保复位默认断开。未验断电主机 D± 隔离前，仅在台架切至已上电的主机。
- J5 是 USB-A 母座引线焊盘，J6、J7/J8 和 SW2/SW4 分别采用接线焊盘或测试点。USB 数据引线及其回流路径须另行验证。
- 芯片使用按封装族绘制的候选焊盘，不是已从嘉立创器件库逐一确认的生产封装。投板前逐个核对订货号、引脚方向、焊盘与本体尺寸，重点复核 U3，再定装配基准、安装孔及双层叠层，按叠层设计 90 Ω USB 差分并复查实际走线、地平面及全部 DRC。

## 离线检查说明

[原理图源与逐针表](../schematic/README.md)是电气定义。回读双层嘉立创原生图纸和 PCB，31 个位号、127 个端子（109 个连网、18 个 NC）、27 个网络均一致。原理图的命名短线仍有静态 L010 标注警告，不等同于断网。尚未做嘉立创桌面客户端的完整 ERC/DRC、实物验证或生产输出。

使用官方 [easyeda-eprj3-skill](https://github.com/easyeda/easyeda-eprj3-skill/tree/acb1ed3a8c25cd4365cff95198885e46902b054d)（2.2.11）和 Node.js ≥18。
