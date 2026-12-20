package main

import (
	"crypto/rand"
	"crypto/subtle"
	"encoding/hex"
	"encoding/json"
	"net"
	"net/http"
	"sync/atomic"
	"time"
)

const launchTokenPath = "/_local/launch-token"

type launchToken struct {
	code    string
	expires time.Time
	used    atomic.Bool
}

func newLaunchToken() (*launchToken, error) {
	var secret [24]byte
	if _, err := rand.Read(secret[:]); err != nil {
		return nil, err
	}
	return &launchToken{code: hex.EncodeToString(secret[:]), expires: time.Now().Add(90 * time.Second)}, nil
}

func (l *launchToken) handler(host, token string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		ip, _, err := net.SplitHostPort(r.RemoteAddr)
		if r.Method != http.MethodPost || r.Host != host || !checkOrigin(r) || err != nil || !net.ParseIP(ip).IsLoopback() {
			http.Error(w, "Forbidden", http.StatusForbidden)
			return
		}
		code := r.Header.Get("X-KVM-Launch")
		if !time.Now().Before(l.expires) || subtle.ConstantTimeCompare([]byte(l.code), []byte(code)) != 1 || !l.used.CompareAndSwap(false, true) {
			http.Error(w, "Invalid or expired launch code", http.StatusUnauthorized)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(struct {
			Token string `json:"token"`
		}{token})
	}
}
