# Simple KVM 控制端（Go / React）

新版可用 [Python 3.6 标准库控制端](python/README.md)；本页保留原 Go / React 版的构建与回退说明。

参考同级 PY32 项目的 KVM 面板：浏览器会话、原始 MJPEG、键鼠捕获、快捷键、USB 三态切换。这里的硬件不是 PY32 + CH9329：Go 通过 **J1 CTRL** 的 64 字节 Vendor HID 与 U2 通信，U2 转发输入至 U1，**J2 HID** 接被控电脑。PC1 / PC2 / 断开只操作 DEVICE USB-A 数据通路，不能据此推断 USB 供电、枚举或键鼠目标已切换。存储设备先安全弹出。

## 构建和试跑

Go 1.22+、Node.js 22+、npm。Linux 真机采集需启用 CGO；构建机需有 C 编译器和 Linux V4L2 头文件（Ubuntu：build-essential、linux-libc-dev）。运行时不需要 FFmpeg。构建后前端静态文件打入 Go 二进制，运行不需要 Node。

从项目根目录运行：

    ./kvm/build.sh
    ./kvm/simple-kvm-control --mock

桌面启动时会自动打开 http://127.0.0.1:8780，自动填入访问令牌，点击「连接」即可；手动打开页面则使用终端显示的令牌（或配置的令牌文件）。无桌面、局域网监听或使用 --no-browser 时不会自动打开。模拟模式不会触碰真实设备。设备列表有绿色、红色两路模拟 MJPEG，可用于测试切换。若 Node 通过 nvm 安装，先在终端执行 nvm use。

## Linux 真机

    ./kvm/simple-kvm-control
    ./kvm/simple-kvm-control --device /dev/hidrawN
    ./kvm/simple-kvm-control --device /dev/hidrawN --video /dev/videoN --size 1280x720 --fps 20

- 默认自动按 HID 报告描述符寻找唯一的 J1 CTRL，不会把 J2 识别成控制器。支持同一 USB 物理口重插后 hidraw 编号变化；换口需重启服务。多个 CTRL 时用 `--device` 明确选择。普通用户需具有对应字符设备的读写权限；推荐按正式 VID/PID 配 udev 建立稳定链接及访问规则，不要全局放开所有 hidraw 设备。
- 视频需要外接 UVC HDMI 采集卡，不走 J1 或 J2。登录后从「视频输入设备」选择；多个卡时不自动挑第一台，除非启动时用 `--video` 明确指定默认设备。插拔后用「刷新设备」刷新列表。已选设备拔掉后画面停止，已捕获的键鼠会释放，必须手动选设备才重新出图。切换时终止上一设备的采集，仅启动所选一路。
- 只列出当前进程可访问且支持 V4L2 MJPEG 的视频采集节点，不列出元数据节点或仅支持原始像素的节点。若列表为空，检查 `/dev/video*`、设备的 MJPEG 能力及运行用户的权限。默认请求 1280×720 / 20 FPS；采集卡会协商实际档位。可用 `--size` 和 `--fps` 指定采集卡实际支持的档位。
- 视频走 V4L2 直接采集 → Go WebSocket，不做缩放、转码或录像。只支持 MJPEG，不提供 WebRTC/H.264。浏览器每次只请求并解码一帧，Go 只保留最新帧。
- 前端沿用同级 PY32 项目的 MyKVM 显示器外框、控制塔、快捷键面板和可拖动的全屏工具栏（[MIT 许可证](MYKVM-LICENSE)），删除 WebRTC、绝对鼠标校准及 PY32 专用面板协议。键鼠仍用 Simple KVM 的相对 HID 报文。
- 点击画面或「捕获键鼠」开启浏览器 Pointer Lock（相对鼠标）。首次捕获点击不发给远端；Esc、失焦、切后台或断线均释放输入。浏览器保留的按键可用快捷键面板发送。固件通过状态保活刷新已按住的输入，超时还有本身的释放保护；不将未知结果的相对移动重发。
- 单独显示 J1 与键鼠状态。未安装 U1 或 J2 未枚举时，仍可控制 USB-A 路由与 OLED；用「检查键鼠连接」重新确认，收到释放应答前不捕获键鼠。J1 重连时不重发结果未知的输入。无线视频、绝对鼠标两点校准、OTA 均不在本版控制端内；固件烧录工具见 host/utils。
- 网页 OLED 支持初始化、开关屏及整张四角测试图。现有原始画布工具仍可用；外部工具需要独占 J1，请先停止控制端服务。

## 局域网

默认只监听环回地址。非环回绑定要求同时配置 HTTPS 证书和令牌文件（可用 openssl rand -hex 24 生成，文件权限建议 0600）。使用受客户端信任的证书，证书需覆盖访问的地址或主机名。示例：

    ./kvm/simple-kvm-control --device /dev/simple-kvm --listen 0.0.0.0:8780 \
      --tls-cert ./cert.pem --tls-key ./key.pem --token-file ./kvm.token

令牌不放进 URL、不写浏览器持久化存储。桌面自动打开时仅用 90 秒有效的一次性启动码在本机换取令牌；网页立即清除地址中的启动码。WebSocket 验证同源，同一进程只接受一个已认证控制会话。本机测试可用 HTTP，远程请用 HTTPS，别将控制端直接暴露到公网。

## 测试

在 kvm 目录运行 go test -race ./...；使用模拟 HID 测试报文、应答校验、序号冲突、未知结果不重试、认证、单会话、切换、OLED、断线释放和 MJPEG WebSocket。前端键码测试运行 cd web && npm test。

可选浏览器联调：安装 playwright-core 后，在 kvm 目录执行 PLAYWRIGHT_ROOT=/path/to/playwright-core node tests/browser-smoke.cjs。可用 CHROME 指定浏览器二进制。KVM_REAL_VIDEO=1 可验证单路实物采集卡的出图、停止及重开，不发送键鼠或设备控制操作。
可用 `KVM_REAL=1` 运行只验证实机 J1 和 OLED 的浏览器测试，不会切路由或发送键鼠输入。OLED 会显示测试图。串接实物的 RS2227 切换及实际 UVC 帧率仍需另测。
