"""Windows WebView2 host with a local document and a small typed message API."""
import ctypes as C
import json
import os
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Slot, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QWidget, QMessageBox, QApplication

ROOT = Path(__file__).resolve().parent
ADAPTER = ROOT/'PersonalWorkbench.View.dll'
PROFILE = Path(os.environ['LOCALAPPDATA'])/'GitPulse'/'WebView2'
CALLBACK = C.WINFUNCTYPE(None, C.c_int, C.c_wchar_p)
VOID, TEXT, INT = C.c_void_p, C.c_wchar_p, C.c_int

# Every callable and its argument types are enumerated. Never dispatch by
# arbitrary user-supplied attribute names, or expose widget and credential APIs.
SIGNATURES = {
    'bridge': {'start':'', 'switchSite':'s', 'refresh':'s', 'choose':'s', 'login':'s',
               'visit':'s', 'analyze':'sssssbs', 'stopSummary':''},
    'networkPanel': {'hostSetup':'ss', 'forgetGpu':'s', 'hardware':'ss', 'monitor':'ss',
                     'connectionForm':'sss', 'containerAccess':'ss', 'chooseClash':'',
                     'copyNetworkGuide':'', 'request':'s'},
    'setupGuide': {'start':'', 'go':'i', 'leave':'s', 'download':'s',
                   'cancelDownload':'s', 'official':'s', 'configure':'s'}
}
EVENTS = {'bridge':('update','summary'), 'networkPanel':('updated','hardwareUpdate'),
          'setupGuide':('changed',)}
TYPES = {'s':str,'i':int,'b':bool}

def decode(message):
    if not isinstance(message, str) or len(message)>65536: return
    try:
        data=json.loads(message)
    except (ValueError, RecursionError):return
    if not isinstance(data,list) or len(data)!=4:return
    request,group,method,args=data
    if type(request) is not int or not 0<=request<2**53:return
    if type(group) is not str or type(method) is not str or type(args) is not list:return
    fmt=SIGNATURES.get(group,{}).get(method)
    if fmt is None or len(args)!=len(fmt):return
    for t,value in zip(fmt,args):
        if type(value) is not TYPES[t]:return
        if t=='s' and ('\0' in value or len(value)>12288):return
        if t=='i' and not 0<=value<4:return
    if group=='bridge':
        if method in ('switchSite','refresh','choose','login') and args[0] not in ('GitCode','GitHub'):return
        if method=='analyze' and (args[1] not in ('pr','issue','assigned','review','inbox') or
            args[3] not in ('GitCode','GitHub') or args[4] not in ('Codex','Claude Code') or len(args[6])>3000):return
    if group=='networkPanel':
        if method=='connectionForm' and args[0] not in ('server','company'):return
        if method=='hostSetup' and args[0] not in ('GPU','NPU'):return
        if method=='request' and args[0].split(':',1)[0] not in (
            'refresh','test','clash','enable','disable','connect','repair','probe','stop','recheck',
            'officeConnect','officeProbe','officeStop'):return
    return data

def load_adapter():
    dll=C.WinDLL(str(ADAPTER))
    dll.gp_open.argtypes=[VOID,TEXT,TEXT,CALLBACK,C.POINTER(VOID)]
    dll.gp_open.restype=INT
    dll.gp_resize.argtypes=[VOID,INT]
    dll.gp_focus.argtypes=[VOID]
    dll.gp_send.argtypes=[VOID,TEXT]
    dll.gp_send.restype=INT
    dll.gp_close.argtypes=[VOID]
    for fn in (dll.gp_close,dll.gp_resize,dll.gp_focus):fn.restype=None
    return dll

class WebView(QWidget):
    incoming=Signal(int,str)
    ready=Signal()
    def __init__(self,desk):
        super().__init__(desk)
        self.handle=VOID()
        self.dll=None
        self.opened=False
        self.closed=False
        self.initialized=False
        self.setAttribute(Qt.WA_NativeWindow)
        self.setFocusPolicy(Qt.StrongFocus)
        self.objects={'bridge':desk.backend, 'setupGuide':desk.guide, 'networkPanel':desk.network}
        for group,names in EVENTS.items():
            for name in names:
                getattr(self.objects[group],name).connect(
                    lambda text,g=group,n=name:self.send([g,n,text]))
        self.callback=CALLBACK(self.incoming.emit)
        # Leave the COM event handler before showing any native dialog.
        self.incoming.connect(self.receive,Qt.QueuedConnection)
        self.timeout=QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.timeout.connect(lambda:self.error('timeout'))
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        QTimer.singleShot(0,self,self.open_view)

    def open_view(self):
        if self.closed:return
        try:
            PROFILE.mkdir(parents=True,exist_ok=True)
            self.dll=load_adapter()
            result=C.windll.ole32.CoInitializeEx(None,2)
            if result<0:return self.error('%08X'%(result & 0xffffffff))
            self.initialized=True
            result=self.dll.gp_open(int(self.winId()),str(ROOT/'ui'),str(PROFILE),self.callback,C.byref(self.handle))
            if result<0:return self.error('%08X'%(result & 0xffffffff))
            self.layout_view()
            self.timeout.start(20000)
        except OSError:
            self.error('load')

    def error(self,reason):
        if self.closed:return
        self.shutdown()
        self.window().startup_failed=True
        if reason in ('80070002','80040154','8007007E'):
            result=QMessageBox.question(self,'需要 Microsoft Edge WebView2',
                '本机未找到可用的 WebView2 运行时。安装后重新调用 Personal Workbench 即可。现在打开微软官方下载页吗？')
            if result==QMessageBox.Yes:
                QDesktopServices.openUrl(QUrl('https://developer.microsoft.com/microsoft-edge/webview2/#download'))
        else:
            QMessageBox.warning(self,'Personal Workbench','工作台页面加载失败（'+reason+'）。请检查安装目录是否完整，并确认系统 WebView2 可用。')
        self.window().close()

    @Slot(int,str)
    def receive(self,code,text):
        if self.closed:return
        if code:return self.error(text)
        if text=='ready':
            if not self.opened:
                self.opened=True
                self.timeout.stop()
                self.ready.emit()
            return
        decoded=decode(text)
        if not decoded:return
        request,group,method,args=decoded
        try:
            answer=getattr(self.objects[group],method)(*args)
        except Exception:
            answer='操作未完成，请重新打开工作台。'
            if group=='networkPanel' and method=='request':answer=False
            if group=='networkPanel' and method=='hostSetup':answer=json.dumps(dict(error=answer))
            if group=='setupGuide' and method in ('go','leave','start'):answer=self.objects[group].encode()
        if request:self.send([request,answer])

    def send(self,message):
        if self.handle and not self.closed:
            self.dll.gp_send(self.handle,json.dumps(message,separators=(',',':')))

    def shutdown(self):
        if self.closed:return
        self.closed=True
        self.timeout.stop()
        if self.handle:
            self.dll.gp_close(self.handle)
            self.handle=VOID()
        if self.initialized:
            C.windll.ole32.CoUninitialize()
            self.initialized=False

    def layout_view(self):
        if self.handle:self.dll.gp_resize(self.handle,self.isVisible() and not self.window().isMinimized())
    def showEvent(self,event):
        super().showEvent(event)
        self.layout_view()
    def hideEvent(self,event):
        super().hideEvent(event)
        if self.handle:self.dll.gp_resize(self.handle,0)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.layout_view()
    def focusInEvent(self,event):
        super().focusInEvent(event)
        if self.handle and self.opened:self.dll.gp_focus(self.handle)
