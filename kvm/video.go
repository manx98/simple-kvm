package main

import (
	"bytes"
	"context"
	"errors"
	"image"
	"image/color"
	"image/jpeg"
	"sync"
	"time"
)

const frameMax = 8 << 20

type videoConfig struct {
	path, size string
	fps        int
	fake       bool
}
type videoFeed struct {
	mu    sync.Mutex
	frame []byte
	seq   uint64
	err   string
	done  chan struct{}
}

func (f *videoFeed) get() ([]byte, uint64, string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.frame, f.seq, f.err
}
func (f *videoFeed) publish(j []byte) {
	f.mu.Lock()
	f.seq++
	f.frame = j
	f.mu.Unlock()
}

func (v videoConfig) start(ctx context.Context) *videoFeed {
	f := &videoFeed{done: make(chan struct{})}
	go func() {
		defer close(f.done)
		err := v.capture(ctx, f)
		if ctx.Err() != nil {
			return
		}
		f.mu.Lock()
		if err != nil {
			f.err = err.Error()
		} else {
			f.err = "视频采集已停止"
		}
		f.mu.Unlock()
	}()
	return f
}
func (v videoConfig) capture(parent context.Context, f *videoFeed) error {
	if v.fake {
		return v.captureMock(parent, f)
	}
	if v.path == "" {
		return errors.New("未配置 UVC 视频采集设备")
	}
	return v.captureDevice(parent, f)
}

func (v videoConfig) startSession(parent context.Context) (*videoFeed, context.CancelFunc) {
	ctx, cancel := context.WithCancel(parent)
	return v.start(ctx), cancel
}

func (v videoConfig) captureMock(ctx context.Context, f *videoFeed) error {
	tick := time.NewTicker(time.Second / 12)
	defer tick.Stop()
	for i := 0; ; i++ {
		im := image.NewRGBA(image.Rect(0, 0, 640, 360))
		for y := 0; y < 360; y++ {
			for x := 0; x < 640; x++ {
				n := uint8(42 + ((x/70+y/70)%2)*34)
				p := color.RGBA{n, 120, n, 255}
				if v.path == "mock-b" {
					p = color.RGBA{125, n, n, 255}
				}
				if (x+i*10)%640 < 22 {
					p = color.RGBA{235, 235, 235, 255}
				}
				im.SetRGBA(x, y, p)
			}
		}
		var b bytes.Buffer
		if err := jpeg.Encode(&b, im, &jpeg.Options{Quality: 80}); err != nil {
			return err
		}
		f.mu.Lock()
		f.seq++
		f.frame = b.Bytes()
		f.mu.Unlock()
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-tick.C:
		}
	}
}
