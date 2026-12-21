# Simple KVM：Python 3.6 标准库版

运行目标：Linux x86-64 / AArch64（AArch64 尚未实机验证）和原生 Windows，已装 Python 3.6 或更高版本。运行无需 pip、Node 或 FFmpeg。Linux 使用 hidraw 与 V4L2；Windows 使用系统 HID 类和 Media Foundation 原生 MJPEG。同一 J1 或视频设备不应被多个进程同时占用。

项目根目录执行：

    python3 kvm/python/build.py
    python3 kvm/simple-kvm-control.pyz

若普通账户不能访问 J1，可按项目的 udev 指引授权，或临时用 sudo 执行上述启动命令。启动后自动打开本机网页并预填令牌，仍需点击「连接」。支持视频输入选择、拔卡不自动换源、等比／填满／全屏、相对键鼠、快捷键、USB 数据路由、OLED 控制及测试图。默认只监听 127.0.0.1；可用 --no-browser 禁用浏览器启动。非环回监听须提供 TLS 证书、私钥和令牌文件，另以 --public-host 指定浏览器访问的实际主机名和端口。开发模式可构建含模拟采集卡的包：

    python3 kvm/python/build.py --mock --output /tmp/simple-kvm-test.pyz
    python3 /tmp/simple-kvm-test.pyz --mock

完整版使用 React 前端。可通过项目根目录的 `sh kvm/build.sh` 构建前端并打包成单个 Python 程序，或使用已构建的 kvm/web/dist 单独打包。用 `--xz` 压缩后可放入双芯片配对盘。

    python3 kvm/python/build.py --full --xz --output kvm/simple-kvm-control-full.pyz

## U2 内置只读盘可行性

将精简包打入 FAT12 文件系统样件（镜像不是 MCU 固件）：

    python3 kvm/python/flash_image.py kvm/simple-kvm-control.pyz kvm/simple-kvm-readonly.fat

- 现有 U2 用户 Flash 为 63,488 B，固件 9,028 B。FLASH 中完整存 32 KiB FAT12 镜像后，还剩 21,692 B，未扣除复合 USB MSC 代码、Flash 布局对齐或未来更新余量。
- 实际设备需要在 J1 同时枚举 Vendor HID（现有控制通路）和只读 MSC（Bulk IN/OUT；BOT/SCSI），并保持旧 HID 描述符以兼容客户端。用扇区读取提供固定只读镜像，拒绝写扇区。还需验证枚举、按需换源、键鼠释放及 CTRL 升级。当前未改动、也未烧录 U2 固件。
- 主机枚举后可从挂载路径运行 python3 /media/用户名/SIMPLEKVM/KVM.PYZ。Python 是主机解释器，不放进 U2，也不自动执行 U 盘里的程序。相同机器上还要能访问 J1 hidraw 和视频节点。启用 noexec 的挂载卷也可由主机解释器读取脚本，不需要直接执行文件。

镜像可用 fsck.fat -n 与 mtools 做离线验证，无需接触 MCU。

## 双芯片 CTRL 客户端盘（实板版）

完整版用 Python 标准库 LZMA 压缩网页资源，保留原 React 界面，不需要 Node 或 pip 才能运行。2026-12-20 实测：程序 79,965 B（78.09 KiB），81 KiB FAT12 磁盘分成 U2 的 46.5 KiB 和 U1 的 34.5 KiB（最末扇区的启动脚本由 U2 提供）。Linux 在 J1 同时识别 Vendor HID 与只读 USB 存储。两颗固件已烧录并校验，整盘从设备读出与构建镜像具有相同 SHA-256；回读期间 CTRL 版本查询 200/200 成功。已从实际只读挂载目录用 Python 3.6 启动完整版，并经 Chromium 登录读取实物 J1 状态；该轮未接 UVC，未验证实物画面或真实键鼠。

从项目根目录构建两个配对镜像：

    make -C firmware disk-images VID=… HID_PID=… CTRL_PID=…

产物在 firmware/.build/ctrl-disk。核对 SHA256SUMS.disk；U1 首次用 LinkE/J7 写配对的 u1-with-ctrl-disk.hex，U2 可通过原厂 ISP 写 u2-with-ctrl-disk.bin。此目录的标准 u1-hid.hex / u2-controller.bin 名称也指向相同的完整镜像。只给 U1 做在线应用升级时，仍须用这个目录中的布局 2 在线镜像；它不会刷新 Flash 尾部的存储分片。两颗镜像之间用配对标识避免混读；更新盘内程序须为两颗写入同一批次的完整镜像。升级前先退出控制端并卸载盘，不要边读盘边改固件。

系统文件管理器中打开 SIMPLEKVM 盘，在盘的目录打开终端，执行：

    sh START.SH

源码 START.SH 有执行权限，START.BAT 没有。只读 FAT12 不存 Unix 执行位；新版目录项使当前 Linux 的 vfat/showexec 挂载把 START.SH 显示为 555、START.BAT 为 444。可以用 ./START.SH 启动；若其他主机以 noexec 挂载，仍可用 sh START.SH。脚本不依赖挂载路径，需要时会通过 sudo 启动主机的 Python。也可直接从任意目录运行：

    sh /run/media/wenyiyu/SIMPLEKVM/START.SH

若普通用户已配置 J1 hidraw 权限，可用 KVM_NO_SUDO=1 sh START.SH。不同桌面环境挂载目录可能不同。主机需要 Python 3.6+（含标准库 zlib、lzma）和浏览器；程序不会随插入自动执行，手动启动后会打开浏览器并预填令牌。Linux 启动脚本只在 Linux 使用。


## 原生 Windows

将同一发行包里的 START.BAT 和 KVM.PYZ 放在同一目录，双击 START.BAT，或在 CMD 运行：

    START.BAT

需要已安装原生 Windows Python 3.6+。推荐用仍受支持的 Python 3 版本。脚本使用系统的 py -3 或 python.exe，不需要 WSL、管理员权限、pip、FFmpeg 或改驱动。J1 保持 Windows 标准 HID 驱动，不要替换为 WinUSB。Windows N 版若缺 Media Foundation，需要启用系统的媒体功能包；摄像头权限须允许桌面应用访问。

    START.BAT --list-devices

多个 J1 时，可用 --device 指定枚举出的 HID 路径。Windows 列出系统视频输入；选中后才打开设备并协商原生 MJPEG。如果设备只提供 YUY2、H.264 等格式，界面会报不支持，不做转码。J1 和视频输入仍需各自接入 Windows 主机。

双启动器盘的执行权限版输出到 firmware/.build/ctrl-disk-exec；旧配对镜像保留在 firmware/.build/ctrl-disk-windows。两者 U1 镜像逐字节相同，权限版只需更新 U2。2026-12-20 已烧录实板 U1/U2，Linux 识别为 84 KiB 只读 SIMPLEKVM。整盘回读和构建镜像一致，读盘期间 CTRL 查询 200/200 成功。Windows/Linux 共用同一个完整 KVM.PYZ，配合 START.BAT、START.SH。Windows Python 3.6 已验证启动与网页认证，设备级验收仍需要在 Windows 上实际接入 J1 和 UVC 采集卡。

单按钮版配对固件位于 firmware/.build/ctrl-disk-one-button，已烧录两颗并从实板回读整盘比对。用盘内客户端和实际 J1 验证了同一按钮连接、断开、重连；启动器权限和 84 KiB 盘容量保持不变。上一版的回滚备份已另存。

完整版支持「屏幕校正」：在原始 MJPEG 画面上框选、拖动和调整边角，可用「识别黑边」给出建议框，点击「应用校正」才保存。设置按视频输入设备在本浏览器保存；可随时恢复原始画面。编辑时停止向远端发送键鼠输入。这是画面裁剪，不是 PY32 的绝对鼠标反馈校准。镜像在 firmware/.build/ctrl-disk-calibration，盘容量 85 KiB。已通过 CTRL 更新实板 U1 存储及 U2，整盘回读一致；从实盘启动后连接真实 J1，并用模拟 MJPEG 验证了框选裁剪。

屏幕校正的精调版可点选任意边或角，使用方向键每次移动 1 个原始像素，Shift＋方向键每次移动 10 个像素。所选点提供 4× 实时放大镜；Enter 应用，Esc 取消。85 KiB 配对镜像在 firmware/.build/ctrl-disk-crop-detail。

## OLED 主机状态

启动客户端即通过 J1 自动初始化 OLED，不用先在网页点「连接」。显示已连接的物理有线网卡或 Wi‑Fi 的 IPv4（不是监听地址，不显示 VPN、虚拟网卡或 169.254 自动地址）、CPU 利用率、物理内存总量（`TOTAL`）和空闲量（`FREE`，单位按数值自动选择 KiB/MiB/GiB 等），每 3 秒刷新；首次 CPU 采样或指标不可用时显示 `--`。没有符合条件的地址时显示 `IP -`。Linux 的 `FREE` 对应 `top` 的 free（`MemFree`），不含可回收缓存；Windows 使用系统报告的可用物理内存。仅显示主机信息，不改变监听地址或访问权限。

用 `--no-oled-status` 禁用自动显示。网页手动关屏或显示测试图会暂停状态刷新；再次初始化或开屏恢复。检测到 J1 拔出后会自动重试原 USB 口。

设备保持供电时，若控制端尚未启动，U2 固件会在 OLED 上显示 `SERVER OFFLINE`；运行中的控制端连续 10 秒没给 U2 发 OLED 保活，也会切回该提示。控制端恢复后自动恢复主机状态，无需连接网页。手动关屏不会被离线提示重新点亮；`--no-oled-status` 只隐藏在线主机状态。此功能需要配套的 U2 固件。

完整版的「采集分辨率」可切换 640×480、720p、1080p、1440p 和 4K，切换时重新打开所选输入。默认档沿用命令行的 `--size` 及驱动协商；手动选档只接受该分辨率的原生 MJPEG。采集卡不支持时会提示，不会用缩放伪装成对应档位。

点击远程画面或「捕获键鼠」后，浏览器不锁定系统鼠标，直接把指针在实际画面内的位置映射到 U1 的绝对 HID 坐标。移出视频区域或进入黑边不发送移动；如果在区域外抬键，仍会释放远端按钮。「显示本地光标」开启时，画面内的绿色光标直接跟随实际指针；关闭仅隐藏该光标，不影响被控电脑的指针。先用屏幕校正排除采集信号自身的黑边。窗口中可点击画面内的退出图标（悬停提示「退出捕获」，可拖动），或按 Esc 退出捕获；全屏时不显示该图标，按 Esc 可释放捕获；每次进入全屏时悬浮工具栏默认收起，只显示 FPS，点击 FPS 展开；如果正在捕获键鼠，会先释放捕获，不会向远端发送此点击。退出不向远端发送点击。多显示器时，绝对 HID 的目标屏幕由被控系统决定。

控制连接为 `/ws`，MJPEG 采集、设备选择和帧请求走独立的 `/video`。视频通道使用控制会话颁发的临时凭证，不接收键鼠；视频掉线不会切断控制连接。

浏览器按当前站点保存采集设备、各设备的分辨率和校正范围、画面填满、本地光标、滚轮灵敏度及两个浮动控件的位置。重新连接时会选回仍在的采集设备；设备不在时请手动选择。不会保存令牌、连接、捕获或菜单展开状态。
