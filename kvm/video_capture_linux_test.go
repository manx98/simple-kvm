//go:build linux && cgo

package main

import (
	"bytes"
	"testing"
)

func TestJPEGPayload(t *testing.T) {
	frame := []byte{0xff, 0xd8, 0x42, 0xff, 0xd9}
	if got := jpegPayload(append(bytes.Clone(frame), 0, 0)); !bytes.Equal(got, frame) {
		t.Fatalf("padded frame: %x", got)
	}
	for _, bad := range [][]byte{nil, {0, 0}, {0xff, 0xd8}, {0x00, 0xd8, 0x42, 0xff, 0xd9}, {0xff, 0xd8, 0x42, 0xff, 0xd9, 1}} {
		if got := jpegPayload(bad); got != nil {
			t.Fatalf("accepted invalid frame %x", bad)
		}
	}
}
