# Simple KVM 网页控制端

运行只需 Python 3.6+ 和浏览器，兼容 Linux 和原生 Windows。React 前端只在构建时需要 Node.js 22+，运行不需要 Node、pip 或 FFmpeg。设备盘启动、视频采集及权限说明见 [Python 客户端](python/README.md)。

## 构建与运行

在项目根目录运行：

```sh
sh kvm/build.sh
python3 kvm/simple-kvm-control.pyz
```

视频来自单独连接的 UVC HDMI 采集卡，以 MJPEG 传输。J1 CTRL 负责连控制端，J2 HID 接被控电脑。PC1、PC2 和断开只切换 USB-A 的数据通路；切换 USB 存储设备前先安全弹出。

React 界面参考 PY32 项目的 MyKVM，保留上游 [MIT 许可证](MYKVM-LICENSE)。

## 浏览器测试

安装 playwright-core 后，从项目根目录构建模拟包：

```sh
sh kvm/build.sh --mock --output /tmp/simple-kvm-test.pyz
cd kvm
export KVM_PYZ=/tmp/simple-kvm-test.pyz
export PLAYWRIGHT_ROOT=/path/to/playwright-core
node tests/browser-smoke.cjs
node tests/browser-launch.cjs
```

可选用 `CHROME` 指定 Chromium 二进制，`PYTHON` 指定 Python 解释器。真机采集验证用 `KVM_REAL_VIDEO=1`（不发送键鼠操作）；实机 J1/OLED 联调用 `KVM_REAL=1`（会显示 OLED 测试图）。
