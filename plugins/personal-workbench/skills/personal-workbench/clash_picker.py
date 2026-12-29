"""Native optional FlClash selection. Never start a process or change proxy settings."""
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
)

from cli_tools import installed_paths, is_program

SKIP = "setup/v1/skipFlClash"


def valid(path):
    return is_program(path, ("flclash.exe",))


def candidates(saved):
    """Return local executable candidates without probing or launching them."""
    found = []
    def add(value):
        if valid(value):
            p = Path(value)
            if p not in found:
                found.append(p)
    add(saved)
    for path in installed_paths(("FlClash.exe",), ("FlClash", "FlClash/FlClash")):
        add(path)
    for path in (r"D:\FlClash\FlClash.exe", r"C:\FlClash\FlClash.exe",
                 Path.home()/"scoop/apps/flclash/current/FlClash.exe"):
        add(path)
    return found


def status(settings):
    saved = settings.value("FlClash", "")
    skipped = settings.value(SKIP,False,type=bool)
    paths = candidates(saved)
    return dict(selected=valid(saved) and not skipped, found=bool(paths), skipped=skipped)


class Picker(QDialog):
    """Confirm the selected executable. Cancelling is a read-only operation."""
    def __init__(self, parent, saved, allow_skip=False):
        super().__init__(parent)
        self.setWindowTitle("选择 FlClash 程序")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.setMinimumWidth(548)
        self.setStyleSheet("""
            QDialog {background:white}
            QWidget {font:10pt 'Microsoft YaHei UI'; color:#18304c}
            QLabel#title {font-size:15pt; font-weight:600}
            QLabel#note {font-size:9.5pt; color:#566c85}
            QLabel#error {color:#ac4d12}
            QPushButton {padding:9px 15px; border-radius:7px; border:none; background:#edf3fb}
            QPushButton:hover {background:#e1ebfa}
            QPushButton#save {background:#1764df; color:white; font-weight:600}
            QPushButton#save:hover {background:#1557c3}
            QPushButton#save:disabled {background:#dce6f3; color:#657891}
            QPushButton#skip {background:white; color:#175ac4; padding-left:1px}
            QComboBox {border:1px solid #cddbeb; background:#fff; border-radius:7px; padding:8px}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26,23,26,23)
        layout.setSpacing(14)
        def label(body,key):
            widget=QLabel(body)
            widget.setTextFormat(Qt.PlainText)
            widget.setObjectName(key)
            widget.setWordWrap(True)
            layout.addWidget(widget)
            return widget
        self.selected = ""
        self.skipped = False
        self.saved = saved
        label("选择 FlClash 程序","title")
        self.description=label("","note")
        line=QHBoxLayout()
        self.choice=QComboBox()
        self.choice.setAccessibleName("FlClash 程序路径")
        self.choice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.choice.setMinimumContentsLength(18)
        self.choice.setPlaceholderText("选择本机的 FlClash.exe")
        self.choice.setMinimumHeight(36)
        self.choice.currentIndexChanged.connect(self.check)
        line.addWidget(self.choice,1)
        self.browse_button=QPushButton("浏览…")
        self.browse_button.setAutoDefault(False)
        self.browse_button.clicked.connect(self.browse)
        line.addWidget(self.browse_button)
        layout.addLayout(line)
        self.warning=label("","error")
        self.warning.hide()
        label("只保存程序位置。不会启动 FlClash、修改节点或开启系统代理。","note")
        actions=QHBoxLayout()
        self.skip=QPushButton("这次跳过")
        self.skip.setObjectName("skip")
        self.skip.setVisible(allow_skip)
        self.skip.setAutoDefault(False)
        self.skip.clicked.connect(self.ignore)
        actions.addWidget(self.skip)
        actions.addStretch(1)
        self.cancel=QPushButton("取消")
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(self.reject)
        actions.addWidget(self.cancel)
        self.confirm=QPushButton("使用此程序")
        self.confirm.setObjectName("save")
        self.confirm.setDefault(True)
        self.confirm.clicked.connect(self.use)
        actions.addWidget(self.confirm)
        layout.addSpacing(4)
        layout.addLayout(actions)
        paths=candidates(saved)
        self.description.setText(
            "已找到 %d 个本机程序，请确认路径。也可以点「浏览」选择其他位置。"%len(paths)
            if paths else "未检测到 FlClash。已安装的话请点「浏览」选择程序。"+("没有安装可以跳过。" if allow_skip else "没有安装可以取消。"))
        for path in paths:self.choice.addItem(str(path),str(path))
        if paths:
            self.choice.setCurrentIndex(0)
        self.check()
        self.resize(570, self.sizeHint().height())

    def check(self):
        current=self.choice.currentData() or ""
        self.choice.setToolTip(current)
        self.confirm.setEnabled(valid(current))
        self.warning.hide()

    def ignore(self):
        self.skipped=True
        self.reject()

    def warn(self):
        self.warning.setText("请选择本机已有的 FlClash.exe 程序文件。")
        self.warning.show()

    def browse(self):
        current=self.choice.currentData()
        path,_=QFileDialog.getOpenFileName(self,"选择 FlClash.exe",
            str(Path(current).parent if current else Path.home()),"FlClash (FlClash.exe)")
        if not path:return
        if not valid(path):
            self.warn()
            return
        path=str(Path(path))
        index=self.choice.findData(path)
        if index<0:
            self.choice.addItem(path,path)
            index=self.choice.count()-1
        self.choice.setCurrentIndex(index)
        self.description.setText("确认下方路径后，点「使用此程序」保存。")
        self.check()

    def use(self):
        path=self.choice.currentData()
        if not valid(path):
            self.warn()
            return
        self.selected=path
        self.accept()


def pick(parent, settings, allow_skip=False):
    dialog=Picker(parent,settings.value("FlClash",""),allow_skip)
    try:
        if dialog.exec()==QDialog.Accepted and valid(dialog.selected):
            settings.setValue("FlClash",dialog.selected)
            settings.setValue(SKIP,False)
            settings.sync()
            return "clash"
        if allow_skip and dialog.skipped:
            settings.setValue(SKIP,True)
            settings.sync()
            return "skipped"
        return "cancel"
    finally:
        dialog.deleteLater()
