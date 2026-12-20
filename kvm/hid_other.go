//go:build !linux

package main

import "errors"

func openRaw(string) (wire, error) {
	return nil, errors.New("真实 HID 只支持 Linux；此系统可用 --mock")
}

func controllerOpener(path string) func() (wire, error) {
	return func() (wire, error) { return openRaw(path) }
}
