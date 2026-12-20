package main

import (
	"crypto/rand"
	"errors"
	"fmt"
	"sync"
	"time"
)

const (
	statusOp  byte = 0
	keyOp     byte = 1
	mouseOp   byte = 2
	releaseOp byte = 3
	switchOp  byte = 0x10
	oledInit  byte = 0x20
	oledChunk byte = 0x21
	oledPower byte = 0x22
)

type state struct {
	Route           byte `json:"route"`
	OLEDReady       bool `json:"oledReady"`
	OLEDOn          bool `json:"oledOn"`
	ReleasePending  bool `json:"releasePending"`
	SwitchAvailable bool `json:"switchAvailable"`
	HIDReady        bool `json:"hidReady"`
}

func decodeState(route, flags byte) state {
	return state{Route: route, OLEDReady: flags&1 != 0, OLEDOn: flags&2 != 0, ReleasePending: flags&4 != 0, SwitchAvailable: flags&8 != 0}
}

type device interface {
	command(byte, []byte) (state, error)
}
type rejection byte

func (e rejection) Error() string {
	m := map[rejection]string{1: "控制器忙", 2: "参数无效", 3: "HID 报文无效", 4: "HID 状态未知", 5: "HID 拒绝", 6: "OLED I²C 错误", 7: "切换未成功", 8: "固件不支持", 9: "OLED 尚未初始化", 10: "序号冲突"}
	if s, ok := m[e]; ok {
		return fmt.Sprintf("%s (0x%02x)", s, byte(e))
	}
	return fmt.Sprintf("控制器应答 0x%02x", byte(e))
}

func crc8(p []byte) (crc byte) {
	for _, b := range p {
		crc ^= b
		for i := 0; i < 8; i++ {
			if crc&0x80 != 0 {
				crc = (crc << 1) ^ 7
			} else {
				crc <<= 1
			}
		}
	}
	return
}
func encode(seq, op byte, p []byte) [65]byte {
	var f [65]byte // hidraw requires report-ID zero on output only
	f[1], f[2], f[3], f[4] = 0xa5, seq, op, byte(len(p))
	copy(f[5:64], p)
	f[64] = crc8(f[1:64])
	return f
}
func reply(p []byte, seq, op byte) (state, rejection, bool) {
	if len(p) != 64 || p[0] != 0x5a || p[1] != seq || p[3] != 4 ||
		p[4] != op || p[5] != 1 || crc8(p[:63]) != p[63] {
		return state{}, 0, false
	}
	for _, b := range p[8:63] {
		if b != 0 {
			return state{}, 0, false
		}
	}
	if p[6] > 2 && p[6] != 255 {
		return state{}, 0, false
	}
	return decodeState(p[6], p[7]), rejection(p[2]), true
}

type wire interface {
	exchange([65]byte, time.Time, func([]byte) bool) error
	close() error
}

type controller struct {
	mu     sync.Mutex
	open   func() (wire, error)
	link   wire
	seq    byte
	ready  bool
	opened bool
}

func (c *controller) drop() {
	c.ready = false
	if c.link != nil {
		_ = c.link.close()
		c.link = nil
	}
}
func (c *controller) command(op byte, data []byte) (state, error) {
	c.mu.Lock()
	defer c.mu.Unlock()
	if len(data) > 59 {
		return state{}, errors.New("报文过长")
	}
	input := op == keyOp || op == mouseOp
	if c.link == nil {
		var err error
		var seed [1]byte
		if _, err = rand.Read(seed[:]); err != nil {
			return state{}, err
		}
		if c.link, err = c.open(); err != nil {
			return state{}, err
		}
		reconnected := c.opened
		c.opened = true
		c.seq = seed[0]
		s, err := c.send(statusOp, nil)
		var reject rejection
		if err != nil && !errors.As(err, &reject) {
			return s, err
		}
		if op == releaseOp {
			return c.send(op, data)
		}
		s, err = c.send(releaseOp, nil)
		if err != nil && (!errors.As(err, &reject) || input) {
			return s, err
		}
		if input && reconnected {
			return state{}, errors.New("J1 已重新连接，旧输入未发送，请重新捕获键鼠")
		}
		if op == statusOp && err == nil {
			return s, nil
		}
	}
	if input && !c.ready {
		if s, err := c.send(releaseOp, nil); err != nil {
			return s, err
		}
	}
	return c.send(op, data)
}
func (c *controller) send(op byte, data []byte) (st state, err error) {
	for try := 0; try < 2; try++ {
		seq := c.seq
		c.seq++
		var status rejection
		err = c.link.exchange(encode(seq, op, data), time.Now().Add(160*time.Millisecond), func(b []byte) bool {
			var ok bool
			st, status, ok = reply(b, seq, op)
			return ok
		})
		if err != nil {
			c.drop()
			return st, fmt.Errorf("J1 通讯失败，命令未重发: %w", err)
		}
		hidOp := op == releaseOp || op == mouseOp || op == keyOp
		if status == 0 && hidOp {
			c.ready = true
		}
		if st.ReleasePending || (status != 0 && status != 10 && (hidOp || op == statusOp)) {
			c.ready = false
		}
		st.HIDReady = c.ready
		if status == 0 {
			return st, nil
		}
		if status != 10 || try != 0 {
			return st, status
		}
	}
	panic("unreachable")
}
func (c *controller) shutdown() { c.mu.Lock(); defer c.mu.Unlock(); c.drop() }

type mockDevice struct {
	mu      sync.Mutex
	st      state
	k       [8]byte
	buttons byte
	display [512]byte
}

func (m *mockDevice) command(op byte, p []byte) (state, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	switch op {
	case keyOp:
		copy(m.k[:], p)
	case mouseOp:
		m.buttons = p[0]
	case releaseOp:
		clear(m.k[:])
		m.buttons = 0
	case switchOp:
		m.st.Route = p[0]
	case oledInit:
		m.st.OLEDReady = true
		m.st.OLEDOn = true
		clear(m.display[:])
	case oledChunk:
		if !m.st.OLEDReady {
			return m.st, rejection(9)
		}
		if len(p) < 3 || int(p[0]) > 3 || int(p[1])+len(p)-2 > 128 {
			return m.st, rejection(2)
		}
		copy(m.display[int(p[0])*128+int(p[1]):], p[2:])
	case oledPower:
		if !m.st.OLEDReady {
			return m.st, rejection(9)
		}
		m.st.OLEDOn = p[0] != 0
	}
	m.st.SwitchAvailable = true
	m.st.HIDReady = true
	return m.st, nil
}
