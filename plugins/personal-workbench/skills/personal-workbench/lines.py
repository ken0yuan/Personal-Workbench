"""UniVPN Desktop 2 profiles and typed operations. No shell or login data."""
import ctypes
from ctypes import wintypes as wt
import hashlib
import ipaddress as ip
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

ROOT = Path(os.environ["LOCALAPPDATA"]) / "UniVPN Desktop 2" / "profiles"
PROGRAMS = Path(os.environ["ProgramFiles"]) / "UniVPN Desktop 2"
HELPER = Path(__file__).with_name("PersonalWorkbench.Login.exe")
NAME = re.compile(r"[a-z][a-z0-9-]{0,23}")
USER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_@.\\-]{0,126}")
LABELS = {"new-server": "A2", "api-a5": "A5 · 950"}
NETS = [ip.IPv4Network(n) for n in ("0.0.0.0/8","127.0.0.0/8","169.254.0.0/16","224.0.0.0/3")]
class Problem(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Problem(message)


def folder(name):
    require(NAME.fullmatch(name) and not re.fullmatch(r"con|prn|aux|nul|com[1-9]|lpt[1-9]", name),
            "标识请用小写字母开头，最多 24 位小写字母、数字或连字符，不能用 Windows 保留名。")
    path = ROOT / name
    require(path.resolve() == ROOT.resolve() / name, "目录无效。")
    for file in (path/"profile.json", path/"gitpulse.json"):
        require(file.resolve().parent == path.resolve() and not file.is_symlink(), "配置文件路径无效。")
    return path


def names():
    return sorted((p.parent.name for p in ROOT.glob("*/profile.json") if NAME.fullmatch(p.parent.name)),
                  key=lambda n: (list(LABELS).index(n) if n in LABELS else 2, n))


def port(value):
    require(re.fullmatch(r"[0-9]{1,5}", str(value)) and 1 <= int(value) <= 65535, "端口应为 1 到 65535。")
    return int(value)


def gateway(value):
    host, sep, number = value.strip().partition(":")
    require(len(host) <= 253 and all(re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", s)
                for s in host.split(".")), "网关请填写域名或 IPv4，可附端口，不要带 https://。")
    if re.fullmatch(r"[0-9.]+", host):
        ip.IPv4Address(host)
    return host, port(number if sep else 443)


def networks(values, host):
    result = []
    require(0 < len(values) <= 128, "请添加服务器 IPv4 或专线网段，最多 128 项。")
    for raw in values:
        try:
            n = ip.IPv4Network(raw)
        except ValueError:
            raise Problem("请检查 IPv4 或网段，例如 10.1.2.3 或 10.1.2.0/24。")
        require(not any(n.overlaps(v) for v in NETS), "不支持默认路由、回环、链路本地或保留网段。")
        require(not any(n.overlaps(v) for v in result), "目标范围重复或重叠。")
        require(not (re.fullmatch(r"[0-9.]+",host) and ip.IPv4Address(host) in n), "目标不能包含 VPN 网关。")
        result.append(n)
    return result


def account_alias(value):
    alias = value.strip()
    require(len(alias)<=120 and (not alias or alias.isprintable()),"账号别名请使用 120 字以内的可显示字符。")
    return alias


def hosts(values, nets):
    require(len(values) <= 128, "每条专线最多配置 128 台服务器。")
    rows = []
    for h in values:
        addr = ip.IPv4Address(h["address"].strip())
        require(any(addr in n and (n.prefixlen >= 31 or addr not in (n.network_address,n.broadcast_address))
                    for n in nets), "服务器 IP 必须在专线允许范围内，且不能是网络或广播地址。")
        user = h.get("user","").strip()
        require(not user or USER.fullmatch(user), "请检查 SSH 用户名，不能含空格或命令。")
        alias = account_alias(h.get("alias",""))
        row = dict(address=str(addr),user=user,port=port(h.get("port",22)),alias=alias,source=account_alias(h.get("source","")))
        require(not any(r["address"] == str(addr) and r["port"] == row["port"] and r["user"] == user for r in rows),
                "同一台服务器的同一账号和端口只需添加一次。")
        rows.append(row)
    for n in nets:
        if n.prefixlen == 32 and not any(h["address"] == str(n.network_address) for h in rows):
            rows.append(dict(address=str(n.network_address),user="",port=22,alias="",source=""))
    require(len(rows)<=128, "服务器数量超过 128。")
    return rows


def read(name):
    d = folder(name)
    raw = (d/"profile.json").read_bytes()
    side = d/"gitpulse.json"
    extra = side.read_bytes() if side.exists() else b"{}"
    cfg, meta = json.loads(raw.decode("utf-8-sig")), json.loads(extra)
    require(cfg["name"] == name and re.fullmatch("[0-9a-f]{32}", cfg["id"]) and
            cfg["protocol"] in ("Auto","V1","Legacy"), "专线标识或协议无效。")
    gateway(f"{cfg['gateway']}:{cfg['port']}")
    require(re.fullmatch(r"(?:[0-9A-Fa-f]{64})?",cfg["pin"]), "证书指纹无效。")
    nets = networks(cfg["targets"],cfg["gateway"])
    client = ip.IPv4Address(cfg["client"])
    require(client.is_private and not any(client in n for n in nets), "虚拟网卡地址冲突。")
    # A route removed in the external manager must never leave a usable SSH shortcut.
    saved = [h for h in meta.get("hosts",[]) if any(ip.IPv4Address(h["address"]) in n for n in nets)]
    return cfg, dict(label=meta.get("label") or LABELS.get(name,name),hosts=hosts(saved,nets),
                     vpnAlias=account_alias(meta.get("vpnAlias","")),
                     containerRefs=meta.get("containerRefs",{}),
                     rev=hashlib.sha256(raw+b"\0"+extra).hexdigest())


def write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(json.dumps(data,indent=2,ensure_ascii=False).encode("utf-8"))
        tmp = Path(f.name)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def set_alias(name,rev,alias):
    cfg,meta=read(name)
    require(meta.pop("rev")==rev,"专线已修改，请重新打开。")
    meta["vpnAlias"]=account_alias(alias)
    write(folder(name)/"gitpulse.json",meta)


def allocate(nets, name, old):
    used = list(nets)
    for other in names():
        if name == other:
            continue
        cfg = json.loads((folder(other)/"profile.json").read_text("utf-8-sig"))
        ranges = [ip.IPv4Network(s) for s in [cfg["client"], *cfg["targets"]]]
        require(not any(a.overlaps(b) for a in ranges for b in nets), f"地址与专线 {other} 重叠，请调整目标。")
        used.extend(ranges)
    if old and not any(ip.IPv4Address(old["client"]) in n for n in used):
        return old["client"]
    for prefix in ("10.250","172.29","192.168"):
        for k in range(256):
            addr = ip.IPv4Address(f"{prefix}.{k}.2")
            if not any(addr in n for n in used):
                return str(addr)
    raise Problem("没有可用的虚拟网卡地址。")


def save(form):
    name, rev = form["name"].strip(), form.get("rev")
    d = folder(name)
    old = None
    if rev:
        old, meta = read(name)
        require(meta["rev"] == rev,"配置已发生变化，请重新打开。")
    else:
        require(not d.exists(),"标识已使用，请换一个。")
    host, number = gateway(form["gateway"])
    pin = re.sub(r"[\s:-]","",form.get("pin","")).lower()
    require(not form.get("pin","").strip() or re.fullmatch("[0-9a-f]{64}",pin), "证书 SHA-256 须为完整的 64 位十六进制字符。")
    label = form["label"].strip() or name
    require(0 < len(label) <= 36, "专线名称最多 36 字。")
    values = [s for s in re.split(r"[,，\s]+",form["targets"]) if s]
    nets = networks(values,host) if values else []
    for row in form["hosts"]:
        try:
            addr=ip.IPv4Address(row["address"].strip())
        except ValueError:
            raise Problem("请填写有效的服务器 IPv4 地址，或删除空白行。")
        if not any(addr in n for n in nets):
            nets.append(ip.IPv4Network(str(addr)))
    nets = networks(list(map(str,nets)),host)
    if old and set(old["targets"]) == set(map(str,nets)):
        nets = networks(old["targets"],host)
    settings = dict(label=label,hosts=hosts(form["hosts"],nets),
                    vpnAlias=account_alias(form.get("vpnAlias","")))
    if old:
        settings["containerRefs"]=meta.get("containerRefs",{})
    fields = dict(gateway=host,port=number,pin=pin,targets=list(map(str,nets)))
    changed = not old or any(old[k]!=v for k,v in fields.items())
    if changed:
        require(not old or not event(old,"live"), "专线使用中。请先断开再修改网关、证书或目标。")
        cfg = dict(old or dict(name=name,id=secrets.token_hex(16),protocol="Auto"))
        if old and any(old[k]!=fields[k] for k in ("gateway","port","pin")):
            cfg["protocol"]="Auto"
        cfg.update(fields,client=allocate(nets,name,old))
    if old:
        require(read(name)[1]["rev"] == rev,"专线已在其他窗口修改，请刷新。")
    else:
        d.mkdir(parents=True,exist_ok=False)
    if changed:
        write(d/"profile.json",cfg)
    try:
        write(d/"gitpulse.json",settings)
    except OSError:
        raise Problem("专线已保存，SSH 设置写入失败，请刷新后重试。")
    return label+" 已保存"


kernel = ctypes.WinDLL("kernel32",use_last_error=True)
kernel.OpenEventW.argtypes=[wt.DWORD,wt.BOOL,wt.LPCWSTR]
kernel.OpenEventW.restype=wt.HANDLE
kernel.WaitForSingleObject.argtypes=[wt.HANDLE,wt.DWORD]
kernel.SetEvent.argtypes=[wt.HANDLE]
kernel.CloseHandle.argtypes=[wt.HANDLE]


def event(cfg, phase):
    signal = phase in ("stop","repair")
    handle = kernel.OpenEventW(2 if signal else 0x100000,False,
                               "Local\\UniVPNDesktop2-"+cfg["id"]+"-"+phase)
    if not handle:
        if ctypes.get_last_error()==2 and not signal:
            return False
        raise Problem("无法访问专线状态，请检查当前 Windows 账号。")
    try:
        if signal:
            require(kernel.SetEvent(handle),"专线操作失败。")
            return True
        return kernel.WaitForSingleObject(handle,0)==0
    finally:
        kernel.CloseHandle(handle)


def engine():
    path = max(PROGRAMS.glob("app-*/UniVPN-Engine.exe"),key=lambda p:p.stat().st_mtime,default=None)
    require(path and path.resolve().is_relative_to(PROGRAMS.resolve()),"请先安装 UniVPN Desktop 2。")
    return path


def probe(name,cfg):
    exe = engine()
    result = subprocess.run([str(exe),"probe",name],cwd=exe.parent,stdin=subprocess.DEVNULL,
        capture_output=True,encoding="utf-8",errors="replace",creationflags=subprocess.CREATE_NO_WINDOW,timeout=45)
    version = result.stdout.strip()
    if result.returncode==30 and re.fullmatch("[0-9a-fA-F]{64}",version):
        raise Problem("无法验证网关，请在「设置 → 高级设置 → 检查网关证书」导入已核实的公开证书。")
    require(result.returncode==0 and version in ("V1","Legacy"),"网关检查失败。"+result.stderr.strip()[:200])
    require(read(name)[0]==cfg and not event(cfg,"live"),"检查期间专线已变化，请刷新。")
    if version!=cfg["protocol"]:
        cfg["protocol"]=version
        write(folder(name)/"profile.json",cfg)
    return version


def connect(name,cfg):
    if cfg["protocol"]=="Auto":
        probe(name,cfg)
    raw=(folder(name)/"profile.json").read_bytes()
    require(json.loads(raw.decode("utf-8-sig"))==cfg and not event(cfg,"live"),"配置或状态已变化，请刷新。")
    require(HELPER.is_file(),"找不到 Personal Workbench 登录组件。")
    args = subprocess.list2cmdline([name,engine().parent.name,hashlib.sha256(raw).hexdigest()])
    os.startfile(str(HELPER),"runas",arguments=args,cwd=str(HELPER.parent))
    return "已发起连接，请按提示完成登录。"


def choices(path=None):
    """Read literal host declarations only. Never execute ssh config or open key files."""
    path = path or Path.home()/".ssh"/"config"
    try:
        content = path.read_text("utf-8-sig",errors="replace")
    except OSError:
        return []
    options = []
    group = None
    for line in content.splitlines()+["Host *"]:
        pair = re.match(r"^\s*([A-Za-z]+)(?:\s*=\s*|\s+)([^#]+)",line)
        if not pair:
            continue
        key,value = pair[1].lower(),pair[2].strip().strip('"')
        if key in ("host","match"):
            if group and USER.fullmatch(group.get("user","")):
                try:
                    address=str(ip.IPv4Address(group.get("hostname","")))
                    number=port(group.get("port","22"))
                    options.extend(dict(alias=a,address=address,user=group["user"],port=number)
                        for a in group["aliases"] if re.fullmatch(r"[\w.@-]{1,120}",a))
                except ValueError:
                    pass
            group = dict(aliases=value.split()) if key=="host" else None
        elif group and key in ("hostname","user","port"):
            group.setdefault(key,value)
    return options
