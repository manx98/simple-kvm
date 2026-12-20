package main

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"time"

	"golang.org/x/sys/unix"
)

var rawName = regexp.MustCompile("^hidraw[0-9]+$")
var controllerDescriptor = []byte{0x06, 0, 0xff, 0x09, 1, 0xa1, 1, 0x15, 0, 0x26, 0xff, 0, 0x75, 8, 0x95, 64, 0x09, 2, 0x81, 2, 0x09, 3, 0x91, 2, 0xc0}

// Scan descriptors without opening or writing to any input device.
func findController(sysRoot string) (string, error) {
	entries, err := os.ReadDir(sysRoot)
	if err != nil {
		return "", fmt.Errorf("无法枚举 J1: %w", err)
	}
	var matches []string
	for _, entry := range entries {
		if !rawName.MatchString(entry.Name()) {
			continue
		}
		raw, err := os.ReadFile(filepath.Join(sysRoot, entry.Name(), "device", "report_descriptor"))
		if err == nil && bytes.Equal(raw, controllerDescriptor) {
			matches = append(matches, entry.Name())
		}
	}
	if len(matches) == 0 {
		return "", errors.New("未发现 J1 CTRL，请连接控制口")
	}
	if len(matches) != 1 {
		return "", errors.New("发现多个 J1 CTRL，请用 --device 明确选择")
	}
	return matches[0], nil
}

func controllerOpener(path string) func() (wire, error) {
	if path != "" && path != "auto" {
		return func() (wire, error) { return openRaw(path) }
	}
	const root = "/sys/class/hidraw"
	var usbPort string
	return func() (wire, error) {
		name, err := findController(root)
		if err != nil {
			return nil, err
		}
		hidPath, err := filepath.EvalSymlinks(filepath.Join(root, name, "device"))
		if err != nil {
			return nil, err
		}
		// The parent is the USB interface (e.g. 1-4.2:1.0). Its path
		// persists across a reboot of the device and hidraw renumbering.
		port := filepath.Dir(hidPath)
		if usbPort != "" && port != usbPort {
			return nil, errors.New("J1 已换 USB 口，重启控制端或用 --device 重新选择")
		}
		w, err := openRaw(filepath.Join("/dev", name))
		if err != nil {
			return nil, err
		}
		now, err := filepath.EvalSymlinks(filepath.Join(root, name, "device"))
		if err != nil || now != hidPath {
			_ = w.close()
			return nil, errors.New("J1 在连接中变化，请重试")
		}
		usbPort = port
		return w, nil
	}
}

type linuxWire struct{ fd int }

func openRaw(path string) (wire, error) {
	p, err := filepath.EvalSymlinks(path)
	if err != nil {
		return nil, fmt.Errorf("J1 设备未就绪: %w", err)
	}
	if filepath.Dir(p) != "/dev" || !rawName.MatchString(filepath.Base(p)) {
		return nil, errors.New("请选择 /dev/hidrawN 或其稳定符号链接")
	}
	fd, err := unix.Open(p, unix.O_RDWR|unix.O_CLOEXEC|unix.O_NONBLOCK|unix.O_NOFOLLOW, 0)
	if err != nil {
		return nil, err
	}
	ok := false
	defer func() {
		if !ok {
			_ = unix.Close(fd)
		}
	}()
	var st unix.Stat_t
	if err = unix.Fstat(fd, &st); err != nil {
		return nil, err
	}
	if st.Mode&unix.S_IFMT != unix.S_IFCHR {
		return nil, errors.New("J1 不是字符设备")
	}
	if err = unix.Flock(fd, unix.LOCK_EX|unix.LOCK_NB); err != nil {
		return nil, fmt.Errorf("J1 已被其它程序占用: %w", err)
	}
	syspath := fmt.Sprintf("/sys/dev/char/%d:%d/device/report_descriptor", unix.Major(uint64(st.Rdev)), unix.Minor(uint64(st.Rdev)))
	r, err := os.ReadFile(syspath)
	if err != nil {
		return nil, fmt.Errorf("无法读取 J1 HID 描述符: %w", err)
	}
	if !bytes.Equal(r, controllerDescriptor) {
		return nil, errors.New("HID 描述符不匹配：请选 CTRL 口，不是 J2 键鼠口")
	}
	ok = true
	return &linuxWire{fd}, nil
}
func (w *linuxWire) close() error { return unix.Close(w.fd) }
func (w *linuxWire) poll(events int16, deadline time.Time) error {
	p := []unix.PollFd{{Fd: int32(w.fd), Events: events}}
	for {
		d := time.Until(deadline)
		if d <= 0 {
			return os.ErrDeadlineExceeded
		}
		n, err := unix.Poll(p, int((d+time.Millisecond-1)/time.Millisecond))
		if err == unix.EINTR {
			continue
		}
		if err != nil {
			return err
		}
		if n == 0 {
			return os.ErrDeadlineExceeded
		}
		if p[0].Revents&(unix.POLLHUP|unix.POLLERR|unix.POLLNVAL) != 0 {
			return io.ErrUnexpectedEOF
		}
		if p[0].Revents&events != 0 {
			return nil
		}
	}
}
func (w *linuxWire) exchange(f [65]byte, deadline time.Time, accept func([]byte) bool) error {
	for {
		if err := w.poll(unix.POLLOUT, deadline); err != nil {
			return err
		}
		n, err := unix.Write(w.fd, f[:])
		if err == unix.EINTR || err == unix.EAGAIN {
			continue
		}
		if err != nil {
			return err
		}
		if n != len(f) {
			return io.ErrShortWrite
		}
		break
	}
	var buf [64]byte
	for {
		if err := w.poll(unix.POLLIN, deadline); err != nil {
			return err
		}
		n, err := unix.Read(w.fd, buf[:])
		if err == unix.EINTR || err == unix.EAGAIN {
			continue
		}
		if err != nil {
			return err
		}
		if n == 0 {
			return io.EOF
		}
		if accept(buf[:n]) {
			return nil
		}
	}
}
