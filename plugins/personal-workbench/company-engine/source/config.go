package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/netip"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"time"

	"golang.org/x/sys/windows"
	"univpn.local/desktop/internal/vpn"
)

var nameRE = regexp.MustCompile("^[a-z][a-z0-9-]{0,23}$")
var hostRE = regexp.MustCompile("^[a-zA-Z0-9.-]{1,253}$")
var idRE = regexp.MustCompile("^[0-9a-f]{32}$")

type profile struct {
	Name     string
	ID       string
	Gateway  string
	Port     int
	Pin      string
	Protocol string
	Client   netip.Addr
	Targets  []netip.Prefix `json:"-"`
	Mode     string
	DNS      []netip.Addr
	Peers    []netip.Addr
	portal   netip.Addr
}

func (p profile) tlsConfig() vpn.TLSOptions {
	return vpn.TLSOptions{Gateway: net.JoinHostPort(p.Gateway, strconv.Itoa(p.Port)), PinSHA256: p.Pin, Portal: p.portal}
}

// The Python UI creates the same target without putting credentials in a file.
func (p profile) vaultTarget() string {
	scope := fmt.Sprintf("%s\n%d\n%s\n%s", strings.ToLower(p.Gateway), p.Port, strings.ToLower(p.Pin), p.ID)
	return fmt.Sprintf("GitPulse Company/%s/%x", p.Name, sha256.Sum256([]byte(scope)))
}

func (p profile) validate() error {
	if !nameRE.MatchString(p.Name) || !idRE.MatchString(p.ID) || !hostRE.MatchString(p.Gateway) || p.Port < 1 || p.Port > 65535 {
		return errors.New("连接名称、网关或标识无效")
	}
	if p.Pin != "" {
		if raw, err := hex.DecodeString(p.Pin); err != nil || len(raw) != sha256.Size {
			return errors.New("网关证书指纹格式不正确")
		}
	}
	if p.Mode != "internet" || !strings.HasPrefix(p.Name, "corp-") || !p.Client.Is4() || !p.Client.IsPrivate() || len(p.DNS) > 4 || len(p.Peers) > 16 {
		return errors.New("公司外网配置无效")
	}
	seen := map[netip.Addr]bool{}
	for _, a := range append(append([]netip.Addr{}, p.DNS...), p.Peers...) {
		if !a.Is4() || !a.IsGlobalUnicast() || a == p.Client || seen[a] {
			return errors.New("DNS 或专线网关地址冲突")
		}
		seen[a] = true
	}
	return nil
}

func loadProfile(name string) (profile, error) {
	var p profile
	if !nameRE.MatchString(name) {
		return p, errors.New("无效实例名")
	}
	root, err := windows.KnownFolderPath(windows.FOLDERID_LocalAppData, 0)
	if err != nil {
		return p, err
	}
	path := filepath.Join(root, "GitPulse", "Company", name, "profile.json")
	file, err := os.Open(path)
	if err != nil {
		return p, errors.New("无法读取当前用户的配置。请用同一账户确认 UAC 提示")
	}
	defer file.Close()
	stat, err := file.Stat()
	if err != nil || !stat.Mode().IsRegular() || stat.Size() > 65536 {
		return p, errors.New("连接配置不是有效的本地文件")
	}
	data := make([]byte, int(stat.Size()))
	if _, err := io.ReadFull(file, data); err != nil {
		return p, errors.New("无法读取连接配置")
	}
	if json.Unmarshal(data, &p) != nil || p.Name != name {
		return p, errors.New("连接配置无效")
	}
	return p, p.validate()
}

func (p *profile) checkGateway(ctx context.Context) error {
	ctx, cancel := context.WithTimeout(ctx, 12*time.Second)
	defer cancel()
	addrs, err := net.DefaultResolver.LookupNetIP(ctx, "ip4", p.Gateway)
	if err != nil || len(addrs) == 0 {
		return errors.New("无法解析公司网关 IPv4 地址")
	}
	p.portal = addrs[0].Unmap()
	if !p.portal.Is4() || !p.portal.IsGlobalUnicast() || p.portal == p.Client {
		return errors.New("公司网关地址无效")
	}
	for _, dns := range p.DNS {
		if dns == p.portal {
			return errors.New("DNS 与公司网关冲突")
		}
	}
	// DNS selection is per workload. No system-wide DNS route is installed.
	return nil
}
