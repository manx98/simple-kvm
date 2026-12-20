# 控制端 CH32X033F8P6

这是控制口的**设备侧**逻辑，不是 USB Host。控制电脑通过独立的 USB 口发命令，控制器把键鼠状态经 SPI 发给另一颗 CH32，直接更新 128×32 OLED，控制 RS2227XN。控制口 D+/D− 不经过切换器，否则切换后原上位机可能无法再控制它。

[双 MCU 构建说明](../README.md) 包含本板 U2 的实际构建入口。`../ch32/u2.c` 和 `../ch32/usbfs.c` 使用轮询及硬件背压，以下为复用协议逻辑时的接口约束。

## 移植到其他 WCH 工程

将 `controller.c`、`usb_queue.c` 和 `../shared/spi_protocol.h` 按相对目录放进固件工程。板级引脚、供电和接口方向见[接线说明](../../hardware/schematic/wiring.md)，以实际原理图为准。这里未写死管脚、USB VID/PID、时钟或中断向量，不能单独烧录。

1. 初始化 GPIO：上电由外部上拉使 /OE 为高，S 也应有确定电平。先预置安全输出值再切换 GPIO 模式。用静态存储的 `kvm_controller_t c`、零初始化的 `kvm_usb_queue_t q`，填写 `kvm_controller_io_t io` 后调用 `kvm_controller_init(&c, &io)`。检查 `c.route`，0 表示已请求断开，255 表示没有可用的 /OE 控制或写入失败。
2. 配置 USBFS **Device**。HID 接口 class/subclass/protocol = 03/00/00，独立中断 OUT 和 IN 端点，最大包各 64 B，可先按全速 1 ms 间隔调试。报告描述符用 `kvm_controller_report_descriptor` 及其 `_size`，无 Report ID。板级栈负责设备/配置/HID 描述符、枚举、标准请求、HID 类请求和端点 DMA。主机 hidraw 写入的开头占位 00 不属于线上报告。
3. 端点收到一个 OUT 后**立即 NAK 后续 OUT**，保存长度和数据，通知主循环。主循环用 `kvm_usb_queue_offer(&q, data, len)` 复制 64 B。若支持 EP0 SET_REPORT(Output, ID=0)，必须与中断 OUT 共用同一槽位；错误长度或繁忙时不能覆盖已有请求。中断 OUT 短包不执行，丢弃后恢复空闲接收；GET_REPORT(Input) 只能读已缓存的输入报告，不能执行请求。
4. 主循环即使空闲也要反复调用 `kvm_usb_queue_service(&q, &c, now_ms, start_in, ctx)`，使用单调毫秒计数。它只执行请求一次；`start_in` 若端点忙返回 false，下次只重试应答。返回 true 表示已将 64 B 交给端点，**不是**主机已收到。发送完成后主循环调用 `kvm_usb_queue_complete(&q, true)`，此时才重新开放 OUT。若确认 IN 未送达且会话仍有效，调用 `complete(..., false)` 仅重发原应答。板级 DMA 要求对齐时复制到端点专用对齐缓冲区。
5. 总线复位、取消配置或拔线：先停止端点、撤销 DMA 并丢弃旧事件，再在主循环执行 `kvm_usb_queue_reset(&q, &c)`。用连接代号或同等机制防止旧完成事件影响新连接；重置期间不要再提交旧 IN。所有队列和控制器调用必须串行，**不要在中断里跑 SPI 重试、I²C 清屏或延时**。挂起期间的输入释放也应由板级电源管理保证。

## 外设回调和错误语义

- `spi` 每次一帧，返回前拉高 CS，并为从机留足准备下一帧的间隔。主机先轮询排除复位前残留 ACK；首次输入先 RELEASE 同步。发送后的同步 MISO 不是本帧确认，另等 1 ms 再 POLL。最多探测 3 次；最多发送 4 次，每次最多查 4 次。**只有明确 BUSY 才重发**。从机重置后不能靠保活重放旧鼠标按键。ACK OK 仅说明对方 USB 端点已接受，不代表目标系统已处理。
- `delay_us` 必须让 USB 中断继续运行。所有外设回调都要有限超时，不能等设备插入。键鼠按住期间主机每 ≤250 ms 发一条新序号状态命令；保活只发送原按钮与零位移。满 1 s 无输入或保活、控制口断开时尝试释放。释放未被接受时标记 pending，主循环约每 100 ms 重试 RELEASE，不重放位移。
- `i2c` 可封装 [GPIO I²C](../shared/i2c_bitbang.h)；使用 7 位地址 0x3C 或 0x3D，而不是 0x78。先核实模块的地址、复位、供电与上拉电压。默认页寻址、内置电荷泵、顺序 COM，按实际面板确认方向。初始化先关显示再清 512 B，最后开显示。每段指定页 0–3、列 0–127，数据 1–57 B，不允许跨页；一列一个字节，低位在本页上方。分段写入非原子；失败后标记未初始化，重新初始化再发完整画面。显示关闭不切电。
- `oe` 和 `select` 参数为**物理电平**。切换先 /OE 高、等待 20 ms，改 S（低 1、高 2），等 10 μs 后 /OE 低；延时为调试策略，不保证主机枚举。若没有可控 /OE，拒绝切换，不假装能断开；GPIO 出错尽力保持隔离，断开失败报告未知。只切数据，不控制 VBUS，主机 5V 不能直连。
- 独立 USB-A 外设使用 `switch_carries_hid=false`，控制 USB 复位不主动断开该外设；切换存储设备前先安全卸载。只有确认切换的是键鼠 MCU 的 D+/D− 才设 true：切换前尝试释放，无法确认则断开而不接通新通道；断开控制口也隔离该通路。软件不能替代硬件供电隔离或确认实际通断。

## 协议与验证

[命令表](../../docs/protocol.md)。同一时间只允许一个请求，上一条请求的原始 64 字节完全相同时回放原应答；同序号不同内容拒绝。缓存仅保留最近一次，复位即失效。不要跨会话重发可能已执行的相对移动。

| 状态码（十进制） | 含义 |
|---|---|
| 0 / 1 / 2 / 3 | 成功 / 忙 / 操作或参数无效 / 格式或 CRC 错 |
| 4 / 5 | SPI 结果不确定（勿重放位移） / HID 拒绝 |
| 6 / 7 / 8 | I²C 失败 / GPIO 失败 / 缺少可用硬件回调 |
| 9 / 10 | OLED 需初始化 / 同序号不同请求 |

从项目根目录运行 `bash scripts/test.sh`。模拟测试覆盖 SPI 故障、时钟和序号回绕、GPIO 顺序、OLED 边界与失败、USB 应答背压及复位。仍需实测 USB 枚举、端点时序、屏幕方向、/OE 电平、断线释放和两路枚举。

参考：[RS2227 Rev B.5 第 5 页](https://en.run-ic.com/upload/goods/20240528/202405281640126790.pdf)、[Solomon Systech SSD1306 Rev 1.1 §10 及电荷泵附录](https://cdn-shop.adafruit.com/datasheets/SSD1306.pdf)、[USB-IF HID 1.11](https://www.usb.org/sites/default/files/hid1_11.pdf)。
