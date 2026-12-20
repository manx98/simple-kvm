package main

import (
	"net/http/httptest"
	"testing"
	"time"
)

func TestLaunchToken(t *testing.T) {
	l, err := newLaunchToken()
	if err != nil {
		t.Fatal(err)
	}
	const host = "127.0.0.1:8780"
	h := l.handler(host, "example-access-token")
	request := func(method, dst, origin, remote, code string, want int) *httptest.ResponseRecorder {
		t.Helper()
		req := httptest.NewRequest(method, "http://"+dst+launchTokenPath, nil)
		req.RemoteAddr = remote
		req.Header.Set("Origin", origin)
		req.Header.Set("X-KVM-Launch", code)
		w := httptest.NewRecorder()
		h.ServeHTTP(w, req)
		if w.Code != want || w.Header().Get("Cache-Control") != "no-store" {
			t.Fatalf("response = %d, want %d, headers %v", w.Code, want, w.Header())
		}
		return w
	}
	valid := func(code string, want int) *httptest.ResponseRecorder {
		return request("POST", host, "http://"+host, "127.0.0.1:12345", code, want)
	}
	request("GET", host, "http://"+host, "127.0.0.1:12345", l.code, 403)
	request("POST", host, "http://elsewhere.local", "127.0.0.1:12345", l.code, 403)
	request("POST", "elsewhere.local", "http://elsewhere.local", "127.0.0.1:12345", l.code, 403)
	request("POST", host, "http://"+host, "192.0.2.1:12345", l.code, 403)
	valid("invalid-code", 401)
	now := l.expires
	l.expires = time.Now().Add(-time.Second)
	valid(l.code, 401)
	l.expires = now
	if got := valid(l.code, 200).Body.String(); got != "{\"token\":\"example-access-token\"}\n" {
		t.Fatalf("response = %q", got)
	}
	valid(l.code, 401)
}
