# 被控端 CH32X033F8P6：SPI 从机 → USB 键鼠

`make -C firmware/hid test` 在开发机上运行协议、HID 类请求和 WCH 接口替身测试。
本目录测试只验证逻辑。实际 U1 板级实现见 [双 MCU 构建说明](../README.md) 和 `../ch32/u1.c`。USB 枚举和断线释放仍需在板验证。

## 备用移植方式：使用 WCH 示例栈（不与当前板级驱动同时编入）

1. [WCH 数据手册 V2.2，印刷第 13 页](https://datasheet.lcsc.com/datasheet/pdf/2de8c5fa0d5ee2f0b9ab06a046df6bd7.pdf?productCode=C42442062)
   的 TSSOP20 图：PA4/19 NSS、PA5/20 SCK、PA6/1 MISO、PA7/2 MOSI；
   PC16/5 USB D−、PC17/6 USB D+。注意封装脚号和逻辑引脚名不是同一种编号。
2. 在 [WCH CompositeKM 示例](https://github.com/openwch/ch32x035/tree/main/EVT/EXAM/USB/USBFS/DEVICE/CompositeKM)
   的 USBFS 驱动上编入 `kvm_hid.c`、`hid_usb.c`、`ports/wch_compositekm.c`；
   不编入 tests、示例按键发生器或其原有 HID 处理逻辑。保留 USBFS 中断的端点完成处理。
   初始化一个静态 `kvm_wch_hid_t p`，调用 `kvm_wch_hid_init(&p)`。所有状态访问串行化，
   尤其不可让端点完成中断抢占 WCH DataUp 的检查和装载。
3. 设备描述符调用 `kvm_hid_device_descriptor(vid, pid, dst)`，只填自己获授权的标识。
   配置描述符由 `kvm_hid_descriptor(2, 0, &n)` 返回，本板由 J1 供电，J2 描述符为自供电、从 J2 取电 0 mA。
   EP0 最大包长 64；接口 0 键盘 IN 0x81、接口 1 鼠标 IN 0x82。两个接口的
   HID/报告描述符分别使用类型 0x21/0x22，index 取 wIndex，调用前校验描述符索引为 0。
   由 USB 栈处理标准请求与传输分段。SET_CONFIGURATION(1) 调用
   `kvm_wch_hid_configure(&p, true)`；总线复位、断开或取消配置传 false，先停止并丢弃进行中的 SPI 帧。
   挂起不是去配置。类请求交给 `kvm_hid_control`（OUT 数据收齐且长度与 wLength 一致后再处理），
   负返回值表示 STALL。Boot 模式鼠标只发按钮和 XY；报告模式另含滚轮。
4. NSS 高时装载 p.tx、p.rx，单次全双工传输 12 字节。NSS 上升沿停 DMA，确认收到的实际长度，
   调用 `kvm_wch_hid_end_frame(&p, count, fault, now_ms)` 后再重装下一帧。溢出、DMA 错误、
   收满后仍有残余字节均置 fault。不要在第 12 字节刚到但 NSS 仍低时提前执行请求。
   ACK 在下次事务读回，OK 仅表示 USBFS 已接受，不保证目标系统已处理。
5. 每毫秒调用 `kvm_hid_service(&p.hid, now_ms)`。1 秒没有新的成功输入将尝试释放键鼠；
   端点忙时下次重试。POLL 和重复帧不续期，长按用新序号续发当前状态，鼠标相对量置零。
   正式验板时先验证不产生输入的枚举与 RELEASE，再在受控测试机核对按下/释放、挂起和掉线。
