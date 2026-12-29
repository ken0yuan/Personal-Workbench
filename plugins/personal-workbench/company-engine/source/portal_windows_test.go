package main

import (
	"context"
	"errors"
	"net/netip"
	"os"
	"strings"
	"testing"
	"time"
)

func TestCompanyRoutePlan(t *testing.T) {
	ip := netip.MustParseAddr("192.0.2.45")
	original := map[netip.Addr]uint32{ip: 11, internetCheck: 12}
	lookup := func(addr netip.Addr) (uint32, error) { return original[addr], nil }
	if selectiveMetric <= 1000 || validateUplinks(original, 58, lookup) != nil {
		t.Fatal("independent routes not preserved")
	}
	for _, idx := range []uint32{0, 58, 13} {
		if validateUplinks(original, 58, func(addr netip.Addr) (uint32, error) {
			if addr == ip {
				return idx, nil
			}
			return lookup(addr)
		}) == nil {
			t.Fatal("unexpected route change allowed")
		}
	}
	if validateUplinks(original, 58, func(netip.Addr) (uint32, error) { return 11, errors.New("missing") }) == nil {
		t.Fatal("lookup failure accepted")
	}
	p := profile{Name: "corp-000000000000", ID: strings.Repeat("1", 32), Mode: "internet", Gateway: ip.String(), Port: 443, Client: netip.MustParseAddr("10.251.1.2")}
	if p.validate() != nil || p.checkGateway(context.Background()) != nil || p.portal != ip {
		t.Fatal("company profile")
	}
	p.Mode = "server"
	if p.validate() == nil {
		t.Fatal("server accepted")
	}
	p.Mode = "internet"
	p.DNS = []netip.Addr{ip}
	if p.checkGateway(context.Background()) == nil {
		t.Fatal("loop allowed")
	}
	p.DNS = []netip.Addr{netip.MustParseAddr("192.0.2.53")}
	if p.checkGateway(context.Background()) != nil || len(p.Targets) != 0 {
		t.Fatal("DNS must not acquire a host route")
	}
}
func TestSelectedCompanyHandshake(t *testing.T) {
	addr := os.Getenv("GITPULSE_CHECK_SELECTED_PORTAL")
	if addr == "" {
		t.Skip("explicit non-auth check only")
	}
	ep, err := netip.ParseAddrPort(addr)
	if err != nil {
		t.Fatal("invalid portal")
	}
	p := profile{Gateway: ep.Addr().String(), Port: int(ep.Port())}
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	opt := p.tlsConfig()
	protocol, err := identify(ctx, &opt)
	if err != nil {
		var review *certificateReview
		var failure *responseError
		if errors.As(err, &review) {
			t.Log("requires independent certificate SHA-256 confirmation")
			return
		}
		if errors.As(err, &failure) {
			t.Log("certificate check failed", failure.code)
			return
		}
		t.Fatal("gateway handshake unsuccessful (address omitted)")
	}
	t.Log("verified company gateway, protocol", protocol)
}
