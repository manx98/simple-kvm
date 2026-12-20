//go:build linux

package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"os/user"
	"strconv"
	"strings"
	"syscall"
	"time"
)

func openBrowser(ctx context.Context, url string) error {
	ctx, cancel := context.WithTimeout(ctx, 12*time.Second)
	defer cancel()
	cmd := exec.Command("/usr/bin/xdg-open", url)
	if os.Geteuid() == 0 {
		// If launched via sudo, use the caller's desktop, never a root browser.
		uid, err := strconv.ParseUint(os.Getenv("SUDO_UID"), 10, 32)
		if err != nil || uid == 0 {
			return errors.New("没有可用的非 root 桌面会话")
		}
		u, err := user.LookupId(strconv.FormatUint(uid, 10))
		if err != nil {
			return err
		}
		gid, err := strconv.ParseUint(u.Gid, 10, 32)
		if err != nil {
			return err
		}
		attr := &syscall.SysProcAttr{Credential: &syscall.Credential{Uid: uint32(uid), Gid: uint32(gid)}}
		runtime := "/run/user/" + u.Uid
		env := []string{"PATH=/usr/bin:/bin", "USER=" + u.Username, "LOGNAME=" + u.Username, "HOME=" + u.HomeDir, "XDG_RUNTIME_DIR=" + runtime, "DBUS_SESSION_BUS_ADDRESS=unix:path=" + runtime + "/bus"}
		manager := exec.CommandContext(ctx, "/usr/bin/systemctl", "--user", "show-environment")
		manager.Env, manager.SysProcAttr, manager.Dir = env, attr, u.HomeDir
		session, _ := manager.Output()
		for _, line := range strings.Split(string(session), "\n") {
			key, _, _ := strings.Cut(line, "=")
			switch key {
			case "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_CURRENT_DESKTOP", "DESKTOP_SESSION":
				env = append(env, line)
			}
		}
		cmd.Env, cmd.SysProcAttr, cmd.Dir = env, attr, u.HomeDir
	}
	env := cmd.Environ()
	hasDesktop := false
	for _, v := range env {
		if (strings.HasPrefix(v, "DISPLAY=") || strings.HasPrefix(v, "WAYLAND_DISPLAY=")) && !strings.HasSuffix(v, "=") {
			hasDesktop = true
		}
	}
	if !hasDesktop {
		return errors.New("未找到图形桌面")
	}
	cmd.Stdout, cmd.Stderr = io.Discard, io.Discard
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("系统浏览器启动失败: %w", err)
	}
	return nil
}
