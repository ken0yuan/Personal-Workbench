"""Container-only SSH onboarding. Never send the host password or keys to the WebView."""
import asyncio
import base64
import json
import os
import re
import secrets
import socket
import subprocess
import tempfile
from pathlib import Path

import lines

SSH=Path.home()/".ssh"
BIN=Path(os.environ["SystemRoot"])/"System32/OpenSSH"
HOST_SCRIPT=Path(__file__).with_name("container_host.py")
MARK=re.compile("[a-f0-9]{32}")
ALIAS=re.compile(r"[a-zA-Z][\w.-]{0,62}",re.ASCII)
CONTAINER=re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
require=lines.require


def validate(req):
    require(req.get("kind","NPU") in ("NPU","GPU"),"设备类型无效。")
    require(ALIAS.fullmatch(req["alias"]), "SSH 别名请以英文字母开头，仅使用字母、数字、点、短横线和下划线。")
    require(CONTAINER.fullmatch(req["container"]), "请填写完整的 Docker 容器名称。")
    require(req["shell"] in ("/bin/sh","/bin/bash"),"请选择容器 Shell。")
    for user in (req["admin"],req["user"] or "default"):
        require(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}",user), "请检查账号名。")
    require(re.fullmatch(r"/[A-Za-z0-9._/-]{0,220}",req["directory"]) and ".." not in req["directory"].split("/"),
            "容器工作目录请使用绝对路径，不含空格或 ..。")
    host,_=lines.gateway(req["host"])
    require(host==req["host"],"主机名和端口请分开填写。")
    lines.port(req["port"])


def folder(marker):
    require(MARK.fullmatch(marker),"入口标识无效。")
    path=SSH/"gitpulse"/marker
    require(path.resolve()==SSH.resolve()/"gitpulse"/marker,"入口路径无效。")
    return path


def records():
    entries={}
    for file in (SSH/"gitpulse").glob("*/entry.json"):
        try:
            name=file.parent.name
            if folder(name)!=file.parent or file.is_symlink():
                continue
            item=json.loads(file.read_text("utf8"))
            validate(item)
            if item["marker"]!=name or not re.fullmatch("[a-f0-9]{64}",item["cid"]):
                continue
            entries[name]=item
        except (OSError,KeyError,TypeError,ValueError):
            continue
    return entries


def summary(kind=None):
    return {k:{key:x[key] for key in ("alias","container","user","host","port","admin","state","cid")}
            for k,x in records().items() if not kind or x.get("kind","NPU")==kind}


def command(args, timeout=16):
    return subprocess.run([str(BIN/args[0]),*args[1:]],stdin=subprocess.DEVNULL,capture_output=True,
              creationflags=subprocess.CREATE_NO_WINDOW,timeout=timeout)


def config_entry(item):
    label=item["marker"]
    return (f'# GitPulse {label} begin\nHost {item["alias"]}\n'
            f'    HostName {item["host"]}\n    User {item["admin"]}\n    Port {item["port"]}\n'
            f'    IdentityFile ~/.ssh/gitpulse/{label}/id_ed25519\n'
            f'    UserKnownHostsFile ~/.ssh/gitpulse/{label}/known_hosts\n'
            '    IdentitiesOnly yes\n    IdentityAgent none\n    BatchMode yes\n'
            '    PreferredAuthentications publickey\n    PasswordAuthentication no\n'
            '    KbdInteractiveAuthentication no\n    StrictHostKeyChecking yes\n'
            '    ForwardAgent no\n    ForwardX11 no\n    ClearAllForwardings yes\n'
            '    ControlMaster no\n    ControlPath none\n    RequestTTY auto\n'
            f'# GitPulse {label} end\n').encode("ascii")


def read_config():
    path=SSH/"config"
    require(not path.is_symlink() and path.resolve().parent==SSH.resolve(),"请检查 SSH config 路径。")
    raw=path.read_bytes() if path.exists() else b""
    require(b"\0" not in raw,"SSH config 需要 UTF-8 或 ASCII 编码。")
    return raw


def check_alias(req):
    validate(req)
    alias=req["alias"].lower()
    require(not any(x["alias"].lower()==alias for x in records().values()), "别名已被工作台使用。")
    raw=read_config()
    for line in raw.decode("utf-8-sig","replace").splitlines():
        options=re.split(r"[\s=]+",line.partition("#")[0].strip().lower())
        if options[0]=="host":
            require(alias not in [s.strip('"') for s in options[1:]], "此 SSH 别名已存在，请换一个。")
    if raw:
        probe=command(["ssh.exe","-G","-F",str(SSH/"config"),req["alias"]])
        require(probe.returncode==0, "原 SSH 配置解析失败，未进行修改。")
        effective=parse_options(probe.stdout)
        require(effective.get("hostname")==[alias] or effective.get("hostname")==[req["alias"]],
                "已有 SSH 配置使用了这个名称，请换一个别名。")
    return raw


def parse_options(raw):
    options={}
    for line in raw.decode("utf8","replace").splitlines():
        k,_,v=line.partition(" ")
        options.setdefault(k,[]).append(v.strip())
    return options


def verify_config(item,path):
    alias=item["alias"]
    run=command(["ssh.exe","-G","-F",str(path),alias])
    opts=parse_options(run.stdout)
    known=opts.get("userknownhostsfile",[""])[0].replace(chr(92),"/")
    require(known.endswith("/.ssh/gitpulse/"+item["marker"]+"/known_hosts") and
            opts.get("identityagent")==["none"] and not opts.get("controlpath") and
            opts.get("forwardagent")==["no"] and opts.get("passwordauthentication")==["no"] and
            run.returncode==0 and opts.get("hostname")==[item["host"]] and
            opts.get("user")==[item["admin"]] and opts.get("port")==[str(item["port"])] and
            opts.get("identityfile")==[f'~/.ssh/gitpulse/{item["marker"]}/id_ed25519'] and
            opts.get("batchmode")==["yes"] and opts.get("clearallforwardings")==["yes"] and
            opts.get("identitiesonly")==["yes"] and opts.get("preferredauthentications")==["publickey"] and
            opts.get("stricthostkeychecking") in (["yes"],["true"]) and
            not any(opts.get(key) for key in ("proxycommand","proxyjump","remotecommand","localcommand","certificatefile")),
            "现有 SSH 规则与专用入口冲突。请检查通配 Host、IdentityFile 或 ProxyCommand。")


def write_config(before,after,item=None):
    with tempfile.NamedTemporaryFile(dir=SSH,prefix="gp-conf-",delete=False) as f:
        f.write(after)
        temp=Path(f.name)
    try:
        if item:
            verify_config(item,temp)
        require(read_config()==before,"SSH 配置已被其他程序修改，已停止。")
        temp.replace(SSH/"config")
    finally:
        temp.unlink(missing_ok=True)


def joined(raw,item):
    return raw+(b"\n" if raw and not raw.endswith(b"\n") else b"")+config_entry(item)


def local_remove(item):
    raw=read_config()
    block=config_entry(item)
    if block in raw:
        write_config(raw,raw.replace(block,b"",1))
    else:
        require(item["marker"].encode() not in raw,"服务端已撤销，但本地别名已经手动修改，请手动核对 config。")
    d=folder(item["marker"])
    for name in ("id_ed25519","id_ed25519.pub","known_hosts","entry.json"):
        (d/name).unlink(missing_ok=True)
    try:
        d.rmdir()
    except OSError:
        pass


def private_directory(path):
    # Never change the ACL on an existing user folder. Only on our freshly-created key directory.
    import win32api,win32security as sec,ntsecuritycon as rights
    token=sec.OpenProcessToken(win32api.GetCurrentProcess(),rights.TOKEN_QUERY)
    user=sec.GetTokenInformation(token,sec.TokenUser)[0]
    acl=sec.ACL()
    acl.AddAccessAllowedAceEx(sec.ACL_REVISION,sec.OBJECT_INHERIT_ACE|sec.CONTAINER_INHERIT_ACE,
                              rights.FILE_ALL_ACCESS,user)
    sec.SetNamedSecurityInfo(str(path),sec.SE_FILE_OBJECT,sec.DACL_SECURITY_INFORMATION|
                             sec.PROTECTED_DACL_SECURITY_INFORMATION,None,None,acl,None)


def generate(req,cid,hostkey):
    require(re.fullmatch("[0-9a-f]{64}",cid),"未能确认目标容器 ID。")
    item={k:req[k] for k in ("alias","host","port","admin","container","directory","user","shell")}
    item.update(marker=secrets.token_hex(16),cid=cid,state="待核对",hostkey=hostkey,kind=req.get("kind","NPU"))
    d=folder(item["marker"])
    d.mkdir(parents=True,exist_ok=False)
    try:
        private_directory(d)
        made=command(["ssh-keygen.exe","-q","-t","ed25519","-N","","-C","gitpulse-"+item["marker"],
                      "-f",str(d/"id_ed25519")])
        require(made.returncode==0,"Windows OpenSSH 生成专用密钥失败。")
        item["key"]=" ".join((d/"id_ed25519.pub").read_text("ascii").split()[:2])
        h=item["host"] if item["port"]==22 else f'[{item["host"]}]:{item["port"]}'
        (d/"known_hosts").write_text(h+" "+hostkey+"\n","ascii")
        lines.write(d/"entry.json",item)
        return item
    except Exception:
        for f in ("id_ed25519","id_ed25519.pub","known_hosts","entry.json"):
            (d/f).unlink(missing_ok=True)
        raise


async def identify(req):
    validate(req)
    return await identify_host(req)


async def identify_host(req,local_addr=()):
    import asyncssh
    args=req["host"],req["port"]
    local=SSH/"known_hosts"
    trusted,revoked=[],[]
    if local.exists():
        known=asyncssh.read_known_hosts(str(local))
        addresses=await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(
            args[0],args[1],type=socket.SOCK_STREAM),10)
        trusted,_,revoked,*_=known.match(args[0],addresses[0][4][0],None if args[1]==22 else args[1])
    algs=list(dict.fromkeys(a.decode("ascii") for k in trusted for a in k.sig_algorithms if a!=b"ssh-rsa"))
    if req.get("hostkey"):
        pin=asyncssh.import_public_key(req["hostkey"])
        algs=[a.decode("ascii") for a in pin.sig_algorithms if a!=b"ssh-rsa"]
    key=await asyncio.wait_for(asyncssh.get_server_host_key(*args,config=None,local_addr=local_addr,
          family=socket.AF_INET,server_host_key_algs=algs or ()),12)
    require(key and key not in revoked and (not trusted or key in trusted),
            "宿主机公钥已变化或已被撤销，未提交登录信息。请联系管理员。")
    if req.get("hostkey"):
        require(public_text(key)==req["hostkey"],"宿主机指纹与安装时不一致。")
    return dict(key=public_text(key),fingerprint=key.get_fingerprint(),known=bool(trusted or req.get("hostkey")))


def public_text(key):
    return " ".join(key.export_public_key().decode("ascii").split()[:2])


async def remote(conn,op,item):
    config={k:item[k] for k in ("container","directory","shell","user","marker","cid","key") if k in item}
    config["op"]=op
    data=base64.b64encode(json.dumps(config).encode()).decode()
    script=HOST_SCRIPT.read_text("utf8")+f"\ninvoke(json.loads(base64.b64decode('{data}')))\n"
    r=await conn.run("python3 -I -", input=script, timeout=38)
    try:
        body=json.loads(r.stdout)
    except ValueError:
        raise lines.Problem("需要宿主机管理入口、Linux Python 3 和 Docker 权限。请勿使用已经被限制进容器的账号入口。")
    require(not body.get("error"),body.get("error","宿主机操作未完成。"))
    require(r.exit_status==0,"宿主机未完成请求。")
    return body


def verify_login(item,config):
    r=command(["ssh.exe","-F",str(config),"-o","ConnectTimeout=9","-T",item["alias"],"gp-verify-"+item["marker"]],20)
    require(r.returncode==0 and r.stdout.strip()==("gp-container-"+item["cid"]).encode(),
            "专用密钥未通过容器身份验证。请检查 SSH 服务端是否允许该账号使用公钥和 restrict。")


async def deploy(req,auth,hostkey,remove=False):
    import asyncssh
    validate(req)
    if not remove:
        original=check_alias(req)
    expected=asyncssh.import_public_key(hostkey)
    kwargs=dict(host=req["host"],port=req["port"],username=req["admin"],config=None,
        known_hosts=([expected],[],[]),agent_path=None,connect_timeout=12,login_timeout=20,
        client_keys=None,password=None,kbdint_auth=False,agent_forwarding=False)
    if auth["path"]:
        kwargs.update(client_keys=[auth["path"]],passphrase=auth["secret"] or None,preferred_auth="publickey")
    else:
        require(auth["secret"],"请输入本次管理登录使用的密码。")
        kwargs.update(password=auth["secret"],preferred_auth="password")
    async with asyncssh.connect(**kwargs) as conn:
        if remove:
            require(req.get("hostkey")==hostkey,"宿主机指纹不一致，未撤销。")
            await remote(conn,"remove",req)
            local_remove(req)
            return "已撤销 "+req["alias"]+" 的专用授权和本机入口。"
        info=await remote(conn,"inspect",req)
        item=generate(req,info["cid"],hostkey)
        d=folder(item["marker"])
        requested=False
        try:
            candidate=joined(original,item)
            with tempfile.NamedTemporaryFile(dir=SSH,prefix="gp-test-",delete=False) as f:
                f.write(candidate)
                temp=Path(f.name)
            try:
                verify_config(item,temp)
                requested=True
                await remote(conn,"install",item)
                await asyncio.to_thread(verify_login,item,temp)
            finally:
                temp.unlink(missing_ok=True)
            write_config(original,candidate,item)
            item["state"]="已验证"
            lines.write(d/"entry.json",item)
        except Exception as exc:
            try:
                if requested:await remote(conn,"remove",item)
                local_remove(item)
            except Exception:
                raise lines.Problem("配置中断，清理未确认。已保留「待核对」记录，请使用撤销完成清理。") from exc
            raise
        return "已验证，运行 ssh "+req["alias"]+" 即可进入 "+req["container"]+"。"
