//go:build !linux

package main

import (
	"context"
	"errors"
)

func openBrowser(context.Context, string) error {
	return errors.New("当前系统不支持自动打开浏览器")
}
