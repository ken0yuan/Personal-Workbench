"""Single native VPN editor. No login fields are sent to the web view."""
import re
import secrets
import threading

from PySide6.QtCore import Qt, Signal, QTimer
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMenu, QMessageBox, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

import lines
import login_settings

TYPES = {"company": "公司外网", "server": "服务器专线"}
STYLE = """
QDialog, QWidget#body, QScrollArea, QScrollArea>QWidget>QWidget { background:white }
QWidget { color:#162942; font:10pt "Microsoft YaHei UI" }
QLineEdit, QComboBox { border:1px solid #d3deec; border-radius:6px; padding:6px 9px;
    background:white; min-height:22px; selection-background-color:#1764df }
QLineEdit:focus, QComboBox:focus { border:1px solid #337df0 }
QPushButton { padding:7px 13px; border:none; border-radius:6px; background:#f2f5fa }
QPushButton:hover { background:#e8eef8 }
QPushButton:disabled { color:#8493a6 }
QPushButton#primary { color:white; background:#1764df; font-weight:600; padding:9px 20px }
QPushButton#primary:hover { background:#1358c4 }
QPushButton#tab { font-weight:600; padding:10px 14px; color:#60718b; background:#f2f5fa }
QPushButton#tab:checked { background:#eaf2ff; color:#135bca; border:1px solid #9cc1ff }
QPushButton#link { background:transparent; color:#1764df; padding:5px 3px }
QPushButton#link:hover { background:#edf4ff }
QLabel#muted { color:#63758d; font-size:9pt }
QLabel#error { color:#b84224; font-size:9pt }
QFrame#separator { background:#e2e9f2; max-height:1px }
"""


def label(text, style=""):
    widget = QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(style)
    widget.setText(text)
    return widget


def field(key, title, hint, value="", limit=256):
    widget = QLineEdit()
    widget.setObjectName(key)
    widget.setAccessibleName(title)
    widget.setMaxLength(limit)
    widget.setPlaceholderText(hint)
    widget.setText(value)
    widget.setMinimumWidth(45)
    return widget


def button(text, style="", callback=None):
    widget = QPushButton(text)
    widget.setAutoDefault(False)
    widget.setObjectName(style)
    if callback:
        widget.clicked.connect(callback)
    return widget


def row(layout, caption, *widgets):
    group = QHBoxLayout()
    title = label(caption)
    title.setFixedWidth(84)
    group.addWidget(title)
    group.setSpacing(10)
    for w in widgets:
        group.addWidget(w, 0 if isinstance(w, QPushButton) else 1)
    layout.addLayout(group)
    return title


def group(parent):
    panel = QWidget()
    box = QVBoxLayout(panel)
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(12)
    parent.addWidget(panel)
    return panel, box


class HostRow(QWidget):
    """An IP is sufficient. SSH details are optional local bookmarks."""
    def __init__(self, host, choices, remove):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        self.address = field("address", "服务器 IP", "例如 10.0.0.8", host.get("address", ""), 15)
        self.toggle = button("SSH 账号 ▾", "link")
        self.toggle.setCheckable(True)
        delete = button("移除", "link", lambda: remove(self))
        row(layout, "服务器 IP", self.address, self.toggle, delete)
        self.options, box = group(layout)
        self.options.hide()
        self.toggle.toggled.connect(self.expand)
        self.alias = field("sshAlias", "SSH 账号别名", "别名（选填）", host.get("alias", ""), 120)
        self.user = field("sshUser", "SSH 账号", "用户名（选填）", host.get("user", ""), 127)
        self.port = field("sshPort", "SSH 端口", "端口", str(host.get("port", 22)), 5)
        self.port.setMaximumWidth(82)
        self.pick = QComboBox()
        self.pick.setAccessibleName("本机 SSH 配置")
        self.pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.pick.addItem("手动填写", None)
        for item in choices:
            self.pick.addItem("{alias}  ·  {user}@{address}:{port}".format(**item), item)
            if (host.get("source") == item["alias"] and
                    all(host.get(k) == item[k] for k in ("address", "user", "port"))):
                self.pick.setCurrentIndex(self.pick.count()-1)
        if host.get("source") and self.pick.currentIndex() == 0:
            # Preserve the reference across unrelated edits if discovery is unavailable.
            self.pick.addItem(f"{host['source']}  ·  待核对", dict(host, alias=host["source"]))
            self.pick.setCurrentIndex(self.pick.count()-1)
        row(box, "本机配置", self.pick)
        row(box, "账号 / 端口", self.user, self.port, self.alias)
        self.pick.activated.connect(self.select)
        for edit in (self.address, self.user, self.port):
            edit.textEdited.connect(lambda: self.pick.setCurrentIndex(0))

    def expand(self, visible):
        self.options.setVisible(visible)
        self.toggle.setText("收起 ▴" if visible else "SSH 账号 ▾")

    def select(self, index):
        item = self.pick.itemData(index)
        if item:
            self.address.setText(item["address"])
            self.alias.setText(item["alias"])
            self.user.setText(item["user"])
            self.port.setText(str(item["port"]))

    def values(self):
        return dict(address=self.address.text().strip(), user=self.user.text().strip(),
                    alias=self.alias.text().strip(), port=self.port.text().strip() or "22",
                    source=(self.pick.currentData() or {}).get("alias", ""))


def endpoint(cfg):
    return f"{cfg['gateway']}:{cfg['port']}" if cfg else ""


def read_profile(kind, name):
    if kind == "company":
        import company
        return company.read(name)
    return lines.read(name)


def key_for(kind, cfg):
    if kind == "company":
        import company
        return company.vault_key(cfg)
    return login_settings.vpn_key(cfg)


def identity(cfg):
    return cfg["gateway"].lower(), int(cfg["port"]), cfg.get("pin", "").lower()


class ConnectionForm(QDialog):
    gateways = Signal(object)

    def __init__(self, parent, kind, name, rev):
        super().__init__(parent)
        lines.require(kind in TYPES, "连接类型无效，请刷新。")
        self.name, self.kind, self.rev = name, kind, rev
        self.cfg, meta = read_profile(kind, name) if name else ({}, {})
        lines.require(meta.get("rev", "") == rev, "配置已变更，请刷新后重新打开。")
        self.notice = ""
        self.needs_login = not name
        self.hosts = []
        self.choices = None
        self.reflow = QTimer(self)
        self.reflow.setSingleShot(True)
        self.reflow.timeout.connect(self.fit_content)
        self.setWindowTitle("编辑 VPN 连接" if name else "新增 VPN 连接")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(524)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        root.addWidget(self.scroll)
        body = QWidget()
        body.setObjectName("body")
        self.scroll.setWidget(body)
        box = QVBoxLayout(body)
        box.setAlignment(Qt.AlignTop)
        box.setSpacing(14)
        box.setContentsMargins(24, 21, 24, 15)
        tabs = QHBoxLayout()
        self.types = QButtonGroup(self)
        for key, title in TYPES.items():
            tab = button(title, "tab", lambda checked, k=key: self.switch(k))
            tab.setCheckable(True)
            tab.setChecked(kind == key)
            tab.setEnabled(not name or kind == key)
            tab.setAccessibleName(title)
            self.types.addButton(tab)
            tabs.addWidget(tab)
        box.addLayout(tabs)
        self.setup_hint = label("", "muted")
        self.setup_hint.setWordWrap(True)
        self.setup_hint.setVisible(not name)
        box.addWidget(self.setup_hint)
        self.alias = field("label", "连接别名", "", meta.get("label", ""), 36)
        row(box, "连接别名", self.alias)
        self.gateway = field("gateway", "VPN 网关", "域名或 IP，可带端口，默认 443", endpoint(self.cfg), 259)
        self.presets = button("选用已有", "link")
        self.gateways.connect(self.show_gateways)
        self.presets.clicked.connect(self.choose_gateway)
        row(box, "VPN 网关", self.gateway, self.presets)
        self.user = field("vpnUser", "VPN 账号", "请输入 VPN 账号" if not name else "不更换登录信息时留空")
        self.password = field("vpnPassword", "VPN 密码", "请输入 VPN 密码" if not name else "保留原密码时留空", limit=127)
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setContextMenuPolicy(Qt.NoContextMenu)
        self.password.setInputMethodHints(Qt.ImhHiddenText | Qt.ImhNoPredictiveText | Qt.ImhSensitiveData)
        row(box, "VPN 账号", self.user)
        row(box, "VPN 密码", self.password)
        self.servers, self.host_box = group(box)
        self.add = button("＋ 添加服务器", "link", lambda: self.add_host({}))
        self.host_box.addWidget(self.add, 0, Qt.AlignRight)
        self.advanced = button("高级设置 ▾", "link")
        self.advanced.setCheckable(True)
        box.addWidget(self.advanced, 0, Qt.AlignLeft)
        self.more, options = group(box)
        self.more.hide()
        self.advanced.toggled.connect(self.show_options)
        self.server_options, extra = group(options)
        ranges = [t for t in self.cfg.get("targets", []) if not t.endswith("/32")]
        self.ranges = field("ranges", "额外网段", "选填，多个网段用逗号分隔", ", ".join(ranges), 4096)
        self.nickname = field("vpnAlias", "VPN 账号别名", "选填，仅用于工作台显示", meta.get("vpnAlias", ""), 120)
        row(extra, "额外网段", self.ranges)
        row(extra, "账号别名", self.nickname)
        self.approved_pin = self.cfg.get("pin","")
        self.approved_endpoint = identity(self.cfg)[:2] if self.cfg else None
        self.review = button("检查网关证书","link",self.review_gateway)
        self.gateway.textEdited.connect(self.gateway_edited)
        options.addWidget(self.review,0,Qt.AlignLeft)
        note = label("登录信息保存在 Windows 凭据管理器。连接时按提示输入短信验证码。", "muted")
        note.setWordWrap(True)
        box.addWidget(note)
        self.error = label("", "error")
        self.error.setWordWrap(True)
        self.error.hide()
        footer = QWidget()
        actions = QHBoxLayout(footer)
        actions.setContentsMargins(24, 13, 24, 16)
        self.clear = button("清除登录", "link", self.forget)
        self.clear.setVisible(bool(name))
        actions.addWidget(self.clear)
        actions.addStretch()
        actions.addWidget(button("取消", "", self.reject))
        self.submit = button("保存连接", "primary", self.save)
        self.submit.setDefault(True)
        actions.addWidget(self.submit)
        rule = QFrame()
        rule.setObjectName("separator")
        rule.setFixedHeight(1)
        root.addWidget(rule)
        root.addWidget(self.error)
        self.error.setContentsMargins(24, 7, 24, 0)
        root.addWidget(footer)
        for item in meta.get("hosts", []):
            self.add_host(item)
        self.switch(kind)
        self.alias.setFocus()

    def resize_form(self):
        # Newly inserted rows are polished by Qt on the next event loop pass.
        self.reflow.start(0)

    def fit_content(self):
        if not self.isVisible():
            return
        height = self.scroll.widget().sizeHint().height() + 74
        if self.error.isVisible():
            height += max(30, self.error.heightForWidth(480))
        limit = self.screen().availableGeometry().height() - 78
        self.resize(max(560, self.width()), min(height, limit))
        if self.parentWidget():
            mid = self.parentWidget().mapToGlobal(self.parentWidget().rect().center())
            bounds = self.screen().availableGeometry()
            self.move(max(bounds.left(), min(mid.x()-self.width()//2, bounds.right()-self.width())),
                      max(bounds.top()+35, min(mid.y()-self.height()//2, bounds.bottom()-self.height())))

    def showEvent(self, event):
        super().showEvent(event)
        self.fit_content()
        self.resize_form()

    def show_options(self, checked):
        self.more.setVisible(checked)
        self.advanced.setText("收起高级设置 ▴" if checked else "高级设置 ▾")
        self.resize_form()

    def switch(self, kind):
        if self.kind != kind:
            self.alias.clear()
            self.password.clear()
            self.user.clear()
            self.gateway.clear()
            self.approved_pin = ""
            self.approved_endpoint = None
            self.error.hide()
        self.kind = kind
        server = kind == "server"
        self.setup_hint.setText("填专线的 VPN 网关，再填要访问的服务器内网 IP。SSH 账号可稍后添加。"
                                if server else "使用公司提供的网关地址。旧版有记录时，点「选用已有」可带入地址和端口。")
        self.alias.setPlaceholderText("例如 A2 研发环境" if server else "例如 公司办公网")
        self.presets.setVisible(not server)
        self.server_options.setVisible(server)
        self.servers.setVisible(server)
        if server and not self.hosts:
            self.add_host({})
        self.resize_form()

    def add_host(self, host):
        if self.choices is None:
            self.choices = lines.choices()
        entry = HostRow(host, self.choices, self.remove_host)
        self.host_box.insertWidget(len(self.hosts), entry)
        self.hosts.append(entry)
        self.add.setEnabled(len(self.hosts) < 128)
        entry.toggle.toggled.connect(self.resize_form)
        if self.isVisible():
            self.resize_form()
            entry.address.setFocus()

    def remove_host(self, entry):
        self.hosts.remove(entry)
        self.host_box.removeWidget(entry)
        entry.hide()
        entry.deleteLater()
        self.add.setEnabled(True)
        self.resize_form()

    def review_gateway(self):
        from certificate_review import Verification
        try:
            host,port=lines.gateway(self.gateway.text())
        except ValueError:
            self.warn("请先选用已有网关或填写正确的网关地址。")
            return
        pin=self.approved_pin if (host.lower(),port)==self.approved_endpoint else ""
        dialog=Verification(self,f"{host}:{port}",pin)
        if dialog.exec() and dialog.verified is not None:
            self.approved_pin=dialog.verified
            self.approved_endpoint=(host.lower(),port)
            self.review.setText("已核对")
            self.error.hide()
        dialog.deleteLater()

    def choose_gateway(self):
        # Read published gateways only when requested.
        self.presets.setEnabled(False)
        self.presets.setText("读取中…")
        self.error.hide()
        threading.Thread(target=self.load_gateways, daemon=True).start()

    def gateway_edited(self):
        self.review.setText("检查网关证书")
        if self.name and self.approved_pin:
            self.warn("更换网关后会重新验证证书，并要求重新填写账号密码。")
        self.password.clear()

    def load_gateways(self):
        try:
            import company
            rows = company.presets()
        except Exception:
            rows = []
        try:
            self.gateways.emit(rows)
        except RuntimeError:
            pass  # Closed during discovery.

    def show_gateways(self, rows):
        self.presets.setEnabled(True)
        self.presets.setText("选用已有")
        if not self.isVisible() or self.kind != "company":
            return
        if not rows:
            self.warn("没有找到可用网关，请手动填写。")
            return
        menu = QMenu(self)
        for item in rows:
            title = (item["label"]+"   ·   "+item["gateway"]).replace("&", "&&")
            action = menu.addAction(title)
            action.triggered.connect(lambda checked, selected=item: self.use_gateway(selected))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.presets.mapToGlobal(self.presets.rect().bottomLeft()))

    def use_gateway(self, item):
        if self.gateway.text().strip() != item["gateway"]:
            self.gateway_edited()
        self.gateway.setText(item["gateway"])
        if not self.alias.text().strip():
            self.alias.setText(item["label"])
        self.user.setFocus()

    def warn(self, message):
        self.error.setText(message)
        self.error.show()
        self.resize_form()

    def forget(self):
        if QMessageBox.question(self, "清除登录", "清除这条连接已保存的 VPN 登录信息？下次连接需重新输入。",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            cfg, meta = read_profile(self.kind, self.name)
            lines.require(meta["rev"] == self.rev, "连接已变更，请重新打开设置。")
            login_settings.forget(key_for(self.kind, cfg))
        except Exception:
            self.warn("无法清除登录，请刷新并检查 Windows 凭据管理器。")
            return
        self.notice = "已清除这条连接的登录信息。"
        self.accept()

    def values(self):
        host, port = lines.gateway(self.gateway.text())
        pin = self.approved_pin if (host.lower(),port)==self.approved_endpoint else ""
        expected = (host.lower(), port, pin)
        user = self.user.text().strip()
        password = self.password.text()
        if self.needs_login or user or password or expected != identity(self.cfg):
            lines.require(user and password and "\0" not in user+password, "请同时填写 VPN 账号和密码。更换网关或证书需重新填写。")
            lines.require(len(user.encode()) <= 256 and len(password.encode()) < 128, "VPN 账号或密码过长。")
        nickname = lines.account_alias(self.alias.text()) or host[:36]
        form = dict(name=self.name, rev=self.rev, label=nickname, gateway=f"{host}:{port}", pin=pin)
        if self.kind == "company":
            # Preserve the stored legacy value without changing Windows DNS.
            form.update(dns=self.cfg.get("dns",[]) if self.approved_endpoint==(host.lower(),port) else [])
        else:
            form["name"] = self.name or "srv-"+secrets.token_hex(5)
            values = [entry.values() for entry in self.hosts]
            hosts = [h for h in values if h["address"] or h["user"] or h["alias"] or h["port"] != "22"]
            form.update(hosts=hosts, targets=self.ranges.text(), vpnAlias=self.nickname.text())
        return form, expected

    def persist(self):
        form, expected = self.values()
        if self.kind == "company":
            import company
            name = company.save(form)
        else:
            lines.save(form)
            name = form["name"]
        cfg, meta = read_profile(self.kind, name)
        lines.require(identity(cfg) == expected and (not self.cfg or cfg["id"] == self.cfg["id"]),
                      "保存时网关信息已变更，未写入登录信息。请重新打开。")
        self.name, self.rev, self.cfg = name, meta["rev"], cfg
        if self.user.text().strip():
            # If the vault is unavailable, retry this same profile instead of making duplicates.
            self.needs_login = True
            for tab in self.types.buttons():
                tab.setEnabled(tab.isChecked())
            try:
                login_settings.store(key_for(self.kind, cfg), self.user.text().strip(), self.password.text())
            except Exception as exc:
                raise lines.Problem("连接已保存，登录信息未保存。请检查 pywin32 和 Windows 凭据管理器后重试。") from exc
            self.needs_login = False
        self.notice = form["label"]+" 已保存。"

    def save(self):
        self.error.hide()
        try:
            self.persist()
        except lines.Problem as exc:
            if "SSH" in str(exc):
                for host in self.hosts:
                    host.toggle.setChecked(True)
            self.warn(str(exc))
        except (ValueError, TypeError, KeyError):
            self.warn("请检查网关、端口和地址格式。")
        except OSError:
            self.warn("无法写入连接配置，请检查本机目录权限。")
        else:
            self.accept()


def configure(parent, kind, name="", rev=""):
    """Called on the Qt GUI thread. The caller refreshes the list on return."""
    try:
        dialog = ConnectionForm(parent, kind, name, rev)
    except lines.Problem as exc:
        return str(exc)
    except (OSError, ValueError, KeyError, TypeError, ImportError):
        return "无法打开连接设置，请刷新后重试。"
    try:
        dialog.exec()
        return dialog.notice
    finally:
        dialog.password.clear()
        dialog.user.clear()
        dialog.deleteLater()
