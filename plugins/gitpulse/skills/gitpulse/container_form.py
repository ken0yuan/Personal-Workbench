"""Native two-step dialog for restricted container access."""
import asyncio
import threading
import subprocess
from pathlib import Path
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFileDialog,QComboBox,
        QLineEdit,QCheckBox,QMessageBox,QScrollArea,QWidget,QApplication)
import lines
import container_access as access
from connection_form import STYLE,field,row,button,label,group


class Access(QDialog):
    finishedStep=Signal(object,str)

    def __init__(self,parent,record=None,server="",kind="NPU"):
        super().__init__(parent)
        self.record=record
        self.busy=False
        self.key=""
        self.notice=""
        self.setWindowTitle("撤销容器免密登录" if record else "配置容器免密登录")
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(545)
        box=QVBoxLayout(self)
        box.setContentsMargins(20,18,20,18)
        box.setSpacing(14)
        text=label("仅撤销这条专用密钥和 SSH 别名。已有 SSH 会话不会被强制关闭。" if record else
                   "先核对宿主机指纹，再用管理账号安装一把只允许进入指定容器的专用密钥。","muted")
        text.setWordWrap(True)
        box.addWidget(text)
        self.first,first=group(box)
        self.host=field("address","宿主机","IPv4 或主机名")
        self.port=field("port","SSH 端口","22","22",5)
        self.port.setMaximumWidth(82)
        self.admin=field("login","宿主机账号","有 Docker 权限的 SSH 用户")
        self.container=field("container","容器名称","完整 Docker 容器名")
        self.alias=field("alias","SSH 别名","例如  lab-dev")
        self.user=field("containerUser","容器用户","留空使用容器默认用户")
        self.directory=field("directory","工作目录","容器内的绝对路径","/")
        self.shell=QComboBox()
        self.shell.addItems(["/bin/sh","/bin/bash"])
        self.pick=QComboBox()
        self.kind=QComboBox()
        self.kind.addItems(["NPU","GPU"])
        self.kind.setCurrentText(kind)
        row(first,"设备页面",self.kind)
        self.pick.addItem("手动填写",{})
        entries=[]
        if server:
            entries=lines.read(server)[1]["hosts"]
        else:
            for name in lines.names():
                try:entries+=lines.read(name)[1]["hosts"]
                except (KeyError,OSError,ValueError,TypeError):pass
        for host in entries+lines.choices():
            desc=host.get("alias","")+"  ·  " if host.get("alias") else ""
            self.pick.addItem(desc+(host["user"]+"@" if host["user"] else "")+host["address"]+":"+str(host["port"]),host)
        self.pick.currentIndexChanged.connect(self.selected)
        row(first,"已有服务器",self.pick)
        row(first,"宿主机",self.host,self.port)
        row(first,"管理账号",self.admin)
        row(first,"容器名称",self.container)
        row(first,"SSH 别名",self.alias)
        row(first,"容器用户",self.user)
        row(first,"工作目录",self.directory)
        row(first,"登录 Shell",self.shell)
        if server and len(entries)==1:self.pick.setCurrentIndex(1)
        self.second,second=group(box)
        self.summary=label("")
        self.summary.setWordWrap(True)
        second.addWidget(self.summary)
        self.fingerprint=label("")
        self.fingerprint.setTextInteractionFlags(Qt.TextSelectableByMouse)
        second.addWidget(self.fingerprint)
        self.verified=QCheckBox("已通过可信渠道核对这台宿主机的 SSH 指纹")
        second.addWidget(self.verified)
        self.method=QComboBox()
        self.method.addItems(["宿主机密码","已有管理私钥"])
        row(second,"认证方式",self.method)
        self.path=field("path","管理私钥","选择本机密钥文件")
        self.keyRow,keys=group(second)
        row(keys,"管理私钥",self.path,button("选择文件","link",self.select_key))
        self.secret=field("password","本次登录凭据","仅本次使用，不保存")
        self.secret.setEchoMode(QLineEdit.Password)
        self.secret.setContextMenuPolicy(Qt.NoContextMenu)
        self.secret.setInputMethodHints(Qt.ImhHiddenText|Qt.ImhNoPredictiveText|Qt.ImhSensitiveData)
        self.secretTitle=row(second,"管理密码",self.secret)
        self.method.currentIndexChanged.connect(self.on_method)
        self.on_method(0)
        hint=label("只移除工作台新增的这一条授权，不改变其他密钥。" if record else
                   "安装将更新宿主机 authorized_keys 和本机 SSH config。禁用端口转发，容器停止或重建后需重新核对。管理账号原有的登录权限保持不变。","muted")
        hint.setWordWrap(True)
        second.addWidget(hint)
        self.second.hide()
        self.error=label("","error")
        self.error.setWordWrap(True)
        self.error.hide()
        box.addWidget(self.error)
        buttons=QHBoxLayout()
        buttons.addStretch()
        self.back=button("返回","",self.previous)
        self.back.hide()
        self.cancel=button("取消","",self.reject)
        self.go=button("核对主机","primary",self.submit)
        for b in (self.back,self.cancel,self.go):buttons.addWidget(b)
        box.addLayout(buttons)
        self.finishedStep.connect(self.done_step)
        if record:
            self.first.hide()
            self.error.setText("即将撤销  ssh "+record["alias"]+"  →  "+record["container"])
            self.error.show()
        self.adjustSize()

    def selected(self,index):
        h=self.pick.itemData(index) or {}
        self.host.setText(h.get("address",""))
        self.port.setText(str(h.get("port",22)))
        self.admin.setText(h.get("user",""))

    def on_method(self,index):
        self.keyRow.setVisible(bool(index))
        self.secretTitle.setText("密钥口令" if index else "管理密码")
        self.secret.clear()
        self.secret.setPlaceholderText("未加密时留空" if index else "仅本次使用，不保存")
        self.adjustSize()

    def select_key(self):
        path,_=QFileDialog.getOpenFileName(self,"选择现有的管理私钥",str(access.SSH))
        if path:self.path.setText(path)

    def previous(self):
        self.key=""
        self.secret.clear()
        self.second.hide()
        self.first.show()
        self.back.hide()
        self.error.hide()
        self.go.setText("核对主机")
        self.adjustSize()

    def values(self):
        if self.record:return self.record
        return dict(kind=self.kind.currentText(),host=self.host.text().strip(),port=lines.port(self.port.text()),admin=self.admin.text().strip(),
                    container=self.container.text().strip(),alias=self.alias.text().strip(),user=self.user.text().strip(),
                    directory=self.directory.text().strip(),shell=self.shell.currentText())

    def submit(self):
        if self.busy:return
        try:
            req=self.values()
            access.validate(req)
            auth=None
            if self.key:
                lines.require(self.verified.isChecked(),"请先核对宿主机指纹。")
                path=self.path.text().strip() if self.method.currentIndex() else ""
                if self.method.currentIndex():
                    lines.require(path and Path(path).is_file(),"请选择现有管理私钥。")
                else:
                    lines.require(self.secret.text(),"请输入宿主机密码。")
                auth=dict(path=path,secret=self.secret.text())
                self.secret.clear()
        except (ValueError,TypeError,OSError) as e:
            self.error.setText(str(e) if isinstance(e,lines.Problem) else "请检查主机和端口。")
            self.error.show()
            return
        self.busy=True
        self.error.hide()
        self.go.setText("处理中…" if auth else "正在核对…")
        for w in (self.first,self.second,self.back,self.go,self.cancel):w.setEnabled(False)
        threading.Thread(target=self.work,args=(req,auth,self.key),daemon=True).start()

    def work(self,req,auth,key):
        result=None
        error=""
        try:
            import asyncssh
            if auth is None:
                if not self.record:access.check_alias(req)
                result=asyncio.run(access.identify(req))
            else:
                result=asyncio.run(access.deploy(req,auth,key,bool(self.record)))
        except lines.Problem as e:
            error=str(e)
        except ImportError:
            error="需要在工作台的 Python 中安装 asyncssh。"
        except (TimeoutError,subprocess.TimeoutExpired):
            error="连接超时，请确认专线、SSH 地址和端口。"
        except Exception as e:
            error={"PermissionDenied":"宿主机认证失败，请核对管理账号和登录方式。",
                   "HostKeyNotVerifiable":"宿主机身份校验失败，已停止。",
                   "KeyImportError":"无法载入管理私钥，请检查格式或密钥口令。"}.get(type(e).__name__,
                   "操作失败，请检查宿主机连接、SSH 客户端和本机文件权限。")
        finally:
            if auth:auth.clear()
        self.finishedStep.emit(result,error)

    def done_step(self,result,error):
        self.busy=False
        for w in (self.first,self.second,self.back,self.go,self.cancel):w.setEnabled(True)
        if error:
            self.error.setText(error)
            self.error.show()
        elif isinstance(result,dict):
            self.key=result["key"]
            req=self.values()
            self.first.hide()
            self.second.show()
            self.back.setVisible(not self.record)
            self.summary.setText(f'{req["admin"]}@{req["host"]}:{req["port"]}   →   {req["container"]}\nssh {req["alias"]}')
            self.fingerprint.setText(("已匹配本机记录  " if result["known"] else "首次连接  ")+result["fingerprint"])
            self.verified.setChecked(result["known"])
            self.verified.setVisible(not result["known"])
            self.secret.setFocus()
        else:
            self.notice=result
            self.accept()
        self.go.setText(("确认撤销" if self.record else "安装并验证") if self.key else "核对主机")
        self.adjustSize()

    def reject(self):
        if not self.busy:super().reject()

    def closeEvent(self,event):
        if self.busy:event.ignore()
        else:super().closeEvent(event)


def open_access(parent,action,name):
    if action=="copy" and name.startswith("existing-"):
        import existing_ssh
        cmd=existing_ssh.copy_command(name)
        QApplication.clipboard().setText(cmd)
        return "已复制 "+cmd
    if action=="copy":
        item=access.records()[name]
        lines.require(item["state"]=="已验证","此入口尚未通过验证。")
        access.verify_config(item,access.SSH/"config")
        QApplication.clipboard().setText("ssh "+item["alias"])
        return "已复制 ssh "+item["alias"]
    lines.require(action in ("add","remove"),"操作无效。")
    if action=="add" and name in ("GPU","NPU"):
        dialog=Access(parent,kind=name)
    else:
        dialog=Access(parent,access.records()[name] if action=="remove" else None,name if action=="add" else "")
    try:
        dialog.exec()
        return dialog.notice
    finally:
        dialog.secret.clear()
        dialog.deleteLater()
