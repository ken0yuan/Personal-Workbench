"""Discover network exits and open a private connection to one requested public service."""
from contextlib import closing
import base64
import hmac
import ipaddress
import os
from pathlib import Path
import re
import secrets
import select
import socket
import socketserver
import ssl
import struct
import subprocess
import threading
import time

import lines

EXITS={"direct":"直连", "company":"公司外网", "flclash":"FlClash"}
_guard=threading.Lock()
_cached=((),0,None)


def physical(adapters):
    """Only physical adapters with an active default route qualify as direct."""
    global _cached
    key = tuple(sorted(adapters.items()))
    with _guard:
        if _cached[0] == key and time.monotonic() < _cached[1]:
            return _cached[2]
        command = (
            "$ErrorActionPreference='Stop';"
            "$ids=@(Get-NetAdapter -Physical | Where-Object Status -eq 'Up' | "
            "Select-Object -ExpandProperty InterfaceIndex);"
            "Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -PolicyStore ActiveStore | "
            "Where-Object { $ids -contains $_.InterfaceIndex } | "
            "Sort-Object { $_.InterfaceMetric + $_.RouteMetric } | "
            "Select-Object -First 1 -ExpandProperty InterfaceIndex"
        )
        exe = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        idx = None
        try:
            out = subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-Command", command],
                                 stdin=subprocess.DEVNULL, capture_output=True, timeout=7,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
            if not out.returncode and out.stdout.strip().isdigit() and int(out.stdout) in adapters:
                idx = int(out.stdout)
        except (OSError, subprocess.TimeoutExpired):
            pass
        _cached = key, time.monotonic() + (45 if idx else 5), idx
        return idx


def describe(adapters, companies, servers, clash, conns, procs, best):
    def nic(i):
        label, addr = adapters.get(i, ("", ""))
        return dict(index=i or 0, interface=label, ip=addr, ready=bool(label and addr))
    owners = {v[1]: i for i, v in adapters.items()}
    direct = nic(physical(adapters))
    office = [(k, row) for k, row in companies.items() if row.get("ready")]
    company = nic(None)
    if len(office) == 1:
        k, row = office[0]
        i = owners.get(row["ip"])
        if i and adapters[i][0] == "UV2-" + k:
            company = dict(nic(i), label=row["label"], primary=row.get("primary", False))
    active = [(procs.get(c.pid, ""), c.laddr.ip, c.raddr.ip, c.raddr.port)
              for c in conns if c.status == "ESTABLISHED" and c.raddr]
    upstream = sorted({adapters[owners[local]][0] for proc, local, remote, port in active
                       if proc == "flclashcore.exe" and local in owners and not remote.startswith("127.")})
    proxy = dict(ready=bool(clash.get("listening")), port=clash.get("port"), via=upstream,
                 interface="FlClash", ip="127.0.0.1", mode=clash.get("mode",""))
    routes = []
    for group, items in (("company", companies), ("server", servers)):
        for name, row in items.items():
            if not row.get("gateway"):
                continue
            host, port = row["gateway"].rsplit(":", 1)
            owners_ok = ("personalworkbench.selective.exe","gitpulse.internet.exe","gitpulse.selective.exe") if group == "company" else ("univpn-engine.exe",)
            actual = {owners[local] for proc, local, remote, number in active
                      if proc in owners_ok and local in owners and host == remote and str(number) == port}
            idx = next(iter(actual)) if len(actual) == 1 else None
            if not actual:
                try:
                    idx = best(str(ipaddress.IPv4Address(host)))
                except (ValueError, OSError):
                    pass
            routes.append(dict(key=name, label=row["label"], gateway=row["gateway"],
                               state=row["state"], observed=len(actual)==1, **nic(idx)))
    default = nic(best("1.1.1.1"))
    return dict(routes=routes, default=default, paths=dict(direct=direct,company=company,flclash=proxy))


def current():
    import network_panel as n
    import company
    lines.require(n.psutil is not None, "读取网卡需要 psutil。")
    conns = n.psutil.net_connections("tcp4")
    procs = {p.pid:(p.info["name"] or "").lower() for p in n.psutil.process_iter(["name"])}
    adapters = n.interfaces()
    return describe(adapters, company.status(adapters,n.best_interface), {},
                    n.clash_status(conns,procs), conns,procs,n.best_interface)


def selected_path(data, via):
    lines.require(isinstance(via,str) and via in EXITS,"未知网络出口。")
    p = data["paths"].get(via)
    lines.require(p and p["ready"], EXITS[via]+"不可用，未切换到其他出口。")
    return p


def public_ipv4(host, port):
    addresses = []
    for entry in socket.getaddrinfo(host,port,socket.AF_INET,socket.SOCK_STREAM):
        addr = ipaddress.IPv4Address(entry[4][0])
        if addr.is_global and not addr.is_multicast and str(addr) not in addresses:
            addresses.append(str(addr))
    lines.require(addresses, "DNS 未返回可用的公网 IPv4，请检查本机 DNS 或代理模式。")
    return addresses[:3]


def read_headers(s):
    reply = bytearray()
    while b"\r\n\r\n" not in reply:
        chunk = s.recv(1024)
        if not chunk or len(reply)+len(chunk)>8192:
            raise lines.Problem("代理连接响应无效。")
        reply.extend(chunk)
    return bytes(reply).split(b"\r\n")


def dial(host,port,via,data,timeout=6):
    """Use the requested exit exclusively. No fallback or system proxy mutation."""
    host,port=endpoint(host,port)
    path = selected_path(data, via)
    addresses = public_ipv4(host,port)
    if via == "flclash":
        s = socket.create_connection(("127.0.0.1",path["port"]),timeout=timeout)
        try:
            dest = f"{host}:{port}"
            s.sendall(f"CONNECT {dest} HTTP/1.1\r\nHost: {dest}\r\n\r\n".encode("ascii"))
            lines.require(read_headers(s)[0].split()[1:2]==[b"200"],"FlClash 未接受连接。")
            return s
        except BaseException:
            s.close()
            raise
    failure = None
    deadline = time.monotonic()+timeout
    for i, ip in enumerate(addresses):
        s = socket.socket(socket.AF_INET,socket.SOCK_STREAM)
        try:
            s.settimeout(max(.3,(deadline-time.monotonic())/(len(addresses)-i)))
            s.setsockopt(socket.IPPROTO_IP,getattr(socket,"IP_UNICAST_IF",31),struct.pack("!I",path["index"]))
            s.bind((path["ip"],0))
            s.connect((ip,port))
            lines.require(s.getsockname()[0]==path["ip"],"实际网卡与所选出口不一致。")
            s.settimeout(timeout)
            return s
        except OSError as exc:
            failure = exc
            s.close()
        except BaseException:
            s.close()
            raise
    raise failure



def endpoint(host,port):
    lines.require(type(port) is int and 1<=port<=65535,"目标端口无效。")
    lines.require(isinstance(host,str) and 1<len(host)<=253 and "." in host,"请提供服务域名。")
    host=host.lower()
    fields=host.split(".")
    lines.require(all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",p) for p in fields)
                  and not fields[-1].isdigit() and fields[-1] not in ("localhost","internal","local","lan","invalid"),
                  "仅支持单个公开服务域名。请勿提供网址、凭据或 IP。")
    return host,port


def list_interfaces():
    try:
        state=current()
    except (OSError, RuntimeError, ValueError, ImportError):
        return dict(count=len(EXITS), available_count=None, status="inspection_unavailable",
                    interfaces=[dict(id=k,label=v,available=None,login_supported=k!="direct")
                                for k,v in EXITS.items()],
                    message="当前进程无法查询 Windows 连接状态。请从本机工作台或已启用的插件重试。")
    rows=[]
    for key,title in EXITS.items():
        p=state["paths"][key]
        row=dict(id=key,label=title,available=p["ready"],login_supported=key!="direct")
        if key=="direct":
            row["adapter"]=p["interface"]
        if key=="company":
            row["system_default"]=bool(p.get("primary"))
        if key=="flclash":
            row["mode"]=p.get("mode","")
        rows.append(row)
    return dict(count=len(rows),available_count=sum(x["available"] for x in rows),interfaces=rows)


def check_service(via,host,port=443,*,smtp_noop=False,data=None):
    host,port=endpoint(host,port)
    lines.require(type(smtp_noop) is bool and (not smtp_noop or port==465),"NOOP 只适用于 SMTP 隐式 TLS。")
    data=data if data is not None else current()
    selected_path(data,via)
    stage="TCP"
    start=time.monotonic()
    try:
        with closing(dial(host,port,via,data)) as raw:
            stage="TLS"
            with ssl.create_default_context().wrap_socket(raw,server_hostname=host) as conn:
                status="TLS verified"
                if smtp_noop:
                    stage="SMTP"
                    with conn.makefile("rb") as reader:
                        lines.require(reader.readline(1024).startswith(b"220 "),"SMTP 问候未通过。")
                        conn.sendall(b"NOOP\r\n")
                        lines.require(reader.readline(1024).startswith(b"250 "),"NOOP 未通过。")
                        conn.sendall(b"QUIT\r\n")
                    status="TLS verified; SMTP NOOP 250"
            return dict(interface=via,ok=True,status=status,ms=round((time.monotonic()-start)*1000))
    except socket.gaierror:
        reason="DNS 解析失败"
    except TimeoutError:
        reason=stage+" 超时"
    except ssl.SSLCertVerificationError:
        reason="证书验证失败"
    except ssl.SSLError:
        reason="TLS 握手中断"
    except OSError:
        reason=stage+" 连接失败"
    return dict(interface=via,ok=False,status=reason)


def open_tls(via,host,port=443,timeout=8):
    """Context-manager friendly TLS socket for local integrations."""
    host,port=endpoint(host,port)
    sock=dial(host,port,via,current(),timeout)
    try:
        return ssl.create_default_context().wrap_socket(sock,server_hostname=host)
    except BaseException:
        sock.close()
        raise


class _Tunnel(socketserver.BaseRequestHandler):
    """Pass a single application's encrypted connection through without reading its payload."""
    def handle(self):
        client,gate=self.request,self.server
        client.settimeout(6)
        try:
            header=read_headers(client)
            if len(header[0].split())!=3:return
            method,authority,_=header[0].split()
            auth=next((line.partition(b":")[2].strip() for line in header[1:]
                      if line.lower().startswith(b"proxy-authorization:")),b"")
            if not hmac.compare_digest(auth,gate.auth):
                client.sendall(b'HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm="Personal Workbench"\r\nConnection: close\r\n\r\n')
                return
            if method!=b"CONNECT" or authority.lower()!=gate.target or gate.stop.is_set():
                client.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
                return
            if not gate.limit.acquire(blocking=False):
                return
            try:
                # Recheck the original adapter before every new TCP connection.
                data=current()
                p=selected_path(data,gate.via)
                if identity(p)!=gate.identity:
                    client.sendall(b"HTTP/1.1 503 Network Changed\r\nConnection: close\r\n\r\n")
                    return
                with closing(dial(gate.host,gate.port,gate.via,data,timeout=9)) as upstream:
                    if gate.stop.is_set():return
                    gate.used.set()
                    client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    endpoints={client:upstream,upstream:client}
                    while not gate.stop.is_set():
                        readable,_,_=select.select(list(endpoints),[],[],.3)
                        for source in readable:
                            buf=source.recv(65536)
                            if not buf:return
                            endpoints[source].sendall(buf)
            finally:
                gate.limit.release()
        except (OSError,ValueError,RuntimeError):
            return


def identity(path):
    return tuple(path.get(k) for k in ("index","interface","ip","port"))


class ServiceRoute:
    """A local HTTP CONNECT endpoint for one service, owned by this process."""
    def __init__(self,via,host,port=443,ttl=300):
        host,port=endpoint(host,port)
        lines.require(type(ttl) is int and 30<=ttl<=900,"临时连接有效期应在 30 至 900 秒之间。")
        path=selected_path(current(),via)
        public_ipv4(host,port)
        self.handle=secrets.token_hex(12)
        self.until=time.monotonic()+ttl
        self.gate=gate=socketserver.ThreadingTCPServer(("127.0.0.1",0),_Tunnel)
        gate.daemon_threads=True
        gate.timeout=.25
        gate.stop=threading.Event()
        gate.used=threading.Event()
        gate.via,gate.host,gate.port=via,host,port
        gate.identity=identity(path)
        gate.limit=threading.BoundedSemaphore(8)
        gate.target=f"{host}:{port}".encode("ascii")
        key="personal-workbench:"+secrets.token_hex(24)
        gate.auth=b"Basic "+base64.b64encode(key.encode("ascii"))
        self.info=dict(handle=self.handle,interface=via,target=f"{host}:{port}",expires_in_seconds=ttl,
                       proxy_url="http://"+key+"@127.0.0.1:"+str(gate.server_address[1]))
        self.worker=threading.Thread(target=self.run,daemon=True)
        self.worker.start()

    def run(self):
        with self.gate as server:
            while not server.stop.is_set() and time.monotonic()<self.until:
                server.handle_request()
            server.stop.set()

    def close(self):
        self.gate.stop.set()
        self.worker.join(1)

    def __enter__(self):return self

    def __exit__(self,*exc):
        self.close()
