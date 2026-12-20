package main

import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"net/http"
	"net/url"
	"strings"
	"sync/atomic"
	"time"

	"github.com/gorilla/websocket"
)

type message struct {
	Type        string
	Source      string
	Token       string
	ID          uint32
	Keys        []int
	Modifiers   int
	Buttons     int
	X, Y, Wheel int
	Route       *int
	Enabled     *bool
}
type outgoing struct {
	Type     string        `json:"type"`
	ID       uint32        `json:"id,omitempty"`
	Action   string        `json:"action,omitempty"`
	State    *state        `json:"state,omitempty"`
	Error    string        `json:"error,omitempty"`
	Mock     bool          `json:"mock,omitempty"`
	Video    bool          `json:"video,omitempty"`
	Sources  []videoSource `json:"sources,omitempty"`
	Selected string        `json:"selected,omitempty"`
}
type app struct {
	device device
	token  string
	video  videoConfig
	mock   bool
	owner  atomic.Bool
	root   context.Context
}

func (m message) hid() (byte, []byte, error) {
	invalid := errors.New("无效控制参数")
	switch m.Type {
	case "status":
		return statusOp, nil, nil
	case "release":
		return releaseOp, nil, nil
	case "keyboard":
		if m.Modifiers < 0 || m.Modifiers > 255 || len(m.Keys) > 6 {
			return 0, nil, invalid
		}
		p := make([]byte, 8)
		p[0] = byte(m.Modifiers)
		var seen [102]bool
		for i, k := range m.Keys {
			if k < 4 || k > 0x65 || seen[k] {
				return 0, nil, invalid
			}
			seen[k] = true
			p[i+2] = byte(k)
		}
		return keyOp, p, nil
	case "mouse":
		if m.Buttons < 0 || m.Buttons > 7 || m.X < -127 || m.X > 127 || m.Y < -127 || m.Y > 127 || m.Wheel < -127 || m.Wheel > 127 {
			return 0, nil, invalid
		}
		return mouseOp, []byte{byte(m.Buttons), byte(m.X), byte(m.Y), byte(m.Wheel)}, nil
	case "switch":
		if m.Route == nil || *m.Route < 0 || *m.Route > 2 {
			return 0, nil, invalid
		}
		return switchOp, []byte{byte(*m.Route)}, nil
	case "oledInit":
		return oledInit, nil, nil
	case "oledPower":
		if m.Enabled == nil {
			return 0, nil, invalid
		}
		b := byte(0)
		if *m.Enabled {
			b = 1
		}
		return oledPower, []byte{b}, nil
	}
	return 0, nil, errors.New("未知命令")
}

func checkOrigin(r *http.Request) bool {
	origin, err := url.Parse(r.Header.Get("Origin"))
	if err != nil || origin.Host == "" || origin.User != nil || origin.Path != "" || origin.RawQuery != "" || origin.Fragment != "" {
		return false
	}
	scheme := "http"
	if r.TLS != nil {
		scheme = "https"
	}
	return origin.Scheme == scheme && strings.EqualFold(origin.Host, r.Host)
}

func (a *app) ws(w http.ResponseWriter, r *http.Request) {
	u := websocket.Upgrader{CheckOrigin: checkOrigin, HandshakeTimeout: 3 * time.Second}
	c, err := u.Upgrade(w, r, nil)
	if err != nil {
		return
	}
	defer c.Close()
	c.SetReadLimit(2048)
	send := func(m outgoing) error {
		_ = c.SetWriteDeadline(time.Now().Add(300 * time.Millisecond))
		return c.WriteJSON(m)
	}
	c.SetReadDeadline(time.Now().Add(3 * time.Second))
	var m message
	if c.ReadJSON(&m) != nil || m.Type != "hello" || subtle.ConstantTimeCompare([]byte(m.Token), []byte(a.token)) != 1 {
		_ = send(outgoing{Type: "fatal", Error: "访问令牌无效"})
		return
	}
	if !a.owner.CompareAndSwap(false, true) {
		_ = send(outgoing{Type: "fatal", Error: "已有控制会话，请先在另一个窗口断开"})
		return
	}
	defer a.owner.Store(false)
	ctx, cancel := context.WithCancel(a.root)
	defer cancel()
	watcher := make(chan struct{})
	defer close(watcher)
	go func() {
		select {
		case <-ctx.Done():
			_ = c.Close()
		case <-watcher:
		}
	}()
	usedInput := false
	defer func() {
		if usedInput {
			_, _ = a.device.command(releaseOp, nil)
		}
	}()
	if send(outgoing{Type: "ready", Mock: a.mock, Video: true}) != nil {
		return
	}
	var feed *videoFeed
	var stopVideo context.CancelFunc
	defer func() {
		if stopVideo != nil {
			stopVideo()
		}
	}()
	var seen uint64
	var source string
	stopCapture := func() {
		if stopVideo != nil {
			stopVideo()
			select {
			case <-feed.done:
			case <-time.After(600 * time.Millisecond):
			}
		}
		stopVideo, feed, seen = nil, nil, 0
	}
	for {
		c.SetReadDeadline(time.Now().Add(1250 * time.Millisecond))
		kind, b, err := c.ReadMessage()
		if err != nil {
			return
		}
		m = message{}
		if kind != websocket.TextMessage || json.Unmarshal(b, &m) != nil {
			return
		}
		if m.Type == "videoList" {
			items, def := a.video.sources()
			if source != "" {
				def = source
			}
			if send(outgoing{Type: "videoSources", Sources: items, Selected: def}) != nil {
				return
			}
			continue
		}
		if m.Type == "videoSelect" {
			out := outgoing{Type: "result", ID: m.ID, Action: m.Type}
			if m.Source != "" {
				if _, err := a.video.selectSource(m.Source); err != nil {
					out.Error = err.Error()
				}
			}
			if out.Error == "" {
				stopCapture()
				source = m.Source
				out.Selected = source
			}
			if send(out) != nil {
				return
			}
			continue
		}
		if m.Type == "video" {
			if feed == nil {
				cfg, err := a.video.selectSource(source)
				if err != nil {
					if send(outgoing{Type: "videoError", Error: err.Error()}) != nil {
						return
					}
					continue
				}
				feed, stopVideo = cfg.startSession(ctx)
			}
			img, seq, msg := feed.get()
			if msg != "" {
				if send(outgoing{Type: "videoError", Error: msg}) != nil {
					return
				}
			} else if seq != 0 && seq != seen {
				seen = seq
				c.SetWriteDeadline(time.Now().Add(300 * time.Millisecond))
				if c.WriteMessage(websocket.BinaryMessage, img) != nil {
					return
				}
			} else if send(outgoing{Type: "videoWait"}) != nil {
				return
			}
			continue
		}
		if m.Type == "videoStop" {
			stopCapture()
			continue
		}
		if m.Type == "oledTest" {
			s, err := showOLEDTest(a.device)
			o := outgoing{Type: "result", ID: m.ID, Action: m.Type}
			var reject rejection
			if err == nil || errors.As(err, &reject) {
				o.State = &s
			}
			if err != nil {
				o.Error = err.Error()
			}
			if send(o) != nil {
				return
			}
			continue
		}
		op, p, err := m.hid()
		o := outgoing{Type: "result", ID: m.ID, Action: m.Type}
		if err == nil {
			if op == keyOp || op == mouseOp {
				usedInput = true
			}
			s, e := a.device.command(op, p)
			err = e
			var reject rejection
			if e == nil || errors.As(e, &reject) {
				o.State = &s
			}
			if op == releaseOp && e == nil {
				usedInput = false
			}
			if e != nil && usedInput && (op == keyOp || op == mouseOp || op == statusOp) {
				_, e = a.device.command(releaseOp, nil)
				if e == nil {
					usedInput = false
				}
			}
		}
		if err != nil {
			o.Error = err.Error()
		}
		if send(o) != nil {
			return
		}
	}
}
