//go:build !linux || !cgo

package main

import (
	"context"
	"errors"
)

func (v videoConfig) captureDevice(context.Context, *videoFeed) error {
	return errors.New("真实 MJPEG 采集需要启用 CGO 的 Linux 版控制端")
}
