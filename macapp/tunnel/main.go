// SPDX-License-Identifier: Apache-2.0
// Companion embedded Tailscale tunnel: joins a tailnet with tsnet (userspace,
// no root or system extension) and reverse-proxies HTTPS from
// https://<hostname>.<tailnet>.ts.net/ to the local Base at 127.0.0.1:8765.
package main

import (
	"bytes"
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"os/signal"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"

	"tailscale.com/tsnet"
)

type statusRecorder struct {
	http.ResponseWriter
	status int
}

func (s *statusRecorder) WriteHeader(code int) {
	s.status = code
	s.ResponseWriter.WriteHeader(code)
}

type Status struct {
	State    string `json:"state"`
	URL      string `json:"url,omitempty"`
	LoginURL string `json:"login_url,omitempty"`
	Error    string `json:"error,omitempty"`
	Node     string `json:"node,omitempty"`
}

// peerList is the dynamically allowed satellites (Tailscale IPs / names) that
// paired through the Mac app's Connect iPhone flow. The static --allow list
// still applies on top of it; an empty static list still means "any tailnet device".
type peerList struct {
	mu   sync.Mutex
	path string
}

func (p *peerList) read() []string {
	if p.path == "" {
		return nil
	}
	data, err := os.ReadFile(p.path)
	if err != nil {
		return nil
	}
	var list []string
	if json.Unmarshal(data, &list) != nil {
		return nil
	}
	return list
}

func (p *peerList) has(ip string) bool {
	for _, x := range p.read() {
		if strings.EqualFold(strings.TrimSpace(x), ip) {
			return true
		}
	}
	return false
}

func (p *peerList) add(ip string) {
	if p.path == "" || ip == "" {
		return
	}
	p.mu.Lock()
	defer p.mu.Unlock()
	list := p.read()
	for _, x := range list {
		if strings.EqualFold(strings.TrimSpace(x), ip) {
			return
		}
	}
	list = append(list, ip)
	data, err := json.MarshalIndent(list, "", "  ")
	if err != nil {
		return
	}
	_ = os.MkdirAll(filepath.Dir(p.path), 0700)
	tmp := p.path + ".tmp"
	if os.WriteFile(tmp, data, 0600) == nil {
		_ = os.Rename(tmp, p.path)
	}
}

func isPairingPath(path string) bool {
	switch path {
	case "/app", "/app/", "/app/app.js", "/app/app.css", "/app/sw.js", "/app/manifest.webmanifest",
		"/app/icon-180.png", "/app/icon-512.png", "/api/health", "/api/pair/claim":
		return true
	}
	return false
}

// bufferedResponse lets the tunnel see the Base's reply to /api/pair/claim
// before forwarding it, so a device is only allowed after a valid pairing code.
type bufferedResponse struct {
	header http.Header
	status int
	body   bytes.Buffer
}

func (b *bufferedResponse) Header() http.Header { return b.header }
func (b *bufferedResponse) WriteHeader(code int) { b.status = code }
func (b *bufferedResponse) Write(p []byte) (int, error) {
	if b.status == 0 {
		b.status = 200
	}
	return b.body.Write(p)
}

func main() {
	hostname := flag.String("hostname", "companion-base", "Tailscale node hostname")
	authKey := flag.String("authkey", "", "Tailscale auth key (empty = interactive login link)")
	stateDir := flag.String("state-dir", "", "tsnet state directory")
	statusPath := flag.String("status", "", "path to write status JSON")
	target := flag.String("target", "https://127.0.0.1:8765", "local Base URL to proxy")
	allow := flag.String("allow", "", "comma-separated allowed satellite Tailscale IPs (100.x), e.g. 100.64.0.10 (empty = any tailnet device)")
	allowedFile := flag.String("allowed-file", "", "path to JSON list of dynamically paired peer IPs")
	flag.Parse()
	if *authKey == "" {
		*authKey = os.Getenv("COMPANION_TS_AUTHKEY")
	}

	var mu sync.Mutex
	writeStatus := func(st Status) {
		if *statusPath == "" {
			return
		}
		mu.Lock()
		defer mu.Unlock()
		b, _ := json.MarshalIndent(st, "", "  ")
		tmp := *statusPath + ".tmp"
		if os.WriteFile(tmp, b, 0600) == nil {
			_ = os.Rename(tmp, *statusPath)
		}
	}
	fail := func(msg string) {
		log.Println("error:", msg)
		writeStatus(Status{State: "error", Error: msg})
		os.Exit(1)
	}

	if *stateDir == "" {
		fail("state-dir is required")
	}
	if err := os.MkdirAll(*stateDir, 0700); err != nil {
		fail(err.Error())
	}
	targetURL, err := url.Parse(*target)
	if err != nil {
		fail(err.Error())
	}

	srv := &tsnet.Server{
		Hostname: *hostname,
		Dir:      *stateDir,
		AuthKey:  *authKey,
		Logf: func(format string, args ...any) {
			msg := fmt.Sprintf(format, args...)
			if idx := strings.Index(msg, "https://login.tailscale.com"); idx >= 0 {
				u := msg[idx:]
				if end := strings.IndexAny(u, " \t\r\n"); end > 0 {
					u = u[:end]
				}
				writeStatus(Status{State: "login", LoginURL: u})
				log.Printf("login URL: %s", u)
				return
			}
			// Keep the log quiet when idle: only errors and warnings.
			low := strings.ToLower(msg)
			if strings.Contains(low, "error") || strings.Contains(low, "failed") || strings.Contains(low, "panic") {
				log.Print(msg)
			}
		},
	}
	defer srv.Close()
	writeStatus(Status{State: "starting"})

	// Exit if the Companion app that launched us dies, so no orphaned helper
	// keeps the Tailscale node (and state directory) busy.
	go func(originalParent int) {
		for {
			if os.Getppid() != originalParent {
				log.Println("parent app exited; stopping tunnel")
				writeStatus(Status{State: "stopped"})
				os.Exit(0)
			}
			time.Sleep(2 * time.Second)
		}
	}(os.Getppid())

	// Bring the node up first (interactive login link if no auth key).
	upCtx, upCancel := context.WithTimeout(context.Background(), 90*time.Second)
	st, err := srv.Up(upCtx)
	upCancel()
	if err != nil {
		fail("Tailscale up: " + err.Error())
	}
	dnsName := ""
	if st != nil && st.Self != nil {
		dnsName = strings.TrimSuffix(st.Self.DNSName, ".")
	}
	urlHost := dnsName
	if urlHost == "" {
		urlHost = *hostname
	}
	appURL := "https://" + urlHost + "/app/"

	// Serve TLS from the cached Let's Encrypt certificate files written by
	// Tailscale's ACME client. tsnet.ListenTLS calls the LocalAPI cert endpoint
	// on every TLS handshake, which can deadlock on macOS; loading the files
	// directly avoids that path entirely. Fall back to ListenTLS only when
	// there is no usable cached certificate (first run or about to expire).
	var ln net.Listener
	certFile := filepath.Join(*stateDir, "certs", urlHost+".crt")
	keyFile := filepath.Join(*stateDir, "certs", urlHost+".key")
	useCached := false
	if cert, certErr := tls.LoadX509KeyPair(certFile, keyFile); certErr == nil {
		if leaf, leafErr := x509.ParseCertificate(cert.Certificate[0]); leafErr == nil && time.Now().Before(leaf.NotAfter.Add(-24*time.Hour)) {
			useCached = true
			rawLn, listenErr := srv.Listen("tcp", ":443")
			if listenErr != nil {
				fail("Tailscale listener: " + listenErr.Error())
			}
			ln = tls.NewListener(rawLn, &tls.Config{Certificates: []tls.Certificate{cert}})
			log.Printf("serving HTTPS from cached certificate %s", certFile)
		}
	}
	if !useCached {
		log.Printf("no usable cached certificate; falling back to tsnet ListenTLS")
		ln, err = srv.ListenTLS("tcp", ":443")
		if err != nil {
			fail("Tailscale listener: " + err.Error())
		}
	}
	defer ln.Close()

	allowed := []string{}
	for _, a := range strings.Split(*allow, ",") {
		if a = strings.TrimSpace(a); a != "" {
			allowed = append(allowed, a)
		}
	}

	proxy := httputil.NewSingleHostReverseProxy(targetURL)
	proxy.Transport = &http.Transport{
		TLSClientConfig:      &tls.Config{InsecureSkipVerify: true}, // loopback only
		DialContext:          (&net.Dialer{Timeout: 8 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
		TLSHandshakeTimeout:  8 * time.Second,
		ResponseHeaderTimeout: 20 * time.Second,
		IdleConnTimeout:      30 * time.Second,
		MaxIdleConnsPerHost:  8,
	}
	proxy.ErrorHandler = func(w http.ResponseWriter, r *http.Request, err error) {
		log.Printf("proxy error %s %s: %v", r.Method, r.URL.Path, err)
		http.Error(w, "Bad Gateway", http.StatusBadGateway)
	}

	dynamicAllowed := &peerList{path: *allowedFile}
	handler := http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		started := time.Now()
		remoteHost, _, splitErr := net.SplitHostPort(r.RemoteAddr)
		if splitErr != nil {
			remoteHost = r.RemoteAddr
		}
		// Pass the authenticated tailnet peer to the Base for pairing records;
		// never trust a client-supplied peer header.
		r.Header.Del("X-Companion-Peer")
		if remoteHost != "" {
			r.Header.Set("X-Companion-Peer", remoteHost)
		}
		if len(allowed) > 0 {
			peerOK := false
			for _, want := range allowed {
				if want != "" && strings.EqualFold(want, remoteHost) {
					peerOK = true
					break
				}
			}
			if !peerOK && dynamicAllowed.has(remoteHost) {
				peerOK = true
			}
			if !peerOK && !isPairingPath(r.URL.Path) {
				log.Printf("denied %s %s from %s (not in allowlist)", r.Method, r.URL.Path, remoteHost)
				http.Error(w, "Forbidden: this device is not the paired Companion satellite.", http.StatusForbidden)
				return
			}
		}
		if r.Method == http.MethodPost && r.URL.Path == "/api/pair/claim" {
			buf := &bufferedResponse{header: make(http.Header)}
			proxy.ServeHTTP(buf, r)
			status := buf.status
			if status == 0 {
				status = 200
			}
			if status == 200 && len(allowed) > 0 && remoteHost != "" {
				dynamicAllowed.add(remoteHost)
				log.Printf("paired device %s added to allowlist", remoteHost)
			}
			for k, vals := range buf.header {
				for _, v := range vals {
					w.Header().Add(k, v)
				}
			}
			w.WriteHeader(status)
			_, _ = w.Write(buf.body.Bytes())
			if elapsed := time.Since(started); elapsed > 2*time.Second {
				log.Printf("slow %s %s -> %d in %s", r.Method, r.URL.Path, status, elapsed.Round(time.Millisecond))
			}
			return
		}
		rec := &statusRecorder{ResponseWriter: w, status: 200}
		proxy.ServeHTTP(rec, r)
		if elapsed := time.Since(started); elapsed > 2*time.Second {
			log.Printf("slow %s %s -> %d in %s", r.Method, r.URL.Path, rec.status, elapsed.Round(time.Millisecond))
		}
	})

	writeStatus(Status{State: "running", URL: appURL, Node: urlHost})
	server := &http.Server{Handler: handler, ReadHeaderTimeout: 10 * time.Second, IdleTimeout: 60 * time.Second}
	go func() {
		if err := server.Serve(ln); err != nil && err != http.ErrServerClosed {
			log.Println("server stopped:", err)
		}
	}()

	sig := make(chan os.Signal, 1)
	signal.Notify(sig, syscall.SIGTERM, syscall.SIGINT)
	<-sig
	writeStatus(Status{State: "stopped"})
	shutdownCtx, shutdownCancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer shutdownCancel()
	_ = server.Shutdown(shutdownCtx)
}
