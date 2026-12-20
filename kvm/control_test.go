package main

import (
	"errors"
	"io"
	"reflect"
	"testing"
	"time"
)

func response(seq, op, status, route, flags byte) []byte {
	p := make([]byte, 64)
	copy(p, []byte{0x5a, seq, status, 4, op, 1, route, flags})
	p[63] = crc8(p[:63])
	return p
}

type tape struct {
	calls  [][65]byte
	h      func([65]byte, func([]byte) bool) error
	closed bool
}

func (w *tape) exchange(p [65]byte, _ time.Time, accept func([]byte) bool) error {
	w.calls = append(w.calls, p)
	if w.h != nil {
		return w.h(p, accept)
	}
	accept(response(p[2], p[3], 0, 1, 8))
	return nil
}
func (w *tape) close() error { w.closed = true; return nil }
func TestProtocol(t *testing.T) {
	if crc8([]byte("123456789")) != 0xf4 {
		t.Fatal("CRC reference failed")
	}
	req := encode(19, mouseOp, []byte{1, 255, 2, 0})
	if req[0] != 0 || req[1] != 0xa5 || req[2] != 19 || req[4] != 4 || crc8(req[1:64]) != req[64] {
		t.Fatal(req)
	}
	resp := response(19, mouseOp, 0, 2, 15)
	st, _, ok := reply(resp, 19, mouseOp)
	if !ok || st != decodeState(2, 15) {
		t.Fatal(st)
	}
	for _, idx := range []int{0, 1, 3, 4, 5, 20, 63} {
		b := append([]byte(nil), resp...)
		b[idx] ^= 1
		if idx != 63 {
			b[63] = crc8(b[:63])
		}
		if _, _, ok = reply(b, 19, mouseOp); ok {
			t.Fatalf("accepted byte change %d", idx)
		}
	}
}
func TestNoHIDReplayOnAmbiguousFailure(t *testing.T) {
	w := &tape{}
	w.h = func(p [65]byte, accept func([]byte) bool) error {
		if p[3] == mouseOp {
			return io.EOF
		}
		accept(response(p[2], p[3], 0, 1, 8))
		return nil
	}
	c := controller{open: func() (wire, error) { return w, nil }}
	_, e := c.command(mouseOp, []byte{1, 1, 0, 0})
	if !errors.Is(e, io.EOF) || !w.closed {
		t.Fatal(e)
	}
	var ops []byte
	for _, p := range w.calls {
		ops = append(ops, p[3])
	}
	if !reflect.DeepEqual(ops, []byte{statusOp, releaseOp, mouseOp}) {
		t.Fatal(ops)
	}
}
func TestSequenceConflictMayRetry(t *testing.T) {
	w := &tape{}
	w.h = func(p [65]byte, accept func([]byte) bool) error {
		code := byte(0)
		if len(w.calls) == 1 {
			code = 10
		}
		accept(response(p[2], p[3], code, 0, 8))
		return nil
	}
	c := controller{link: w, seq: 255}
	_, e := c.command(switchOp, []byte{1})
	if e != nil || len(w.calls) != 2 || w.calls[0][2] != 255 || w.calls[1][2] != 0 {
		t.Fatal(e, w.calls)
	}
}
func TestInputValidation(t *testing.T) {
	for _, m := range []message{
		{Type: "mouse", X: -128}, {Type: "mouse", Buttons: 8}, {Type: "switch"},
		{Type: "keyboard", Modifiers: -1}, {Type: "keyboard", Keys: []int{4, 4}},
		{Type: "keyboard", Keys: []int{1}}, {Type: "keyboard", Keys: []int{4, 5, 6, 7, 8, 9, 10}},
		{Type: "oledPower"}, {Type: "raw", Token: "maintenance"},
	} {
		if _, _, e := m.hid(); e == nil {
			t.Fatalf("accepted %#v", m)
		}
	}
}

func TestReconnectDropsStaleInput(t *testing.T) {
	a, b := &tape{}, &tape{}
	a.h = func(p [65]byte, accept func([]byte) bool) error {
		if p[3] == mouseOp {
			return io.EOF
		}
		accept(response(p[2], p[3], 0, 0, 8))
		return nil
	}
	opens := 0
	c := controller{open: func() (wire, error) {
		opens++
		if opens == 1 {
			return a, nil
		}
		return b, nil
	}}
	if _, err := c.command(mouseOp, []byte{0, 4, 0, 0}); !errors.Is(err, io.EOF) {
		t.Fatal(err)
	}
	if _, err := c.command(mouseOp, []byte{0, 4, 0, 0}); err == nil {
		t.Fatal("stale mouse was replayed")
	}
	if len(b.calls) != 2 || b.calls[0][3] != statusOp || b.calls[1][3] != releaseOp {
		t.Fatal(b.calls)
	}
	if s, err := c.command(statusOp, nil); err != nil || !s.HIDReady {
		t.Fatal(s, err)
	}
}

func TestCTRLOnlineWhileHIDUnavailable(t *testing.T) {
	w := &tape{}
	w.h = func(p [65]byte, accept func([]byte) bool) error {
		code := byte(0)
		if p[3] == releaseOp {
			code = 4
		}
		accept(response(p[2], p[3], code, 0, 8))
		return nil
	}
	c := controller{open: func() (wire, error) { return w, nil }}
	if s, err := c.command(statusOp, nil); err != nil || s.HIDReady || !s.SwitchAvailable {
		t.Fatal(s, err)
	}
	if _, err := c.command(keyOp, make([]byte, 8)); err == nil {
		t.Fatal("unprepared HID accepted")
	}
	for _, p := range w.calls {
		if p[3] == keyOp {
			t.Fatal("sent unsafe input")
		}
	}
}
