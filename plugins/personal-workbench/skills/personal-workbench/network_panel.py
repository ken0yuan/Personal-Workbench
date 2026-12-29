"""Windows network controls. Passwords stay in native dialogs."""
import ctypes
import ipaddress
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import threading
import lines
import company
import egress
import container_access
import existing_ssh
import cloud_gpu
import winreg
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, Signal, Slot, QSettings, QTimer
import clash_picker
from PySide6.QtNetwork import QNetworkInterface

try:
    import psutil
except ImportError:
    psutil = None

PROBE_ERRORS = (OSError, ValueError, KeyError, TypeError)
if psutil:
    PROBE_ERRORS += (psutil.Error,)

ROAMING = Path(os.environ["APPDATA"])
INTERNET = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"

def clash_path():
    saved = QSettings("GitPulse","Desk").value("FlClash","")
    if clash_picker.valid(saved):
        return Path(saved)
    # Preserve support for the previous default, without showing a fictional path.
    legacy = Path(r"D:\FlClash\FlClash.exe")
    return legacy if clash_picker.valid(legacy) else Path()



def best_interface(ip):
    index = ctypes.c_ulong()
    address = int.from_bytes(socket.inet_aton(ip), "little")
    if ctypes.windll.iphlpapi.GetBestInterface(ctypes.c_ulong(address), ctypes.byref(index)) == 0:
        return index.value


def interfaces():
    result = {}
    for adapter in QNetworkInterface.allInterfaces():
        if not adapter.flags() & QNetworkInterface.InterfaceFlag.IsUp:
            continue
        for entry in adapter.addressEntries():
            ip = entry.ip().toString()
            if entry.ip().toIPv4Address() and not ip.startswith("169.254."):
                result[adapter.index()] = (adapter.humanReadableName(), ip)
    return result


def proxy_settings():
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INTERNET) as key:
        def read(name, default):
            try:
                return winreg.QueryValueEx(key, name)[0]
            except FileNotFoundError:
                return default

        return bool(read("ProxyEnable", 0)), read("ProxyServer", "")


def clash_status(connections, processes):
    path = ROAMING / "com.follow/clash/config.yaml"
    port = None
    mode = ""
    if path.is_file():
        with path.open(encoding="utf-8-sig") as config:
            for line in config:
                if line.startswith("mixed-port:"):
                    value = line.split(":", 1)[1].strip()
                    if value.isdigit() and 0 < int(value) <= 65535:
                        port = int(value)
                if line.startswith("mode:"):
                    mode = line.split(":", 1)[1].strip().strip('"')
                if port and mode:
                    break
    listening = any(c.status == "LISTEN" and c.laddr.port == port
                    and c.laddr.ip in ("0.0.0.0", "127.0.0.1")
                    and processes.get(c.pid) == "flclashcore.exe" for c in connections)
    enabled, server = proxy_settings()
    owns = bool(port and server in (f"127.0.0.1:{port}", f"localhost:{port}"))
    return dict(port=port, mode=mode, listening=listening, enabled=enabled, owns=owns)


def set_proxy(enable):
    clash = snapshot()["clash"]
    if not clash["owns"] or (enable and not clash["listening"]):
        return "请在 FlClash 中检查本机代理端口和系统代理设置。"
    if enable != clash["enabled"]:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, INTERNET, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, int(enable))
        for option in (39, 37):
            ctypes.windll.wininet.InternetSetOptionW(None, option, None, 0)
    if proxy_settings()[0] != enable:
        return "系统代理状态已被其他程序更改，请在 FlClash 中检查。"
    return "Windows 系统代理已开启" if enable else "Windows 系统代理已关闭"


def company_profiles():
    # Only inspect the published gateway fields. Login data stays in UniVPN.
    profiles = {}
    for path in sorted((ROAMING / "UniVPN/config").glob("*.ini")):
        try:
            if path.is_symlink() or path.stat().st_size>65536:
                continue
            endpoint={}
            with path.open(encoding="utf-8-sig",errors="replace") as stream:
                for line in stream:
                    key,_,value=line.partition("=")
                    if key.strip() in ("GatewayAddress","GatewayPort"):
                        endpoint[key.strip()]=value.strip()
            host=str(ipaddress.IPv4Address(endpoint["GatewayAddress"]))
            port=lines.port(endpoint["GatewayPort"])
        except (KeyError,ValueError,OSError):
            continue
        identity=f"{path.stem}\0{host}\0{port}"
        key=hashlib.sha256(identity.encode()).hexdigest()
        profiles[key]=(path.stem,(host,port))
    return profiles


def external_status(connections, processes, adapters):
    peers = {tuple(c.raddr) for c in connections if c.status=="ESTABLISHED"
             and processes.get(c.pid) in ("univpncs.exe","univpn.exe")}
    profiles=company_profiles()
    matches=[k for k,(_,endpoint) in profiles.items() if endpoint in peers]
    current=matches[0] if len(matches)==1 else ""
    index=best_interface("1.1.1.1")
    name,ip=adapters.get(index,("未知",""))
    tap=any(i.index()==index and i.name().startswith("iftype53_") for i in QNetworkInterface.allInterfaces())
    active=bool(matches and tap and ip)
    return dict(interface=name,ip=ip,active=active,current=current,ambiguous=len(matches)>1)


def vpn_status(name, adapters):
    try:
        cfg, meta = lines.read(name)
        client = cfg["client"]
        live = lines.event(cfg,"live")
        index = next((idx for idx,address in adapters.items() if address==("UV2-"+name,client)),None)
        routed = lambda addr: bool(index and best_interface(addr)==index)
        for host in meta["hosts"]:
            host["routed"] = routed(host["address"])
        targets = [ipaddress.IPv4Network(t) for t in cfg["targets"]]
        routes = [routed(str(n.network_address)) for n in targets]
        ready = live and lines.event(cfg,"ready")
        state = "未连接"
        if ready:
            state = "路由就绪" if all(routes) and all(h["routed"] for h in meta["hosts"]) else "检查路由"
        elif live:
            state = ("等待验证码" if lines.event(cfg,"otp") else
                     "检查路由" if lines.event(cfg,"logged") else "登录中")
        elif index:
            state = "检查网卡"
        return dict(**meta,state=state,live=live or bool(index),ip=client if index else "",
                    protocol=cfg["protocol"],gateway=f"{cfg['gateway']}:{cfg['port']}",
                    ranges=[str(n) for n in targets if n.prefixlen!=32])
    except (ValueError,KeyError,OSError,TypeError,AttributeError):
        return dict(state="配置不可用",hosts=[],label=name,ranges=[])


def snapshot():
    if not psutil:
        raise ImportError("psutil")
    connections = psutil.net_connections("tcp4")
    processes = {p.pid: (p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}
    adapters = interfaces()
    servers={name: vpn_status(name, adapters) for name in lines.names()}
    exe=clash_path()
    clash=dict(**clash_status(connections, processes),path=str(exe) if exe.is_absolute() else "")
    companies=company.status(adapters,best_interface)
    return dict(clash=clash,
                external=external_status(connections, processes, adapters),
                companies=companies,
                routing=egress.describe(adapters,companies,servers,clash,connections,processes,best_interface),
                gpus={**cloud_gpu.summary("GPU"),**container_access.summary("GPU")},
                containers={**existing_ssh.links(servers),**container_access.summary("NPU"),**cloud_gpu.summary("NPU")},
                servers=servers,
                manager="univpn-manager.exe" in processes.values())


def check_web(source, proxy=False):
    args = ["--proxy", f"http://127.0.0.1:{source}", "--noproxy", ""] if proxy else [
        "--noproxy", "*", "--interface", source]
    try:
        result = subprocess.run([str(Path(os.environ["SystemRoot"]) / "System32/curl.exe"),
                                 "-q", "-4", "-s", "--max-time", "6", *args,
                                 "-o", "NUL", "-w", "%{http_code} %{time_total} %{local_ip}",
                                 "https://www.google.com/generate_204"],
                                capture_output=True, timeout=8, creationflags=subprocess.CREATE_NO_WINDOW)
        code, elapsed, local = result.stdout.decode().split()
        if result.returncode == 0 and code == "204" and (proxy or local == source):
            return f"HTTPS · {round(float(elapsed) * 1000)} ms"
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return "HTTPS 检测失败"


def measure(data):
    results = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        if data["clash"]["listening"]:
            results["clash"] = pool.submit(check_web, data["clash"]["port"], True)
        if data["external"]["active"]:
            results["external"] = pool.submit(check_web, data["external"]["ip"])
        for name,row in data["companies"].items():
            if row["ready"]:
                results[name]=pool.submit(check_web,row["ip"])
        return {key: job.result() for key, job in results.items()}


def launch(action):
    if action.startswith("recheck:"):
        return existing_ssh.recheck(action.partition(":")[2])
    if action == "clash":
        exe = clash_path()
        lines.require(exe.is_absolute() and exe.name.lower()=="flclash.exe" and exe.is_file(),"请先选择本机的 FlClash.exe。")
        os.startfile(str(exe))
        return "请在 FlClash 中选择节点或模式"
    if action.startswith(("officeConnect:","officeStop:","officeProbe:")):
        before=snapshot()
        return company.operate(action,before["external"],before["companies"])
    op,name,rev = action.split(":")
    cfg,meta = lines.read(name)
    lines.require(meta["rev"]==rev,"配置已变化，请刷新。")
    live=lines.event(cfg,"live")
    if op in ("stop","repair"):
        lines.require(live,"这条专线已经断开。")
        lines.event(cfg,op)
        return "已请求断开" if op=="stop" else "已请求重新检查路由"
    lines.require(not live,"已有连接或正在登录，请查看登录弹窗。")
    if op=="probe":
        return meta["label"]+" · 网关验证通过，协议 "+lines.probe(name,cfg)+"。未提交账号密码。"
    if op=="connect":
        return lines.connect(name,cfg)
    raise lines.Problem("不支持此操作。")


class NetworkPanel(QObject):
    updated = Signal(str)
    hardwareUpdate = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.lock = threading.Lock()
        self.readers = {}
        self.reader_lock = threading.Lock()

    @Slot(str,str,result=str)
    def hostSetup(self,kind,marker):
        try:
            from host_form import configure
            return json.dumps(configure(self.parent(),kind,marker))
        except lines.Problem as exc:
            return json.dumps(dict(error=str(exc)))
        except Exception:
            return json.dumps(dict(error="无法打开 SSH 设置，请检查本机配置。"))

    @Slot(str,result=str)
    def forgetGpu(self,marker):
        try:
            if marker in self.readers:
                return "读取中，请完成后再清除登录。"
            return cloud_gpu.forget(self.parent(),marker)
        except Exception:
            return "清除登录失败。"

    @Slot(str,str)
    def hardware(self,marker,token):
        self.start_read(marker,token,True)

    @Slot(str,str)
    def monitor(self,marker,token):
        self.start_read(marker,token,False)

    def start_read(self,marker,token,interactive):
        if not re.fullmatch(r"(?:[gn]pu-[a-f0-9]{32}|existing-[a-f0-9]{24}|[a-f0-9]{32})",marker):
            self.hardwareUpdate.emit(json.dumps(dict(token=token,error="无效的入口。")))
            return
        # Reopening the same container follows the in-flight read.
        with self.reader_lock:
            running=marker in self.readers
            self.readers[marker]=token
        if running:
            return
        try:
            auth=cloud_gpu.login(self.parent(),marker,interactive) if marker.startswith(("gpu-","npu-")) else None
        except Exception as exc:
            with self.reader_lock:
                token=self.readers.pop(marker)
            msg=str(exc) if isinstance(exc,lines.Problem) else "无法打开本机登录设置。"
            self.hardwareUpdate.emit(json.dumps(dict(token=token,error=msg)))
            return
        threading.Thread(target=self.read_hardware,args=(marker,auth),daemon=True).start()

    def read_hardware(self,marker,auth):
        def partial(data):
            self.hardwareUpdate.emit(json.dumps(dict(token=self.readers[marker],data=data,loading=True)))
        payload={}
        try:
            import hardware
            payload["data"]=cloud_gpu.collect(marker,auth,partial) if auth else hardware.collect(marker,partial)
        except lines.Problem as exc:
            payload["error"]=str(exc)
        except subprocess.TimeoutExpired:
            payload["error"]="SSH 超时，请检查专线。"
        except Exception:
            payload["error"]="读取资源失败，请复检容器入口。"
        finally:
            with self.reader_lock:
                payload["token"]=self.readers.pop(marker)
            self.hardwareUpdate.emit(json.dumps(payload))

    @Slot(str,str,str,result=str)
    def connectionForm(self,kind,name,rev):
        from connection_form import configure
        if self.lock.locked():
            return "请等待网络操作完成。"
        return configure(self.parent(),kind,name,rev)

    @Slot(str,str,result=str)
    def containerAccess(self,action,name):
        from container_form import open_access
        try:
            if action=="copyHost":
                from host_form import copy_host
                return copy_host(name)
            return open_access(self.parent(),action,name)
        except lines.Problem as exc:
            return str(exc)
        except (OSError,ValueError,KeyError,TypeError):
            return "无法打开容器配置，请刷新后重试。"

    @Slot()
    def chooseClash(self):
        if self.pick_clash()=="clash":
            self.request("refresh")

    def pick_clash(self, allow_skip=False):
        return clash_picker.pick(self.parent(),QSettings("GitPulse","Desk"),allow_skip)

    @Slot(result=str)
    def copyNetworkGuide(self):
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(
            "请使用 Personal Workbench 的 network_list 查询网络出口，结合我的要求为当前服务选择 direct、company 或 flclash。"
            "需要时用 network_login 打开本机登录窗口。用 network_check 检查单个服务，"
            "用 network_open 取得本次任务专用的临时代理，仅传给目标服务，完成后调用 network_close。"
            "不要保存、回显临时代理凭据，不更改系统代理或默认路由。")
        return "已复制调用说明，可以粘贴到 AI 对话中。"

    @Slot(str, result=bool)
    def request(self, action):
        if not self.lock.acquire(blocking=False):
            return False
        threading.Thread(target=self.run, args=(action,), daemon=True).start()
        return True

    def _finish(self,payload):
        self.lock.release()
        self.updated.emit(json.dumps(payload))

    def _review(self,action,observed):
        try:
            from certificate_review import review_action
            resume,note=review_action(self.parent(),action,observed)
            if resume:
                threading.Thread(target=self.run,args=(resume,),daemon=True).start()
                return
            if note:
                self._finish({"note":note})
                return
            message="已取消，未向网关发送登录信息。"
        except lines.Problem as exc:
            message=str(exc)
        except Exception:
            message="无法完成证书核对，请刷新线路后重试。"
        self._finish({"error":message})

    def run(self, action):
        payload = {}
        reviewing = False
        try:
            if action in ("enable", "disable"):
                payload["note"] = set_proxy(action == "enable")
            elif action not in ("refresh", "test"):
                payload["note"] = launch(action)
            data = snapshot()
            if action == "test":
                payload["tests"] = measure(data)
            payload["data"] = data
        except company.CertificateReviewNeeded as exc:
            # Keep this request exclusive while the native UI is open. Neither
            # the observed certificate nor the user's decision goes via JS.
            QTimer.singleShot(0,self,lambda digest=exc.fingerprint: self._review(action,digest))
            reviewing = True
        except ImportError:
            payload["error"] = "当前 Python 缺少 psutil，暂时无法检查网络。"
        except lines.Problem as exc:
            payload["error"] = str(exc)
        except subprocess.TimeoutExpired:
            payload["error"] = "网关验证超时，请检查地址与网络。"
        except (OSError,AttributeError) as exc:
            payload["error"] = "已取消管理员授权。" if getattr(exc,"winerror",0)==1223 else "操作失败，请检查程序路径、文件权限和本机服务。"
        except PROBE_ERRORS:
            payload["error"] = "操作失败，请检查客户端安装路径、权限和运行状态。"
        finally:
            if not reviewing:
                self._finish(payload)

