"""Password-only SSH monitoring for GPU/NPU hosts and existing AutoDL endpoints."""
import asyncio
import hashlib
import json
import os
import re
import socket
from pathlib import Path

import lines
import login_settings

FILE=Path(os.environ["LOCALAPPDATA"])/"GitPulse"/"cloud-gpu.json"
_session={}


def autodl(x):
    return bool(re.fullmatch(r"connect\.[a-z0-9-]+\.seetacloud\.com",x["host"]))


def validate(x):
    lines.require(x.get("kind","GPU") in ("GPU","NPU"),"请确认设备类型。")
    host,_=lines.gateway(x["host"])
    lines.require(host==x["host"],"请将 IP 或域名和端口分开填写。")
    lines.require(lines.port(x["port"])==x["port"] and lines.USER.fullmatch(x["user"]),"请检查 SSH 账号和端口。")
    for field in ("alias","adapter","model"):
        lines.account_alias(x.get(field,""))
    if "hostkey" in x:
        lines.require(re.fullmatch(r"(?:ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521)) [A-Za-z0-9+/=]+",x["hostkey"]),"SSH 公钥格式无效。")


def key(item):
    scope=[item[k] for k in ("host","port","user","hostkey")]
    return item.get("kind","GPU").lower()+"-"+hashlib.sha256(json.dumps(scope).encode()).hexdigest()[:32]


def records():
    try:
        rows=json.loads(FILE.read_bytes())
        result={}
        for x in rows:
            try:
                validate(x)
                result[key(x)]=x
            except (AttributeError,ValueError,KeyError,TypeError):
                continue
        return result
    except (OSError,ValueError,KeyError,TypeError):
        return {}


def summary(kind="GPU"):
    return {k:dict(direct=True,provider=autodl(x),label=x.get("alias") or
                   (f'AutoDL · {x["port"]}' if autodl(x) else x["host"]),
                   container=f'{x["host"]}:{x["port"]}',model=x.get("model",""),
                   adapter=x.get("adapter") or "系统路由",user=x["user"])
            for k,x in records().items() if x.get("kind","GPU")==kind}


def target(marker):
    return "GitPulse/AutoDL/"+marker


def clear(marker):
    login_settings.forget(target(marker))
    _session.pop(marker,None)


def remember(marker,user,password,persist):
    if persist:
        login_settings.store(target(marker),user,password)
        _session.pop(marker,None)
    else:
        clear(marker)
        _session[marker]=password


def change(before,item=None,password=None,persist=False):
    old=key(before) if before else ""
    raw=FILE.read_bytes() if FILE.exists() else None
    rows=json.loads(raw) if raw else []
    lines.require(isinstance(rows,list) and (not before or before in rows),"配置已变化，请刷新。")
    if before:
        rows.remove(before)
    if item:
        validate(item)
        marker=key(item)
        lines.require(all(key(row)!=marker for row in rows),"该页面已有这个 SSH 账号，请编辑已有入口。")
        rows.insert(0,item)
    else:
        marker=""
    FILE.parent.mkdir(parents=True,exist_ok=True)
    lines.write(FILE,rows)
    if password is not None and item:
        try:
            remember(marker,item["user"],password,persist)
        except Exception:
            lines.write(FILE,json.loads(raw) if raw else [])
            raise lines.Problem("无法保存登录信息，已还原入口。")
    if old and old!=marker:
        clear(old)
    return marker


def forget(parent,marker):
    from PySide6.QtWidgets import QMessageBox
    x=records().get(marker)
    if x and QMessageBox.question(parent,"清除登录",
            f'清除 {x["host"]}:{x["port"]} 保存的 SSH 密码？',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
        clear(marker)
        return "已清除本机保存的 SSH 登录信息。"
    return ""


def login(parent,marker,interactive=True):
    import win32cred,pywintypes
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLineEdit,QCheckBox
    from connection_form import STYLE,field,button,label
    x=records().get(marker)
    lines.require(x,"请刷新 SSH 入口。")
    if marker in _session:
        return x,_session[marker],False
    try:
        cred=win32cred.CredRead(target(marker),win32cred.CRED_TYPE_GENERIC)
        if cred["UserName"]==x["user"]:
            return x,cred["CredentialBlob"].decode("utf-16-le"),False
    except pywintypes.error as exc:
        if exc.winerror!=1168:
            raise
    lines.require(interactive,"待登录，请点击登录。")
    dlg=QDialog(parent)
    dlg.setWindowTitle(x.get("kind","GPU")+" · SSH 密码登录")
    dlg.setStyleSheet(STYLE)
    dlg.setMinimumWidth(460)
    layout=QVBoxLayout(dlg)
    layout.setContentsMargins(24,22,24,22)
    layout.setSpacing(15)
    layout.addWidget(label(f'{x["user"]}@{x["host"]}:{x["port"]}'))
    layout.addWidget(label("使用已有的主机指纹验证 SSH，只读查询设备与存储。","muted"))
    password=field("gpuLogin","SSH 密码","输入该实例的 SSH 密码")
    password.setEchoMode(QLineEdit.Password)
    layout.addWidget(password)
    save=QCheckBox("验证通过后保存到 Windows 凭据管理器")
    layout.addWidget(save)
    controls=QHBoxLayout()
    controls.addStretch()
    controls.addWidget(button("取消","link",dlg.reject))
    ok=button("读取资源","primary",dlg.accept)
    ok.setDefault(True)
    controls.addWidget(ok)
    layout.addLayout(controls)
    try:
        lines.require(dlg.exec() and password.text(),"已取消读取，请点击登录重试。")
        return x,password.text(),save.isChecked() or "session"
    finally:
        password.clear()
        dlg.deleteLater()


def source_ip(item):
    if not item.get("adapter"):
        return None
    from network_panel import interfaces
    addr=next((ip for name,ip in interfaces().values() if name==item["adapter"]),None)
    lines.require(addr,"请先连接 "+item["adapter"]+" 网络。")
    return addr


def bind_address(item):
    ip=source_ip(item)
    return (ip,0) if ip else ()


async def query(x,password,progress):
    import asyncssh
    import hardware
    known=asyncssh.import_public_key(x["hostkey"])
    try:
        async with asyncssh.connect(x["host"],x["port"],config=None,username=x["user"],
                local_addr=bind_address(x),family=socket.AF_INET,known_hosts=([known],[],[]),
                server_host_key_algs=[a.decode("ascii") for a in known.sig_algorithms if a!=b"ssh-rsa"],
                client_keys=None,agent_path=None,kbdint_auth=False,agent_forwarding=False,
                password=password,preferred_auth=["password"],connect_timeout=12,login_timeout=15) as conn:
            probe=hardware.AUTODL_PROBE if autodl(x) else hardware.HOST_PROBE
            r=await conn.run(probe,timeout=32,errors="replace")
            lines.require(r.exit_status!=42,"此 SSH 地址指向容器，请填写宿主机的 SSH 地址。")
            header,sep,raw=r.stdout.replace("\r","").partition("\nGP_CARDS\n")
            lines.require(r.exit_status==0 and sep and "GP_END" in raw,"实例未返回完整的硬件信息。")
            data=hardware.system_info(header,None)
            if progress:
                progress(data)
            return dict(data,**hardware.accelerator_info(raw))
    except asyncssh.HostKeyNotVerifiable:
        raise lines.Problem("SSH 主机指纹不匹配，已停止连接，请核实设备身份。")
    except asyncssh.PermissionDenied:
        raise lines.Problem("SSH 登录失败，已暂停自动登录。请清除已存登录并重新输入密码。")
    except ConnectionRefusedError:
        raise lines.Problem("设备拒绝 SSH 连接，请确认已开机、SSH 端口仍然有效。")
    except (asyncssh.Error,OSError,asyncio.TimeoutError):
        raise lines.Problem("SSH 未连接，请检查设备、网络和端口。")


def collect(marker,auth,progress):
    x,password,save=auth
    lines.require(key(x)==marker,"实例已变化，请刷新。")
    data=asyncio.run(query(x,password,progress))
    if save:
        try:
            if records().get(marker)==x:
                remember(marker,x["user"],password,save is True)
        except Exception:
            data["notices"].append("登录成功，密码未保存。")
    return data

