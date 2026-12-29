"""Native company login. No credentials or OTP are passed to the requesting AI."""
import json
import sys
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QDialog,QComboBox,QVBoxLayout,QHBoxLayout
from PySide6.QtNetwork import QLocalServer,QLocalSocket
from launch import PIPE
from connection_form import STYLE,label,button,configure
from network_panel import NetworkPanel
import company


class Login(QDialog):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Personal Workbench · 公司外网")
        self.setStyleSheet(STYLE)
        self.setMinimumWidth(450)
        box=QVBoxLayout(self)
        box.setContentsMargins(22,20,22,20)
        box.setSpacing(14)
        box.addWidget(label("选择已保存的公司外网"))
        self.profiles=QComboBox()
        self.profiles.setAccessibleName("公司外网账号")
        box.addWidget(self.profiles)
        self.info=label("密码由 Windows 凭据管理器保管，短信验证码在本机输入。","muted")
        self.info.setWordWrap(True)
        box.addWidget(self.info)
        row=QHBoxLayout()
        self.new=button("新增账号","link",lambda:self.edit(True))
        self.settings=button("设置","link",lambda:self.edit(False))
        self.connect=button("连接外网","primary",self.begin)
        row.addWidget(self.new)
        row.addWidget(self.settings)
        row.addStretch()
        row.addWidget(button("取消","",self.reject))
        row.addWidget(self.connect)
        box.addLayout(row)
        self.panel=NetworkPanel(self)
        self.panel.updated.connect(self.finish)
        self.reload()

    def reload(self):
        selected=self.profiles.currentData()
        self.profiles.clear()
        for name in company.names():
            try:
                cfg,meta=company.read(name)
            except (ValueError,KeyError,TypeError,OSError):
                continue
            self.profiles.addItem(f"{meta['label']}   ·   {cfg['gateway']}:{cfg['port']}",(name,meta["rev"]))
            if selected and selected[0]==name:self.profiles.setCurrentIndex(self.profiles.count()-1)
        self.settings.setEnabled(bool(self.profiles.count()))
        self.connect.setEnabled(bool(self.profiles.count()))

    def edit(self,new):
        if self.panel.lock.locked():return
        before=set(company.names())
        name,rev=("","") if new else self.profiles.currentData()
        msg=configure(self,"company",name,rev)
        self.reload()
        if new:
            added=set(company.names())-before
            for i in range(self.profiles.count()):
                if self.profiles.itemData(i)[0] in added:self.profiles.setCurrentIndex(i)
        if msg:self.info.setText(msg)

    def begin(self):
        if not self.profiles.currentData():return
        name,rev=self.profiles.currentData()
        if self.panel.request(f"officeConnect:{name}:{rev}"):
            for w in (self.profiles,self.new,self.settings,self.connect):w.setEnabled(False)
            self.info.setText("正在检查网关，请在本机完成授权和短信验证。")

    def finish(self,message):
        result=json.loads(message)
        if result.get("error"):
            self.info.setText(result["error"])
            self.profiles.setEnabled(True)
            self.new.setEnabled(True)
            self.reload()
        else:self.accept()

    def reject(self):
        if not self.panel.lock.locked():super().reject()


def main():
    app=QApplication([sys.argv[0]])
    server=QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    if not server.listen(PIPE+"-login"):
        client=QLocalSocket()
        client.connectToServer(PIPE+"-login")
        return 0 if client.waitForConnected(1000) else 1
    win=Login()
    def raise_dialog():
        while server.hasPendingConnections():server.nextPendingConnection().disconnectFromServer()
        target=app.activeModalWidget() or win
        target.raise_()
        target.activateWindow()
    server.newConnection.connect(raise_dialog)
    win.show()
    if not win.profiles.count() or sys.argv[1:]==["configure"]:
        win.edit(not win.profiles.count())
    return app.exec()


if __name__=="__main__":sys.exit(main())
