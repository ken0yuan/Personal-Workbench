"""Personal Workbench local network API. JSON over MCP stdio or a single CLI invocation."""
from pathlib import Path
import json
import subprocess
import sys

import egress
import lines

VERSION="1.14.0"
PROTOCOLS=("2025-11-25","2025-06-18","2025-03-26","2024-11-05")
VIA={"type":"string","enum":list(egress.EXITS),"description":"Choose one available exit for this task."}
HOST={"type":"string","maxLength":253,"description":"Public DNS name of the single requested service, no URL or credentials."}
PORT={"type":"integer","minimum":1,"maximum":65535,"default":443}
TARGET=dict(via=VIA,host=HOST,port=PORT)
TOOLS={}


def tool(name,description,fields,required=(),readonly=False):
    TOOLS[name]=dict(name=name,description=description,
        inputSchema=dict(type="object",properties=fields,required=list(required),additionalProperties=False),
        annotations=dict(readOnlyHint=readonly,destructiveHint=False,openWorldHint=name in ("network_check","network_open","network_login")))


tool("open_personal_workbench","Open or focus the local Personal Workbench window when the user requests the workbench. The first launch includes the setup guide.",{})
tool("network_list","List available Personal Workbench network exits for this task. No connection, login or target probing.",
     {},readonly=True)
tool("network_check","Test TLS for the requested service through exactly one selected exit. No authentication or email. Set smtp_noop only to check SMTPS on 465.",
     dict(**TARGET,smtp_noop={"type":"boolean","default":False}),("via","host"),True)
tool("network_open","Open a temporary loopback HTTP CONNECT proxy restricted to one host:port via the selected exit. Pass proxy_url only to that service, never display or persist it. Use network_close when done.",
     dict(**TARGET,ttl={"type":"integer","minimum":30,"maximum":900,"default":300}),("via","host"))
tool("network_close","Release one temporary service route by its handle. This does not disconnect the VPN.",
     dict(handle={"type":"string","maxLength":48}),("handle",))
tool("network_login","Open the local login or settings window only when requested or needed for a user-authorized task. The user enters all credentials locally. Check readiness with network_list.",
     dict(via=VIA,configure={"type":"boolean","default":False}),("via",))


def login(via,configure=False):
    if via=="direct":
        return dict(interface=via,status="no_login_required")
    if not configure and egress.current()["paths"][via]["ready"]:
        return dict(interface=via,status="already_available")
    if via=="flclash":
        import network_panel
        network_panel.launch("clash")
    else:
        exe=Path(sys.executable).with_name("pythonw.exe")
        script=Path(__file__).resolve().with_name("network_login.py")
        lines.require(exe.is_file() and script.is_file(),"无法找到登录组件。")
        subprocess.Popen([str(exe),"-B",str(script),"configure" if configure else "connect"],
                         stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         cwd=script.parent,creationflags=subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP,
                         close_fds=True)
    return dict(interface=via,status="local_window_requested",next="network_list")


def validate(name,args):
    lines.require(isinstance(name,str) and name in TOOLS and isinstance(args,dict),"无效的网络操作。")
    schema=TOOLS[name]["inputSchema"]
    lines.require(set(schema["required"])<=set(args)<=set(schema["properties"]),"参数缺失或包含不支持的字段。")
    for k,v in args.items():
        spec=schema["properties"][k]
        lines.require(type(v) is {"string":str,"integer":int,"boolean":bool}[spec["type"]],"参数类型不正确。")
        if "enum" in spec:lines.require(v in spec["enum"],"未知的网络出口。")
        if "maxLength" in spec:lines.require(0<len(v)<=spec["maxLength"],"参数长度无效。")
        if "minimum" in spec:lines.require(spec["minimum"]<=v<=spec["maximum"],"参数超出允许范围。")


class Session:
    def __init__(self):
        self.routes={}
        self.application=None

    def call(self,name,args):
        validate(name,args)
        # Discovery is stdio only. Do not load any GUI runtime during startup.
        if name!="network_close" and self.application is None:
            from PySide6.QtCore import QCoreApplication
            self.application=QCoreApplication.instance() or QCoreApplication([sys.argv[0]])
        if name=="open_personal_workbench":
            import launch
            try:return dict(window=launch.show())
            except (OSError,RuntimeError):
                raise lines.Problem("工作台未确认就绪。请检查本机的 WebView2 和工作台安装目录。")
        self.routes={k:r for k,r in self.routes.items() if not r.gate.stop.is_set()}
        if name=="network_list":return egress.list_interfaces()
        if name=="network_check":return egress.check_service(**args)
        if name=="network_login":return login(**args)
        if name=="network_open":
            lines.require(len(self.routes)<8,"临时连接过多，请释放已完成的服务。")
            r=egress.ServiceRoute(**args)
            self.routes[r.handle]=r
            return r.info
        route=self.routes.pop(args["handle"],None)
        if route:route.close()
        return dict(released=bool(route),used=bool(route and route.gate.used.is_set()))

    def close(self):
        for route in self.routes.values():route.close()
        self.routes.clear()

    def invoke(self,name,args):
        try:
            value=self.call(name,args)
            return value, False
        except lines.Problem as e:
            return {"error":str(e)},True
        except (OSError,RuntimeError,subprocess.SubprocessError):
            return {"error":"无法访问所选网络或本机组件，未自动换线。"},True
        except Exception:
            return {"error":"网络操作未完成，请检查工作台和本机网络状态。"},True

    def answer(self,msg):
        if not isinstance(msg,dict) or msg.get("jsonrpc")!="2.0" or not isinstance(msg.get("method"),str):
            return error(None,-32600,"Invalid Request")
        method=msg["method"]
        if "id" not in msg:return None
        key=msg["id"]
        params=msg.get("params",{})
        if not isinstance(params,dict):return error(key,-32602,"Invalid params")
        if method=="initialize":
            v=params.get("protocolVersion")
            result=dict(protocolVersion=v if v in PROTOCOLS else PROTOCOLS[0],
                        capabilities=dict(tools={}),serverInfo=dict(name="personal-workbench-network",version=VERSION))
        elif method=="ping":result={}
        elif method=="tools/list":result=dict(tools=list(TOOLS.values()))
        elif method=="tools/call":
            value,failed=self.invoke(params.get("name"),params.get("arguments",{}))
            result=dict(content=[dict(type="text",text=json.dumps(value,ensure_ascii=False))],
                        structuredContent=value,isError=failed)
        else:return error(key,-32601,"Method not found")
        return dict(jsonrpc="2.0",id=key,result=result)


def error(key,code,text):
    return dict(jsonrpc="2.0",id=key,error=dict(code=code,message=text))


def output(value):
    sys.stdout.buffer.write(json.dumps(value,ensure_ascii=False,separators=(",",":")).encode("utf8")+b"\n")
    sys.stdout.buffer.flush()


def serve(session):
    for data in sys.stdin.buffer:
        try:
            if len(data)>65536:raise ValueError()
            result=session.answer(json.loads(data))
        except (ValueError,RecursionError):
            result=error(None,-32700,"Parse error")
        if result is not None:output(result)


def main():
    session=Session()
    try:
        if sys.argv[1:] in ([],["serve"]):
            serve(session)
            return 0
        import argparse
        parser=argparse.ArgumentParser(description="Personal Workbench per-service network interfaces")
        sub=parser.add_subparsers(dest="command",required=True)
        sub.add_parser("list")
        for operation in ("login","check","open"):
            p=sub.add_parser(operation)
            p.add_argument("--via",choices=tuple(egress.EXITS),required=True)
            if operation=="login":
                p.add_argument("--configure",action="store_true")
                continue
            p.add_argument("--host",required=True)
            p.add_argument("--port",type=int,default=443)
            if operation=="check":p.add_argument("--smtp-noop",action="store_true")
            if operation=="open":p.add_argument("--ttl",type=int,default=300)
        args=vars(parser.parse_args())
        name="network_"+args.pop("command")
        value,failed=session.invoke(name,args)
        output(value)
        if not failed and name=="network_open":
            session.routes[value["handle"]].worker.join()
        return int(failed)
    finally:
        session.close()


if __name__=="__main__":
    try:sys.exit(main())
    except (KeyboardInterrupt,BrokenPipeError):pass
