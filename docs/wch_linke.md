# WCH-LinkE 烧录（Simple KVM A1 首次安装和救援）

适用两颗 CH32X033F8P6。用 [WCH-LinkE](https://www.wch.cn/uploads/file/20250122/1737510981191225.pdf) 的 **RISC-V / WCH-LinkRV** 模式，不用 ARM / CMSIS-DAP 模式。在 MounRiver Studio 或 WCH-LinkUtility 查询模式，确认识别目标型号后再下载。

| 目标 | 板上接头 | 完整镜像 |
|---|---|---|
| U1 键鼠 | J7 | firmware/.build/images/u1-hid.hex |
| U2 控制、OLED、切换 | J8 | firmware/.build/images/u2-controller.hex |

## 接线

J7、J8 针号相同：**2 GND → 调试器 GND；3 DIO（PC18）→ SWDIO/TMS；4 DCK（PC19）→ SWCLK/TCK**。调试器上的 SWD 字样只是共用引脚丝印，这里使用 RISC-V 两线调试。不要按两端插座外观顺序插。

- J1 CTRL 单独给目标板供电。WCH-LinkE 的 **3V3 和 5V 均不接**，不把它的供电脚接到板上 1 脚 VTREF。
- 5 脚是目标独立复位，默认三线烧录时不接。本版没有 BOOT 按键。
- 一次只接一个目标；换 J7/J8 前停止下载并断电。首测拔掉 J5 外设，J2/J3/J4 不参与烧录。

## 下载

1. 按既有授权 VID/PID 生成正式镜像：运行 `make -C firmware images VID=… HID_PID=… CTRL_PID=…`。不要选检查版 ELF，也不要把只含 U1 应用的 `u1-hid-layout2-update.bin` 烧到 Flash 起始地址。
2. 连接目标，确认型号、引脚及镜像匹配，再写入用户 Flash 并校验。旧布局迁移的擦除及备份要求见 [首次安装](j1_update.md)，不修改原厂 Boot、读保护或选项字节。
3. 换接另一颗并重复。两颗都通过下载校验后，按 [上板验证](bringup.md) 验证 USB 枚举与功能。

本版没有外置 USB ISP 备用烧录电路；需要救援时仍用 WCH-LinkE。本流程尚未在此整板实测。
