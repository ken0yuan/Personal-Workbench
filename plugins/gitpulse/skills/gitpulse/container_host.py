"""Linux-side installer. Executed only during explicit setup or removal, via python3 -I -."""
import base64
import fcntl
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import tempfile


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def docker(*args):
    exe = next((p for p in ("/usr/bin/docker", "/usr/local/bin/docker") if os.access(p, os.X_OK)), None)
    check(exe, "宿主机需要安装 Docker。请确认当前 SSH 登录确实进入了宿主机。")
    run = subprocess.run([exe, "--host", "unix:///var/run/docker.sock", *args],
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                         env={"PATH": "/usr/bin:/bin", "HOME": str(Path.home())}, timeout=12)
    check(run.returncode == 0, "无法访问运行中的目标容器。请检查容器名、账号的 Docker 权限、工作目录和 Shell。")
    return exe, run.stdout


def validate_boundary(spec, home):
    hc = spec["HostConfig"]
    check(not hc["Privileged"], "该容器使用 privileged，不能作为受限登录入口。")
    check(hc.get("PidMode") != "host" and hc.get("IpcMode") != "host",
          "容器与宿主机共享进程或 IPC 命名空间，不支持受限入口。")
    caps = {re.sub("^CAP_", "", x.upper())
            for x in hc.get("CapAdd") or []}
    check(not caps.intersection({"ALL","SYS_ADMIN","SYS_MODULE","SYS_PTRACE","SYS_RAWIO"}),
          "容器具有高风险宿主机能力，不支持受限入口。")
    for m in spec.get("Mounts", []):
        if m.get("Type") != "bind":
            continue
        source = Path(os.path.realpath(m["Source"]))
        sensitive = (home/".ssh", Path("/etc"), Path("/root"), Path("/run"), Path("/proc"),
                     Path("/sys"), Path("/usr"), Path("/dev"), Path("/var/lib/docker"))
        risk = any(source == x or x in source.parents or source in x.parents for x in sensitive)
        risk = risk or source.name.endswith(".sock") or ".ssh" in source.parts
        check(not risk, "容器挂载了宿主机敏感路径或管理套接字，已停止配置。")


def target(req, home):
    container = req["container"]
    check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", container), "容器名称无效。")
    exe, raw = docker("container", "inspect", container)
    spec, = json.loads(raw)
    cid = spec["Id"]
    check(re.fullmatch("[0-9a-f]{64}", cid) and spec["Name"] == "/"+container, "请提供完整容器名。")
    check(spec["State"]["Running"] and not spec["State"].get("Paused"), "目标容器未运行。")
    validate_boundary(spec, home)
    user, wd, shell = req["user"], req["directory"], req["shell"]
    check(not user or re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}", user), "容器用户名无效。")
    check(re.fullmatch(r"/[A-Za-z0-9._/-]{0,220}", wd) and ".." not in wd.split("/"), "工作目录无效。")
    check(shell in ("/bin/sh","/bin/bash"), "请选择有效的容器 Shell。")
    opts = (["--user",user] if user else []) + ["--workdir", wd, cid, shell]
    docker("exec", *opts, "-c", "exit 0")
    return exe, cid, opts


def entry(exe, cid, opts, marker, key):
    # All tokens except SSH_ORIGINAL_COMMAND come from a strict allowlist.
    # This variable is passed as ONE argument to the container shell, never evaluated by the host.
    prefix = "exec /usr/bin/env -i PATH=/usr/bin:/bin HOME=/ "+exe+" --host unix:///var/run/docker.sock exec "
    tail = " ".join(opts)
    cmd = ('if [ "${SSH_ORIGINAL_COMMAND:-}" = "gp-verify-'+marker+'" ]; then '+prefix+tail+
           " -c 'echo gp-container-"+cid+"'; "+
           'elif [ -n "${SSH_ORIGINAL_COMMAND:-}" ]; then '+prefix+'-i '+tail+' -c "$SSH_ORIGINAL_COMMAND"; '+
           'elif [ -n "${SSH_TTY:-}" ]; then '+prefix+'-it '+tail+'; else '+prefix+'-i '+tail+'; fi')
    forced = cmd.replace("\\","\\\\").replace('"','\\"')
    return ('restrict,pty,command="'+forced+'" '+key+' gitpulse-'+marker).encode('ascii')


def write_auth(home, marker, key, new):
    # Serialize changes to this account only. Keep unrelated entries byte-for-byte.
    check(home.stat().st_uid in (0,os.getuid()) and not home.stat().st_mode & 0o022,
          "宿主机账号主目录权限不安全。")
    root = home/".ssh"
    if new is None and not root.exists():
        return
    root.mkdir(mode=0o700, exist_ok=True)
    check(not root.is_symlink() and root.stat().st_uid==os.getuid() and not root.stat().st_mode & 0o022,
          "请检查宿主机 .ssh 的所有者和写权限。")
    auth=root/"authorized_keys"
    lock = os.open(str(root), os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        def contents():
            check(not auth.is_symlink(), "不支持符号链接形式的 authorized_keys。")
            if not auth.exists():
                return b""
            st=auth.stat()
            check(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid() and st.st_nlink==1 and
                  not st.st_mode & 0o022 and st.st_size<8*1024*1024, "请检查 authorized_keys 的属性和权限。")
            return auth.read_bytes()
        old=contents()
        tag=b" gitpulse-"+marker.encode()
        pub=key.split()[1].encode()
        existing=[line for line in old.splitlines() if pub in line or line.endswith(tag)]
        if new is not None:
            if existing==[new]:
                return
            check(not existing,"专用公钥已有其他授权，未覆盖。")
            result=old+(b"\n" if old and not old.endswith(b"\n") else b"")+new+b"\n"
        else:
            if not existing:
                return
            check(len(existing)==1 and existing[0].startswith(b'restrict,pty,command="') and
                  existing[0].endswith(b" "+key.encode()+tag), "远端授权已变化，请手动核对。")
            result=b"".join(x for x in old.splitlines(keepends=True) if x.rstrip(b"\r\n")!=existing[0])
        with tempfile.NamedTemporaryFile(dir=str(root),prefix=".gp-",delete=False) as out:
            temp=Path(out.name)
            out.write(result)
            out.flush()
            os.fsync(out.fileno())
        try:
            check(contents()==old, "authorized_keys 同时被修改，请重试。")
            os.replace(str(temp),str(auth))
        finally:
            if temp.exists():
                temp.unlink()
    finally:
        os.close(lock)


def apply(req):
    check(not Path("/.dockerenv").exists() and not Path("/run/.containerenv").exists(),
          "管理入口已指向容器，请使用宿主机管理账号。")
    home=Path(pwd.getpwuid(os.getuid()).pw_dir)
    op=req["op"]
    check(op in ("inspect","install","remove"),"无效操作。")
    if op!="remove":
        exe,cid,opts=target(req,home)
        if op=="inspect":
            return {"cid":cid}
        check(cid==req["cid"],"容器已被替换，请重新核对。")
    key,marker=req["key"],req["marker"]
    check(re.fullmatch("[0-9a-f]{32}",marker) and re.fullmatch(r"ssh-ed25519 [A-Za-z0-9+/]{68}",key),
          "专用公钥格式无效。")
    check(base64.b64decode(key.split()[1]).startswith(b"\0\0\0\x0bssh-ed25519\0\0\0\x20"), "公钥类型不匹配。")
    write_auth(home,marker,key,entry(exe,cid,opts,marker,key) if op=="install" else None)
    return {"ok":True}


def invoke(req):
    try:
        print(json.dumps(apply(req)))
    except ValueError as exc:
        print(json.dumps({"error":str(exc)}))
    except Exception:
        print(json.dumps({"error":"宿主机操作失败，请检查 Linux、Python 3、Docker 和 .ssh 权限。"}))
