"""Independent company certificate verification, without credentials or routes."""
import hashlib
import hmac
from pathlib import Path
import re
import ssl
import subprocess
import threading
from PySide6.QtCore import Qt,Signal
from PySide6.QtNetwork import QSsl,QSslCertificate
from PySide6.QtWidgets import (QDialog,QLabel,QPushButton,QVBoxLayout,
                               QHBoxLayout,QFileDialog)
import lines
import company


def file_digest(path):
    path=Path(path)
    lines.require(path.suffix.lower() in (".cer",".crt",".pem",".der") and
                  path.stat().st_size<=256*1024,"请选择已核实的单张网关公开证书。")
    raw=path.read_bytes()
    lines.require(b"PRIVATE KEY" not in raw,"不接受私钥，请只选择公开证书。")
    if b"-----BEGIN" in raw:
        lines.require(raw.count(b"-----BEGIN")==1,"请选择单张网关证书，不能使用证书包。")
        raw=ssl.PEM_cert_to_DER_cert(raw.decode("ascii").strip())
    certs=QSslCertificate.fromData(raw,QSsl.Der)
    lines.require(len(certs)==1 and bytes(certs[0].toDer())==raw,"请选择单张有效的 X.509 公开证书。")
    return hashlib.sha256(raw).hexdigest()


def check(endpoint,pin):
    args=[str(company.ENGINE),"review",endpoint]
    if pin:
        lines.require(re.fullmatch(r"[0-9a-f]{64}",pin),"保存的网关证书信息无效。")
        args.append(pin)
    p=subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,encoding="utf8",errors="replace",
                     timeout=32,creationflags=subprocess.CREATE_NO_WINDOW,cwd=company.ENGINE.parent)
    reply=p.stdout.strip()
    if p.returncode==30 and not pin and re.fullmatch("[0-9a-f]{64}",reply):
        return "unknown",reply
    if p.returncode==0 and reply in ("Legacy","V1"):
        return "ok",reply
    return "error",(p.stderr.strip() or "没有收到有效的网关响应。")[:420]


class Verification(QDialog):
    completed=Signal(str,str)

    def __init__(self,parent,endpoint,old,*,observed="",probe=False):
        super().__init__(parent)
        from connection_form import STYLE
        self.setStyleSheet(STYLE)
        self.setWindowTitle("VPN · 检查网关证书")
        self.setMinimumWidth(535)
        self.endpoint=endpoint
        self.resuming=bool(observed)
        self.probe=probe
        self.observed=""
        self.verified=None
        self.attempt=""
        box=QVBoxLayout(self)
        box.setContentsMargins(22,18,22,18)
        box.setSpacing(14)
        def line(text):
            l=QLabel()
            l.setTextFormat(Qt.PlainText)
            l.setText(text)
            l.setWordWrap(True)
            box.addWidget(l)
            return l
        line(endpoint).setStyleSheet("font-weight:600; font-size:12pt")
        self.notice=line("正在检查网关证书和协议，未发送账号密码。")
        self.help=line("仅当系统无法验证网关时，才需要从可信来源导入公开证书文件。保存后会自动核对。")
        self.open=QPushButton("导入公开证书")
        self.open.setAutoDefault(False)
        self.open.clicked.connect(self.choose)
        self.ok=QPushButton("完成")
        self.ok.setObjectName("primary")
        self.ok.clicked.connect(self.accept)
        self.ok.hide()
        self.cancel=QPushButton("取消")
        self.cancel.clicked.connect(self.reject)
        row=QHBoxLayout()
        row.addWidget(self.open)
        row.addStretch()
        row.addWidget(self.cancel)
        row.addWidget(self.ok)
        box.addLayout(row)
        self.completed.connect(self.finish)
        if observed:
            lines.require(not old and re.fullmatch("[0-9a-f]{64}",observed),"网关返回的证书信息无效。")
            self.finish("unknown",observed)
        else:
            self.begin(old)

    def choose(self):
        path,_=QFileDialog.getOpenFileName(self,"选择已核实的网关公开证书","","公开证书 (*.cer *.crt *.pem *.der)")
        if not path:
            return
        try:
            pin=file_digest(path)
            if self.observed and not hmac.compare_digest(pin,self.observed):
                self.notice.setText("证书与当前网关不一致，已停止。请核对网关地址和证书来源。")
                return
            self.notice.setText("正在重新验证网关证书和协议…")
            self.begin(pin)
        except (ValueError,OSError):
            self.notice.setText("无法读取公开证书。请提供单张网关证书，不要提供私钥。")

    def begin(self,pin):
        self.attempt=pin
        for widget in (self.open,self.ok):
            widget.setEnabled(False)
        def task():
            try:
                result=check(self.endpoint,pin)
            except (ValueError,OSError,subprocess.TimeoutExpired):
                result=("error","无法检查网关，请确认网关地址和网络连接。")
            try:
                self.completed.emit(*result)
            except RuntimeError:
                pass
        threading.Thread(target=task,daemon=True).start()

    def finish(self,state,msg):
        for widget in (self.open,self.ok):
            widget.setEnabled(True)
        if state=="unknown":
            self.observed=msg
            self.notice.setText("Windows 无法确认网关证书的签发机构。尚未发送账号或密码。")
        elif state=="ok":
            self.verified=self.attempt
            if self.probe:
                follow="本次检查没有登录。若要保存证书，请在下一步重新填写 VPN 账号密码。"
                self.cancel.setText("仅检查，不保存")
                self.cancel.setDefault(True)
                self.ok.setText("保存到此线路…")
            elif self.resuming:
                follow="请在下一步为此证书重新保存 VPN 登录信息。"
                self.ok.setText("下一步")
            else:
                follow="请返回表单保存设置。"
                self.ok.setText("返回表单")
            self.notice.setText("证书和 "+msg+" 协议验证通过。"+follow)
            self.ok.show()
            self.open.hide()
            self.help.hide()
        else:
            self.notice.setText(msg)
        self.adjustSize()

def review_action(parent,action,observed):
    """Resume the same action only after a checked pin and a fresh local login."""
    from connection_form import ConnectionForm, endpoint
    op,name,rev=action.split(":")
    cfg,meta=company.read(name)
    lines.require(op in ("officeConnect","officeProbe") and not cfg["pin"] and
                  meta["rev"]==rev and not lines.event(cfg,"live"),"线路状态已变化，请刷新后重试。")
    dialog=Verification(parent,endpoint(cfg),"",observed=observed,probe=op=="officeProbe")
    try:
        if dialog.exec()!=QDialog.Accepted:
            if dialog.probe and dialog.verified==observed:
                return None,"本次网关证书与协议核对通过。未保存设置，未登录。"
            return None,None
        pin=dialog.verified
        lines.require(pin and hmac.compare_digest(pin,observed),"未完成证书核对，未提交登录。")
    finally:
        dialog.deleteLater()
    # Re-read the revision after the modal and lock the identity shown to the user.
    form=ConnectionForm(parent,"company",name,rev)
    try:
        form.setWindowTitle("公司外网 · 为已核对的网关保存登录")
        form.gateway.setReadOnly(True)
        form.presets.hide()
        form.review.setText("已核对")
        form.review.setEnabled(False)
        form.approved_pin=pin
        form.approved_endpoint=(cfg["gateway"].lower(),cfg["port"])
        form.clear.hide()
        form.needs_login=True
        form.user.setPlaceholderText("请重新输入 VPN 账号")
        form.password.setPlaceholderText("请重新输入 VPN 密码")
        form.submit.setText("保存并连接" if op=="officeConnect" else "保存并检查网关")
        form.user.setFocus()
        if form.exec()!=QDialog.Accepted:
            return None,None
        lines.require(form.cfg["pin"]==pin and endpoint(form.cfg)==endpoint(cfg) and
                      form.cfg["id"]==cfg["id"],"线路已更改，请重新检查。")
        return f"{op}:{name}:{form.rev}",None
    finally:
        form.password.clear()
        form.user.clear()
        form.deleteLater()
