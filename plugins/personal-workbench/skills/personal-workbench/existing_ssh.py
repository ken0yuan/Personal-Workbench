"""Bind already-provisioned interactive SSH entries. Never install or revoke host keys."""
import hashlib
import json
import re
import subprocess
from datetime import datetime
import lines
import container_access as access

FLAGS=["-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ClearAllForwardings=yes",
       "-o","ForwardAgent=no","-o","ForwardX11=no","-o","ControlPath=none","-o","UpdateHostKeys=no",
       "-o","ConnectTimeout=8","-o","ConnectionAttempts=1","-o","PreferredAuthentications=publickey"]
CHECK='test -f /.dockerenv || exit 42; echo GITPULSE_DOCKER; hostname; pwd; id -un'


def verify_alias(h):
    alias=h["source"]
    lines.require(access.ALIAS.fullmatch(alias),"SSH 别名格式无效。")
    r=access.command(["ssh.exe","-G",alias])
    opts=access.parse_options(r.stdout)
    lines.require(r.returncode==0 and opts.get("hostname")==[h["address"]] and
        opts.get("user")==[h["user"]] and opts.get("port")==[str(h["port"])] and
        opts.get("identitiesonly")==["yes"] and len(opts.get("identityfile",[]))==1 and
        opts.get("preferredauthentications")==["publickey"] and opts.get("passwordauthentication")==["no"] and
        opts.get("stricthostkeychecking") in (["yes"],["true"]) and opts.get("forwardagent")==["no"] and
        not any(opts.get(k) for k in ("proxycommand","remotecommand","localcommand","proxyjump","controlpath",
            "localforward","remoteforward","dynamicforward","certificatefile")),
        "此 SSH 别名的目标或安全选项已变化，未连接。")
    return hashlib.sha256(json.dumps([opts.get(k) for k in ("user","hostname","port","identityfile","userknownhostsfile")]).encode()).hexdigest()


def checked_target(h,container,prior=None):
    from network_panel import best_interface,interfaces
    lines.require(access.CONTAINER.fullmatch(container),"容器名称无效。")
    identity=verify_alias(h)
    if prior:
        lines.require(identity==prior["identity"],"原 SSH 身份已变化，请核对。")
    idx=best_interface(h["address"])
    nic,src=interfaces().get(idx,("",""))
    lines.require(src and nic=="UV2-"+h["line"],"请先连接对应服务器专线。")
    return identity,["ssh.exe","-T",*FLAGS,"-b",src,h["source"]]


def probe(h,container,prior=None):
    identity,args=checked_target(h,container,prior)
    try:
        r=access.command([*args,CHECK],timeout=17)
    except subprocess.TimeoutExpired:
        raise lines.Problem("SSH 验证超时。")
    output=r.stdout.decode("utf8","replace").strip().splitlines()
    lines.require(r.returncode==0 and len(output)>=4 and output[-4]=="GITPULSE_DOCKER" and
                  re.fullmatch(r"[a-f0-9]{12,64}",output[-3]), "未确认目标 Docker 容器，请检查对应专线和授权。")
    hostname,wd,user=output[-3:]
    if prior:
        lines.require(prior["cid"]==hostname and prior["user"]==user and prior["directory"]==wd,
                      "容器主机名、用户或工作目录已变化，请先核对目标。")
    return dict(container=container,cid=hostname,directory=wd,user=user,identity=identity,
                checked=datetime.now().strftime("%Y-%m-%d %H:%M"),state="已验证")


def key(line,host):
    return "existing-"+hashlib.sha256((line+"\n"+host["source"]+"\n"+host["address"]).encode()).hexdigest()[:24]


def links(servers):
    entries={}
    for line,row in servers.items():
        for h in row["hosts"]:
            if not h.get("source"):
                continue
            marker=key(line,h)
            ref=row.get("containerRefs",{}).get(marker)
            if not ref or not isinstance(ref,dict):
                continue
            if not all(isinstance(ref.get(x),str) for x in ("cid","container","checked","user","state","directory","identity")):
                continue
            entries[marker]=dict(ref,alias=h["source"],host=h["address"],port=h["port"],admin=h["user"],
                                 line=line,label=row["label"],existing=True)
    return entries


def resolve(marker):
    for name in lines.names():
        try:
            _,meta=lines.read(name)
        except (ValueError,KeyError,OSError,TypeError):
            continue
        if marker in links({name:meta}):
            h=next(x for x in meta["hosts"] if x["source"] and key(name,x)==marker)
            return dict(h,line=name),meta
    raise lines.Problem("找不到对应的已有入口。")


def recheck(marker):
    h,meta=resolve(marker)
    ref=meta["containerRefs"][marker]
    failure=None
    try:
        updated=probe(h,ref["container"],ref)
    except (lines.Problem,OSError) as exc:
        updated=dict(ref,state="需核对")
        failure=str(exc) if isinstance(exc,lines.Problem) else "本机 SSH 启动失败。"
    meta["containerRefs"][marker]=updated
    save_meta(h["line"],meta)
    if failure:
        return failure
    return h["source"]+" 已确认进入原容器 · "+updated["cid"]


def save_meta(name,meta):
    path=lines.folder(name)/"gitpulse.json"
    lines.require(lines.read(name)[1]["rev"]==meta["rev"],"配置已变化，请刷新。")
    doc=json.loads(path.read_bytes()) if path.is_file() else {}
    doc.update(hosts=meta["hosts"],containerRefs=meta["containerRefs"])
    lines.write(path,doc)


def copy_command(marker):
    h,meta=resolve(marker)
    ref=meta["containerRefs"][marker]
    lines.require(ref["state"]=="已验证" and verify_alias(h)==ref["identity"],"请先重新核对 SSH 入口。")
    return "ssh "+h["source"]
