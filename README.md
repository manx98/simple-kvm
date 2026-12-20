# Simple KVM · 双 CH32X033

一颗 CH32 做目标端键盘/鼠标设备；另一颗 CH32 接独立的 USB 控制口，负责 OLED、RS2227XN 和向 HID 芯片发送 SPI 报文。

当前是原型：已在实板验证 J1/J2 枚举、键鼠输入与释放、OLED 和 CTRL 固件更新。USB-A 外设切换和外壳装配尚未验收。

- 当前 PCB：[44 × 23 mm 双层嘉立创工程及检查说明](hardware/PCB/README.md)。只维护这一套 PCB。
- 原始零件图：`hardware/components/`。
- 接线稿：`hardware/schematic/wiring.md`；四页电路图：`hardware/schematic/simple-kvm.pdf`，同行 SVG 与 CSV 网表可编辑。见 `docs/bringup.md` 的上板步骤。
- 外壳主模型：`hardware/enclosure/output/simple-kvm.FCStd`。默认仅导出上壳、下壳和 OLED 压条。打印整壳前建议先核对 DEVICE 母座肩部，见 [外壳装配与试片说明](hardware/enclosure/README.md)。
- 两颗芯片公共传输层：`firmware/shared/spi_protocol.h`；报文说明：`docs/protocol.md`。
- 键鼠芯片：`firmware/hid/`；命令、OLED 和开关芯片：`firmware/controller/`。
- Linux 控制端：`host/utils/kvmctl.py`，需要手动指定控制板的 hidraw 节点。
- 用 [WCH-LinkE（WCH-LinkRV）](docs/wch_linke.md) 从 J7、J8 分别首次烧录或救援。主板不再有外置 USB ISP/BOOT 电路；安装后的可选 [J1 在线升级](docs/j1_update.md) 不依赖该电路。
- 主机软件测试：`bash scripts/test.sh`。交叉链接：`make -C firmware check`；默认不启用 USB 上拉。
- 检查原理图接口与模型文件：`python3 scripts/check_design.py`、`python3 hardware/enclosure/verify.py`。

示例（仅在正确控制口枚举为指定节点后执行）：

```sh
python3 host/utils/kvmctl.py --device /dev/hidraw2 status
python3 host/utils/kvmctl.py --device /dev/hidraw2 switch 0
python3 host/utils/kvmctl.py --device /dev/hidraw2 oled-init
```

`switch 0` 是断开数据，不代表切断 VBUS。HDMI 图像需要外接 UVC 采集卡；网页控制端独立运行。

## 网页控制端

[Python 3.6 标准库客户端](kvm/python/README.md)支持启动到浏览器、J1 控制、OLED 和 UVC MJPEG 设备选择；无需安装 pip 包或 FFmpeg。原 [Go / React 版](kvm/README.md)保留作回退。
