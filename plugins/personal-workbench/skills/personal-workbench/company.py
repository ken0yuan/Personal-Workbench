"""Company Internet profiles, independent of the installed UniVPN clients."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import lines

ROOT = Path(os.environ["LOCALAPPDATA"])/"GitPulse"/"Company"
ENGINE = Path(__file__).with_name("PersonalWorkbench.Selective.exe")
NAME = re.compile(r"corp-[a-f0-9]{12}")


class CertificateReviewNeeded(lines.Problem):
    """An untrusted first connection needs a decision on the native UI thread."""
    def __init__(self, fingerprint):
        super().__init__("首次连接需核对证书，尚未发送登录信息。")
        self.fingerprint = fingerprint.lower()


def names():
    return sorted(p.parent.name for p in ROOT.glob("*/profile.json") if NAME.fullmatch(p.parent.name))


def location(name):
    lines.require(NAME.fullmatch(name), "公司线路标识无效。")
    file=ROOT/name/"profile.json"
    lines.require(file.resolve()==ROOT.resolve()/name/"profile.json" and not file.is_symlink(),"公司线路路径无效。")
    return file


def vault_key(cfg):
    scope="\n".join((cfg["gateway"].lower(),str(cfg["port"]),cfg["pin"].lower(),cfg["id"]))
    return "GitPulse Company/"+cfg["name"]+"/"+hashlib.sha256(scope.encode()).hexdigest()


def dns_list(value):
    if isinstance(value,str):
        value=[x for x in re.split(r"[,，\s]+",value) if x]
    try:
        items=list(dict.fromkeys(ipaddress.IPv4Address(x) for x in (value or [])))
    except ValueError:
        raise lines.Problem("DNS 请填写 IPv4 地址，多项用逗号隔开。")
    lines.require(len(items)<=4 and all(not (a.is_unspecified or a.is_loopback or a.is_multicast or
              a.is_link_local or a.is_reserved) for a in items),"最多填写四个有效的 DNS IPv4 地址。")
    return list(map(str,items))


def read(name):
    raw=location(name).read_bytes()
    cfg=json.loads(raw)
    lines.require(cfg["name"]==name and re.fullmatch("[a-f0-9]{32}",cfg["id"]) and
                  cfg["protocol"] in ("Auto","Legacy","V1") and cfg.get("mode")=="internet" and
                  re.fullmatch(r"(?:[a-f0-9]{64})?",cfg["pin"]),"公司线路配置不完整。")
    lines.gateway(f"{cfg['gateway']}:{cfg['port']}")
    dns_list(cfg["dns"])
    ipaddress.IPv4Address(cfg["client"])
    return cfg,dict(label=cfg["label"],rev=hashlib.sha256(raw).hexdigest())


def save(form):
    rev=form.get("rev","")
    name=form.get("name") or "corp-"+secrets.token_hex(6)
    file=location(name)
    label=lines.account_alias(form.get("label",""))
    lines.require(0<len(label)<=36,"请填写公司账号别名，最多 36 字。")
    host,port=lines.gateway(form["gateway"])
    host=host.lower()
    pin=re.sub(r"[\s:-]","",form.get("pin","")).lower()
    lines.require(not form.get("pin","").strip() or re.fullmatch("[0-9a-f]{64}",pin),"请输入完整的证书 SHA-256 指纹。")
    dns=dns_list(form.get("dns",[]))
    lines.require(host not in dns,"网关地址不能同时作为隧道 DNS。")
    if rev:
        cfg,meta=read(name)
        lines.require(meta["rev"]==rev,"配置已更改，请刷新后重新打开。")
        if (host,port,pin,dns)!=(cfg["gateway"],cfg["port"],cfg["pin"],cfg["dns"]):
            lines.require(not lines.event(cfg,"live"),"请先断开该公司线路再修改网络。")
            cfg["protocol"]="Auto"
    else:
        lines.require(not file.parent.exists(),"公司线路已存在。")
        cfg=dict(name=name,id=secrets.token_hex(16),mode="internet",protocol="Auto")
    used=[ipaddress.IPv4Network(t) for t in dns]
    for other in lines.names():
        sc,_=lines.read(other)
        used.extend(ipaddress.IPv4Network(t) for t in [sc["client"],*sc["targets"]])
    if not cfg.get("client") or cfg["client"] in dns:
        cfg["client"]=next((f"10.251.{n}.2" for n in range(256)
                       if not any(ipaddress.IPv4Address(f"10.251.{n}.2") in net for net in used)),"")
        lines.require(cfg["client"],"没有可用的公司网卡地址。")
    cfg.update(label=label,gateway=host,port=port,pin=pin,dns=dns)
    if not rev:
        file.parent.mkdir(parents=True,exist_ok=False)
    else:
        lines.require(read(name)[1]["rev"]==rev,"公司线路已更新，请重试。")
    lines.write(file,cfg)
    return name


def presets():
    # One-time suggestions only: no access to the vendor's authentication file.
    from network_panel import company_profiles
    profiles=company_profiles()
    return [dict(label=title,gateway="%s:%d"%address) for title,address in profiles.values()]


def status(adapters, best):
    rows={}
    for name in names():
        try:
            cfg,meta=read(name)
            live=lines.event(cfg,"live")
            idx=next((i for i,a in adapters.items() if a==("UV2-"+name,cfg["client"])),None)
            ready=bool(live and lines.event(cfg,"ready") and idx)
            primary=bool(ready and best("1.1.1.1")==idx)
            state="未连接"
            if live:
                state=("外网就绪" if ready else "等待短信验证码" if lines.event(cfg,"otp") else
                       "检查公网路由" if lines.event(cfg,"logged") else "登录中")
            rows[name]=dict(**meta,state=state,live=live,ready=ready,primary=primary,ip=cfg["client"] if ready else "",
                            protocol=cfg["protocol"],gateway=f"{cfg['gateway']}:{cfg['port']}")
        except (KeyError,ValueError,TypeError,AttributeError,OSError):
            rows[name]=dict(label=name,state="配置不可用",live=False,ready=False)
    return rows


def operate(action, outside, rows):
    op,name,rev=action.split(":")
    cfg,meta=read(name)
    lines.require(rev==meta["rev"],"公司线路已变化，请刷新后重试。")
    if op=="officeStop":
        lines.require(lines.event(cfg,"live"),"该公司线路已断开。")
        lines.event(cfg,"stop")
        return "正在断开工作台建立的公司外网。"
    lines.require(op in ("officeConnect","officeProbe"),"不支持该操作。")
    lines.require(ENGINE.is_file(),"缺少公司外网引擎。")
    lines.require(not lines.event(cfg,"live"),"已在连接。")
    if op=="officeConnect":
        lines.require(not (outside["active"] or outside["current"] or outside["ambiguous"]),
                      "旧版外网连接正在使用中。为避免冲突，请先手动断开旧连接。")
        lines.require(not any(r["live"] for r in rows.values()),"已有公司外网连接，请先断开。")
    if not cfg["pin"] or cfg["protocol"]=="Auto" or op=="officeProbe":
        probe=subprocess.run([str(ENGINE),"probe",name],cwd=ENGINE.parent,stdin=subprocess.DEVNULL,
               capture_output=True,encoding="utf8",errors="replace",timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
        version=probe.stdout.strip()
        if probe.returncode==30 and not cfg["pin"] and re.fullmatch("[0-9a-fA-F]{64}",version):
            raise CertificateReviewNeeded(version)
        lines.require(probe.returncode==0 and version in ("V1","Legacy"),
                     "网关检查失败。"+probe.stderr.strip()[:350])
        lines.require(read(name)[1]==meta and not lines.event(cfg,"live"),"检查期间专线已变化。")
        if version!=cfg["protocol"]:
            cfg["protocol"]=version
            lines.write(location(name),cfg)
        if op=="officeProbe":
            return "公司网关检查通过 · "+version+"。未提交账号或密码。"
    # Keep already established server gateways on their original uplink.
    peers=set()
    for server in lines.names():
        server_cfg=lines.read(server)[0]
        if not lines.event(server_cfg,"live"):
            continue
        try:
            peers.add(str(ipaddress.IPv4Address(server_cfg["gateway"])))
        except ValueError:
            import socket
            peers.update(info[4][0] for info in socket.getaddrinfo(server_cfg["gateway"],None,socket.AF_INET))
    lines.require(len(peers)<=16 and not peers.intersection(cfg["dns"]),"公司 DNS 与已有专线网关冲突。")
    if sorted(peers)!=cfg.get("peers",[]):
        lines.require(read(name)[0]==cfg,"公司配置已更改。")
        cfg["peers"]=sorted(peers)
        lines.write(location(name),cfg)
    latest,meta=read(name)
    lines.require(latest==cfg,"配置已修改，请重试。")
    lines.require(lines.HELPER.is_file(),"未找到工作台登录组件。")
    os.startfile(str(lines.HELPER),"runas",arguments=subprocess.list2cmdline([name,"company",meta["rev"]]),
                 cwd=str(lines.HELPER.parent))
    return "已发起公司外网连接，请按工作台弹窗提示验证。"
