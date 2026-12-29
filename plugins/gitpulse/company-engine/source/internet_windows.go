// A high-cost route enables sockets explicitly bound to the company NIC.
// Neither the existing default path nor system DNS belongs to this tunnel.
package main

import (
	"errors"
	"fmt"
	"golang.org/x/sys/windows"
	"net/netip"
)

const selectiveMetric = 6000

var defaultV4 = netip.MustParsePrefix("0.0.0.0/0")
var zero = netip.IPv4Unspecified()
var internetCheck = netip.MustParseAddr("1.1.1.1")

func bestIndex(addr netip.Addr) (uint32, error) {
	var i uint32
	err := windows.GetBestInterfaceEx(&windows.SockaddrInet4{Addr: addr.As4()}, &i)
	return i, err
}

func validateUplinks(before map[netip.Addr]uint32, own uint32, lookup func(netip.Addr) (uint32, error)) error {
	for host, expected := range before {
		idx, err := lookup(host)
		if err != nil || idx == 0 || idx == own || idx != expected {
			return errors.New("原网络出口已变化，已停止公司外网以保护其他应用")
		}
	}
	return nil
}

func (a *adapter) openInternet(p profile) (err error) {
	a.uplinks = make(map[netip.Addr]uint32)
	for _, ip := range append([]netip.Addr{internetCheck, netip.MustParseAddr("8.8.8.8"), p.portal}, p.Peers...) {
		idx, e := bestIndex(ip)
		if e != nil || idx == 0 || idx == a.index {
			return errors.New("无法确认原网络出口")
		}
		a.uplinks[ip] = idx
	}
	// Do not install /32 control or DNS routes, or change a physical adapter.
	a.link.Targets = []netip.Prefix{defaultV4}
	if err = a.luid.AddRoute(defaultV4, zero, selectiveMetric); err != nil {
		return fmt.Errorf("无法创建应用专用的公司外网路由: %w", err)
	}
	a.scoped = true
	if err = a.renewInternet(); err != nil {
		a.closeInternet()
	}
	return err
}

func (a *adapter) renewInternet() error {
	route, err := a.luid.Route(defaultV4, zero)
	if err != nil || route == nil || route.Metric != selectiveMetric {
		return errors.New("公司外网的应用路由已变化，已停止本次连接")
	}
	return validateUplinks(a.uplinks, a.index, bestIndex)
}

func (a *adapter) closeInternet() {
	if a.scoped {
		_ = a.luid.DeleteRoute(defaultV4, zero)
		a.scoped = false
	}
}
