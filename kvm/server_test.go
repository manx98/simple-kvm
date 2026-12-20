package main

import (
	"bytes"
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/gorilla/websocket"
)

func dialTest(t *testing.T, s *httptest.Server, origin, token string) (*websocket.Conn, outgoing) {
	t.Helper()
	w, _, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(s.URL, "http"), http.Header{"Origin": {origin}})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { w.Close() })
	w.SetReadDeadline(time.Now().Add(5 * time.Second))
	if e := w.WriteJSON(message{Type: "hello", Token: token}); e != nil {
		t.Fatal(e)
	}
	var out outgoing
	if e := w.ReadJSON(&out); e != nil {
		t.Fatal(e)
	}
	return w, out
}
func TestSessionAuthenticationSwitchAndRelease(t *testing.T) {
	d := &mockDevice{}
	a := app{device: d, token: "dummy-secret", root: context.Background()}
	s := httptest.NewServer(http.HandlerFunc(a.ws))
	defer s.Close()
	for _, origin := range []string{"", "https://other.example", strings.Replace(s.URL, "http:", "https:", 1)} {
		w, res, err := websocket.DefaultDialer.Dial("ws"+strings.TrimPrefix(s.URL, "http"), http.Header{"Origin": {origin}})
		if w != nil {
			w.Close()
		}
		if err == nil || res == nil || res.StatusCode != 403 {
			t.Fatalf("origin %q allowed", origin)
		}
	}
	_, bad := dialTest(t, s, s.URL, "wrong")
	if bad.Type != "fatal" {
		t.Fatal(bad)
	}
	w, out := dialTest(t, s, s.URL, a.token)
	if out.Type != "ready" {
		t.Fatal(out)
	}
	_, busy := dialTest(t, s, s.URL, a.token)
	if busy.Type != "fatal" {
		t.Fatal(busy)
	}
	send := func(m message) outgoing {
		t.Helper()
		if err := w.WriteJSON(m); err != nil {
			t.Fatal(err)
		}
		var o outgoing
		if err := w.ReadJSON(&o); err != nil {
			t.Fatal(err)
		}
		if o.Type != "result" || o.ID != m.ID || o.Error != "" || o.State == nil {
			t.Fatal(o)
		}
		return o
	}
	r := 2
	if got := send(message{Type: "switch", Route: &r, ID: 1}); got.State.Route != 2 {
		t.Fatal(got)
	}
	send(message{Type: "oledInit", ID: 2})
	stop := false
	if got := send(message{Type: "oledPower", Enabled: &stop, ID: 3}); got.State.OLEDOn {
		t.Fatal(got)
	}
	if got := send(message{Type: "oledTest", ID: 4}); !got.State.OLEDOn {
		t.Fatal(got)
	}
	d.mu.Lock()
	testImage := d.display == oledPattern()
	d.mu.Unlock()
	if !testImage {
		t.Fatal("OLED pages incomplete")
	}
	send(message{Type: "keyboard", Keys: []int{4}, Modifiers: 2})
	send(message{Type: "mouse", Buttons: 1, X: -5})
	d.mu.Lock()
	held := d.k[0] == 2 && d.k[2] == 4 && d.buttons == 1
	d.mu.Unlock()
	if !held {
		t.Fatal("input was not held")
	}
	w.Close()
	until := time.Now().Add(time.Second)
	for a.owner.Load() && time.Now().Before(until) {
		time.Sleep(time.Millisecond)
	}
	d.mu.Lock()
	defer d.mu.Unlock()
	if a.owner.Load() || d.k != [8]byte{} || d.buttons != 0 {
		t.Fatal("disconnect did not release")
	}
}
func TestLatestJPEG(t *testing.T) {
	frame := []byte{0xff, 0xd8, 0x42, 0xff, 0xd9}
	f := &videoFeed{}
	f.publish([]byte{0})
	f.publish(frame)
	got, seq, _ := f.get()
	if seq != 2 || !bytes.Equal(got, frame) {
		t.Fatal(seq, got)
	}
}
func TestSyntheticMJPEGOverWebsocket(t *testing.T) {
	a := app{device: &mockDevice{}, token: "dummy-secret", video: videoConfig{fake: true}, root: context.Background()}
	s := httptest.NewServer(http.HandlerFunc(a.ws))
	defer s.Close()
	w, out := dialTest(t, s, s.URL, a.token)
	if out.Type != "ready" || !out.Video {
		t.Fatal(out)
	}
	for i := 0; i < 45; i++ {
		if err := w.WriteJSON(message{Type: "video"}); err != nil {
			t.Fatal(err)
		}
		kind, b, err := w.ReadMessage()
		if err != nil {
			t.Fatal(err)
		}
		if kind == websocket.BinaryMessage && len(b) > 100 && b[0] == 255 && b[1] == 216 {
			return
		}
		if !bytes.Contains(b, []byte("videoWait")) {
			t.Fatalf("%s", b)
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("no JPEG")
}
