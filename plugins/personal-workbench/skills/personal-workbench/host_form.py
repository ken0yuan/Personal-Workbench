"""Native password-only SSH host setup. Never send credentials to the web page."""
import asyncio
import re
import threading
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import (QApplication,QCheckBox,QComboBox,QDialog,QHBoxLayout,
                               QLineEdit,QMessageBox,QVBoxLayout)
import cloud_gpu as direct
import container_access as access
import lines
from connection_form import STYLE,button,field,group,label,row


class Host(QDialog):
    finishedStep=Signal(object,str)

    def __init__(self,parent,kind,previous=None):
        super().__init__(parent)
        self.kind=kind
        self.old=previous
        self.busy=False
        self.marker=""
        self.checked=None
        self.setWindowTitle(kind+" · "+("编辑" if previous else "添加")+"宿主机 SSH")
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(540)
        box=QVBoxLayout(self)
        box.setSpacing(16)
        box.setContentsMargins(24,22,24,22)
        box.addWidget(label("账号密码直连 SSH 服务，读取设备状态。不会安装密钥或切换到 Docker 容器。","muted"))
        x=previous or {}
        self.first,top=group(box)
        self.alias=field("alias","设备别名","如 训练机 A（选填）",x.get("alias",""),60)
        self.host=field("host","主机地址","IP、域名，或粘贴 ssh -p 端口 用户@主机",x.get("host",""))
        self.port=field("port","端口","22",str(x.get("port",22)),5)
        self.port.setMaximumWidth(78)
        self.user=field("user","SSH 账号","宿主机登录账号",x.get("user",""),127)
        self.network=QComboBox()
        self.network.addItem("系统路由","")
        from network_panel import interfaces
        names={n for n,_ in interfaces().values()}
        if x.get("adapter"):names.add(x["adapter"])
        for n in sorted(names):
            self.network.addItem(n,n)
        self.network.setCurrentIndex(self.network.findData(x.get("adapter","")))
        self.pick=QComboBox()
        self.pick.addItem("手动填写",None)
        for name in lines.names():
            try:
                _,meta=lines.read(name)
            except (ValueError,KeyError,OSError,TypeError):
                continue
            for h in meta["hosts"]:
                self.pick.addItem(meta["label"]+" · "+h["address"],dict(h,nic="UV2-"+name))
        self.pick.activated.connect(self.select)
        if self.pick.count()>1:
            row(top,"已有专线",self.pick)
        row(top,"设备别名",self.alias)
        row(top,"主机 / 端口",self.host,self.port)
        row(top,"SSH 账号",self.user)
        row(top,"出口网卡",self.network)
        self.host.textEdited.connect(self.parse)
        self.second,auth=group(box)
        self.address=label("")
        self.address.setWordWrap(True)
        self.fingerprint=label("","muted")
        self.fingerprint.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.confirm=QCheckBox("我已通过管理员或控制台核对此 SSH 主机指纹")
        for w in (self.address,self.fingerprint,self.confirm):auth.addWidget(w)
        self.password=field("password","SSH 密码","请输入此 SSH 账号的密码")
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setContextMenuPolicy(Qt.NoContextMenu)
        self.password.setInputMethodHints(Qt.ImhHiddenText|Qt.ImhNoPredictiveText|Qt.ImhSensitiveData)
        row(auth,"SSH 密码",self.password)
        self.remember=QCheckBox("验证通过后保存到 Windows 凭据管理器")
        auth.addWidget(self.remember)
        self.notice=label("未勾选时只在工作台本次运行期间保留密码。","muted")
        self.notice.setWordWrap(True)
        auth.addWidget(self.notice)
        self.second.hide()
        self.error=label("","error")
        self.error.setWordWrap(True)
        self.error.hide()
        box.addWidget(self.error)
        bottom=QHBoxLayout()
        self.remove=button("移除入口","link",self.remove_entry)
        self.remove.setVisible(bool(previous))
        bottom.addWidget(self.remove)
        bottom.addStretch()
        self.back=button("返回","",self.previous)
        self.back.hide()
        self.cancel=button("取消","",self.reject)
        self.go=button("核对主机","primary",self.submit)
        self.go.setDefault(True)
        for w in (self.back,self.cancel,self.go):bottom.addWidget(w)
        box.addLayout(bottom)
        self.finishedStep.connect(self.complete)

    def parse(self,text):
        m=re.fullmatch(r"\s*ssh\s+(?:-p\s*(\d+)\s+)?([\w.-]+)@([\w.-]+)(?:\s+-p\s*(\d+))?\s*",text)
        if m and not (m[1] and m[4]):
            self.host.setText(m[3])
            self.user.setText(m[2])
            self.port.setText(m[1] or m[4] or "22")

    def select(self,i):
        h=self.pick.itemData(i)
        if not h:return
        self.host.setText(h["address"])
        self.port.setText(str(h["port"]))
        self.user.setText(h.get("user",""))
        if self.network.findData(h["nic"])<0:
            self.network.addItem(h["nic"]+"（未连接）",h["nic"])
        self.network.setCurrentIndex(self.network.findData(h["nic"]))

    def remove_entry(self):
        if QMessageBox.question(self,"移除入口","从工作台移除此 SSH 入口和已存密码？服务器和容器授权不变。",
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        try:
            direct.change(self.old)
            self.accept()
        except Exception:
            self.fail("未能完整移除入口，请刷新后检查本机配置。")

    def values(self):
        req=dict(host=self.host.text().strip().lower(),port=lines.port(self.port.text()),
              user=self.user.text().strip(),kind=self.kind,alias=self.alias.text().strip(),
              adapter=self.network.currentData(),model="")
        direct.validate(req)
        if self.old and all(self.old[k]==req[k] for k in ("host","port")):
            req["hostkey"]=self.old["hostkey"]
            req["model"]=self.old.get("model","")
        return req

    def previous(self):
        self.checked=None
        self.password.clear()
        self.confirm.setChecked(False)
        self.second.hide()
        self.back.hide()
        self.first.show()
        self.remove.setVisible(bool(self.old))
        self.error.hide()
        self.go.setText("核对主机")
        self.adjustSize()

    def fail(self,msg):
        self.error.setText(msg)
        self.error.show()

    def submit(self):
        if self.busy:return
        try:
            req=self.values()
            password=None
            if self.checked:
                lines.require(self.confirm.isChecked(),"请先核对 SSH 指纹。")
                req["hostkey"]=self.checked["key"]
                password=self.password.text()
                lines.require(password and "\0" not in password,"请输入 SSH 密码。")
                self.password.clear()
        except (TypeError,ValueError) as exc:
            self.fail(str(exc) if isinstance(exc,lines.Problem) else "请检查主机、端口和账号。")
            return
        self.error.hide()
        self.busy=True
        self.go.setText("正在验证…" if self.checked else "正在核对…")
        self.setEnabled(False)
        threading.Thread(target=self.check,args=(req,password,self.remember.isChecked()),daemon=True).start()

    def check(self,req,password,remember):
        result=None
        error=""
        try:
            if password is None:
                result=asyncio.run(access.identify_host(req,direct.bind_address(req)))
            else:
                data=asyncio.run(direct.query(req,password,None))
                models=list(dict.fromkeys(c["model"] for c in data["cards"] if c["kind"]==self.kind))
                if models:req["model"]=" / ".join(models)[:100]
                result=direct.change(self.old,req,password,remember)
        except lines.Problem as e:
            error=str(e)
        except (OSError,TimeoutError):
            error="无法连接，请检查网络、主机和端口。"
        except Exception:
            error="验证或保存失败，请检查 SSH 服务和本机权限。"
        self.finishedStep.emit(result,error)

    def complete(self,result,error):
        self.busy=False
        self.setEnabled(True)
        if error:
            self.fail(error)
        elif isinstance(result,dict):
            self.checked=result
            req=self.values()
            text=f'{req["user"]}@{req["host"]}:{req["port"]}'
            if direct.autodl(req):text+="  ·  AutoDL 提供的 SSH 环境"
            self.address.setText(text)
            self.fingerprint.setText(("已匹配   " if result["known"] else "首次连接   ")+result["fingerprint"])
            self.confirm.setChecked(result["known"])
            self.confirm.setVisible(not result["known"])
            self.first.hide()
            self.remove.hide()
            self.second.show()
            self.back.show()
            if self.old:self.notice.setText("未勾选时只在本次运行期间使用新密码，保存后清除旧凭据。")
            self.password.setFocus()
        else:
            self.marker=result
            self.accept()
        self.go.setText("验证并保存" if self.checked else "核对主机")
        self.adjustSize()

    def reject(self):
        if not self.busy:super().reject()

    def closeEvent(self,event):
        if self.busy:event.ignore()
        else:super().closeEvent(event)


def configure(parent,kind,marker):
    lines.require(kind in ("GPU","NPU"),"设备类型错误。")
    old=direct.records().get(marker)
    lines.require(not marker or old and old.get("kind","GPU")==kind,"入口已变化，请刷新。")
    dialog=Host(parent,kind,old)
    try:
        if dialog.exec():
            return dict(marker=dialog.marker,note="SSH 登录验证通过，已保存。" if dialog.marker else "已移除 SSH 入口。")
        return {}
    finally:
        dialog.password.clear()
        dialog.deleteLater()


def copy_host(marker):
    x=direct.records().get(marker)
    lines.require(x,"入口已变化，请刷新。")
    bound=direct.source_ip(x)
    source="-b "+bound+" " if bound else ""
    cmd=f'ssh -F none {source}-o PubkeyAuthentication=no -o PreferredAuthentications=password -p {x["port"]} {x["user"]}@{x["host"]}'
    QApplication.clipboard().setText(cmd)
    return "已复制 SSH 命令。请在自己的终端核对主机指纹并输入密码。"

