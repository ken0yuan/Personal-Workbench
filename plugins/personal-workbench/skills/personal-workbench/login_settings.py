"""Native, user-initiated Windows credential settings, isolated from WebChannel."""
import hashlib
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
                               QLabel, QLineEdit, QPushButton, QMessageBox)
import lines


def vpn_key(cfg):
    scope = "\n".join([cfg["gateway"].lower(),str(cfg["port"]),cfg["pin"].lower(),cfg["id"]])
    return "UniVPN Desktop 2/"+cfg["name"]+"/"+hashlib.sha256(scope.encode()).hexdigest()


def store(target, user, password):
    import win32cred
    lines.require(user and password and "\0" not in user+password,"请输入账号和密码。")
    lines.require(len(user.encode())<=256 and len(password.encode())<128,"账号或密码过长。")
    win32cred.CredWrite(dict(Type=win32cred.CRED_TYPE_GENERIC,TargetName=target,
                            UserName=user,CredentialBlob=password,
                            Persist=win32cred.CRED_PERSIST_LOCAL_MACHINE))


def forget(target):
    import win32cred, pywintypes
    try:
        win32cred.CredDelete(target,win32cred.CRED_TYPE_GENERIC)
    except pywintypes.error as exc:
        if exc.winerror!=1168:
            raise


def settings(parent, name, rev):
    cfg,meta = lines.read(name)
    lines.require(rev==meta["rev"],"配置已变化，请刷新。")
    target = vpn_key(cfg)
    dlg=QDialog(parent)
    dlg.setWindowTitle("Personal Workbench  ·  VPN 登录设置")
    dlg.setMinimumWidth(455)
    dlg.setStyleSheet("""
        QDialog{background:white} QWidget{font:10pt 'Microsoft YaHei UI';color:#162942}
        QLineEdit{border:1px solid #cbd8e6;padding:7px;border-radius:6px}
        QLineEdit:focus{border:1px solid #1764df}
        QPushButton{padding:7px 13px;background:#f1f5fb;border-radius:6px}
        QPushButton#saveLogin{background:#1764df;color:white}
        QLabel#hint{color:#627389;font-size:9pt}
    """)
    box=QVBoxLayout(dlg)
    box.setContentsMargins(24,22,24,22)
    box.setSpacing(18)
    title=QLabel()
    title.setTextFormat(Qt.PlainText)
    title.setText(f"{meta['label']}  ·  {cfg['gateway']}:{cfg['port']}")
    title.setWordWrap(True)
    box.addWidget(title)
    form=QFormLayout()
    form.setSpacing(12)
    alias=QLineEdit(meta["vpnAlias"])
    alias.setMaxLength(120)
    alias.setPlaceholderText("选填，如 研发网账号")
    account=QLineEdit()
    password=QLineEdit()
    password.setEchoMode(QLineEdit.Password)
    password.setContextMenuPolicy(Qt.NoContextMenu)
    account.setPlaceholderText("请输入这条专线的 VPN 账号")
    password.setPlaceholderText("填写 VPN 密码")
    form.addRow("账号别名",alias)
    form.addRow("VPN 账号",account)
    form.addRow("VPN 密码",password)
    box.addLayout(form)
    hint=QLabel("账号和密码将保存到 Windows 凭据管理器。仅改别名时两项留空。\n下次连接时，按网关提示输入短信验证码。")
    hint.setObjectName("hint")
    hint.setWordWrap(True)
    box.addWidget(hint)
    buttons=QHBoxLayout()
    clear=QPushButton("清除已存登录")
    cancel=QPushButton("取消")
    ok=QPushButton("保存登录")
    ok.setObjectName("saveLogin")
    ok.setDefault(True)
    clear.setAutoDefault(False)
    cancel.setAutoDefault(False)
    buttons.addWidget(clear)
    buttons.addStretch()
    buttons.addWidget(cancel)
    buttons.addWidget(ok)
    box.addLayout(buttons)

    def apply(remove):
        try:
            if remove and QMessageBox.question(dlg,"清除登录","清除本机这条专线的 VPN 登录信息？下次连接需要重新输入。",
                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                return
            current,local=lines.read(name)
            lines.require(vpn_key(current)==target and rev==local["rev"],"专线已修改，请重新打开。")
            nickname=lines.account_alias(alias.text())
            if remove:
                forget(target)
            elif not account.text() and not password.text() and nickname!=local["vpnAlias"]:
                lines.set_alias(name,rev,nickname)
                dlg.done(3)
                return
            else:
                store(target,account.text().strip(),password.text())
            if nickname!=local["vpnAlias"] and not remove:
                lines.set_alias(name,rev,nickname)
            dlg.done(2 if remove else 1)
        except lines.Problem as exc:
            hint.setText(str(exc))
        except ImportError:
            hint.setText("需要安装 pywin32 才能管理 Windows 凭据。")
        except Exception:
            hint.setText("无法更新 Windows 凭据，请检查本机账号权限。")

    ok.clicked.connect(lambda:apply(False))
    clear.clicked.connect(lambda:apply(True))
    cancel.clicked.connect(dlg.reject)
    try:
        return {1:"VPN 登录已保存，下次连接时按提示输入验证码。",2:"此专线的 VPN 登录信息已清除。",3:"VPN 账号别名已更新。"}.get(dlg.exec(),"")
    finally:
        password.clear()
        dlg.deleteLater()
