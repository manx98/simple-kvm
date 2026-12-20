package main

import (
	"context"
	"crypto/rand"
	"crypto/tls"
	"embed"
	"encoding/hex"
	"errors"
	"flag"
	"io/fs"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"regexp"
	"strings"
	"syscall"
	"time"
)

//go:embed all:web/dist
var assets embed.FS

func main() {
	addr := flag.String("listen", "127.0.0.1:8780", "HTTP(S) listen address")
	path := flag.String("device", "", "J1 controller: auto (default), /dev/hidrawN, or stable symlink")
	video := flag.String("video", "", "optional default MJPEG device /dev/videoN or stable symlink")
	res := flag.String("size", "1280x720", "UVC MJPEG capture size")
	fps := flag.Int("fps", 20, "UVC capture frame rate")
	tokenFile := flag.String("token-file", "", "access token file, 16–256 bytes; required for LAN")
	cert := flag.String("tls-cert", "", "TLS PEM certificate")
	key := flag.String("tls-key", "", "TLS PEM private key")
	mock := flag.Bool("mock", false, "simulate J1 and two MJPEG video sources")
	noBrowser := flag.Bool("no-browser", false, "do not open the browser on local startup")
	flag.Parse()
	host, _, err := net.SplitHostPort(*addr)
	if err != nil {
		log.Fatal(err)
	}
	isLocal := net.ParseIP(host) != nil && net.ParseIP(host).IsLoopback()
	hasTLS := *cert != "" && *key != ""
	if (*cert == "") != (*key == "") {
		log.Fatal("Provide both --tls-cert and --tls-key")
	}
	if !isLocal && (!hasTLS || *tokenFile == "") {
		log.Fatal("Non-loopback requires TLS and --token-file")
	}
	if *mock && (*path != "" || *video != "") {
		log.Fatal("--mock cannot be combined with real device flags")
	}
	if !regexp.MustCompile(`^[1-9][0-9]{1,3}x[1-9][0-9]{1,3}$`).MatchString(*res) || *fps < 1 || *fps > 60 {
		log.Fatal("Invalid --size or --fps")
	}
	var token string
	if *tokenFile != "" {
		info, err := os.Stat(*tokenFile)
		if err != nil {
			log.Fatal(err)
		}
		if !info.Mode().IsRegular() || info.Size() > 512 {
			log.Fatal("Token file must be a small, regular file")
		}
		b, err := os.ReadFile(*tokenFile)
		if err != nil {
			log.Fatal(err)
		}
		token = strings.TrimRight(string(b), "\r\n")
		if len(token) < 16 || len(token) > 256 {
			log.Fatal("Token must be 16–256 bytes")
		}
	} else {
		var b [24]byte
		if _, err := rand.Read(b[:]); err != nil {
			log.Fatal(err)
		}
		token = hex.EncodeToString(b[:])
		log.Printf("本次本地登录令牌: %s", token)
	}
	public, _ := fs.Sub(assets, "web/dist")
	if _, err = fs.Stat(public, "index.html"); err != nil {
		log.Fatal("Web build missing: run ./build.sh")
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	var d device
	if *mock {
		d = &mockDevice{}
	} else {
		c := &controller{open: controllerOpener(*path)}
		defer c.shutdown()
		d = c
	}
	a := &app{device: d, token: token, video: videoConfig{*video, *res, *fps, *mock}, root: ctx, mock: *mock}
	mux := http.NewServeMux()
	mux.HandleFunc("/ws", a.ws)
	mux.Handle("/", http.FileServer(http.FS(public)))
	h := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
		mux.ServeHTTP(w, r)
	})
	s := &http.Server{Addr: *addr, Handler: h, ReadHeaderTimeout: 3 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 8192}
	if hasTLS {
		pair, err := tls.LoadX509KeyPair(*cert, *key)
		if err != nil {
			log.Fatal(err)
		}
		s.TLSConfig = &tls.Config{Certificates: []tls.Certificate{pair}, MinVersion: tls.VersionTLS12}
	}
	listener, err := net.Listen("tcp", *addr)
	if err != nil {
		log.Fatal(err)
	}
	defer listener.Close()
	scheme := "http"
	if hasTLS {
		scheme = "https"
	}
	pageURL := scheme + "://" + listener.Addr().String()
	log.Printf("Simple KVM %s", pageURL)
	if !*noBrowser && isLocal {
		launchURL := pageURL
		if launch, err := newLaunchToken(); err == nil {
			mux.HandleFunc(launchTokenPath, launch.handler(listener.Addr().String(), token))
			launchURL += "/#launch=" + launch.code
		}
		go func() {
			if err := openBrowser(ctx, launchURL); err != nil && ctx.Err() == nil {
				log.Printf("未自动打开浏览器，请访问 %s（%v）", pageURL, err)
			}
		}()
	}
	stopped := make(chan struct{})
	go func() {
		defer close(stopped)
		<-ctx.Done()
		stop, done := context.WithTimeout(context.Background(), 2*time.Second)
		defer done()
		_ = s.Shutdown(stop)
		// Hijacked WebSockets aren't included in Shutdown; wait for input release.
		t := time.NewTicker(10 * time.Millisecond)
		defer t.Stop()
		for a.owner.Load() {
			select {
			case <-t.C:
			case <-stop.Done():
				return
			}
		}
	}()
	if hasTLS {
		err = s.ServeTLS(listener, "", "")
	} else {
		err = s.Serve(listener)
	}
	cancel()
	<-stopped
	if err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
}
