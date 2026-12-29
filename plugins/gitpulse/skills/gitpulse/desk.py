import sys,json,threading,subprocess,time,os
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS","--disable-gpu")
os.environ.setdefault("QT_QUICK_BACKEND","software")
from pathlib import Path
from PySide6.QtCore import QObject, Signal, Slot, QTimer, QUrl, QSettings, Qt
from PySide6.QtWidgets import QApplication,QFileDialog,QMainWindow,QSystemTrayIcon,QMenu,QMessageBox
from PySide6.QtGui import QDesktopServices,QIcon
from PySide6.QtWebEngineCore import QWebEnginePage,QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtNetwork import QLocalServer
import sources, digest
from launch import PIPE,focus
from network_panel import NetworkPanel

BASE=Path(__file__).resolve().parent
LABELS={'inbox':'通知','review':'待评审','assigned':'指派','pr':'PR','issue':'Issue','user':'账号'}

class Page(QWebEnginePage):
    def acceptNavigationRequest(self,url,typ,main):
        return url==QUrl.fromLocalFile(str(BASE/'index.html'))

class Backend(QObject):
    update=Signal(str)
    event=Signal(object)
    summary=Signal(str)
    progress=Signal(object)
    def __init__(self,ui):
        super().__init__(ui)
        self.ui=ui
        self.settings=QSettings('GitPulse','Desk')
        self.active=self.settings.value('activePlatform','GitHub')
        if self.active not in sources.PLATFORMS:self.active='GitHub'
        self.paths={p:self.settings.value(p,path) for p,path in sources.detect().items()}
        self.info={p:{} for p in self.paths}
        self.cache={}
        self.gen={p:0 for p in self.paths}
        self.busy=set()
        self.last={}
        self.seen={}
        self.job=None
        self.answers={}
        self.progress.connect(self.deliver)
        QApplication.instance().aboutToQuit.connect(self.stopSummary)
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.sync)
        self.event.connect(self.result)
    @Slot()
    def start(self):
        self.timer.start(5000)
        self.sync()
        self.publish()
    @Slot()
    def sync(self):
        for p,path in self.paths.items():
            if p in self.busy: continue
            now=time.monotonic()
            sections=[k for k in LABELS if now-self.last.get((p,k),-10000)>=(60 if k=='inbox' else 180)]
            if not sections:continue
            self.busy.add(p)
            threading.Thread(target=self.worker,args=(p,path,self.gen[p],sections),daemon=True).start()
            self.publish()
    def worker(self,p,path,gen,sections):
        def send(k,data=None,error='',limited=False):
            if self.gen[p]==gen:self.event.emit((p,gen,k,data,error,limited))
        try:
            for k in ['user','inbox','pr','issue','assigned','review']:
                if k not in sections:continue
                if self.gen[p]!=gen:return
                try:
                    if k=='user':
                        login=sources.api(path,p,'user').get('login')
                        if not login: raise sources.Failure('请先登录 CLI')
                        send(k,login)
                    else:
                        data,limit=sources.collect(path,p,k)
                        send(k,data,limited=limit)
                except Exception as ex:
                    send(k,error=str(ex) if isinstance(ex,sources.Failure) else '响应格式异常')
                    if k=='user':break
        finally:send('done')
    @Slot(object)
    def result(self,payload):
        p,gen,k,data,err,limit=payload
        if gen!=self.gen[p]:return
        info=self.info[p]
        if k=='done':
            self.busy.discard(p)
        else:
            self.last[p,k]=time.monotonic()
            if k=='user':
                if err:
                    for key in LABELS: self.last[p,key]=self.last[p,k]
                if err or info.get('login')!=data:
                    if self.job and self.job[1][0]==p:self.stopSummary()
                    self.answers={k:v for k,v in self.answers.items() if k[0]!=p}
                    info.clear()
                    self.cache[p]={}
                    self.seen.pop(p,None)
                info['login']=data or ''
            if err:info.setdefault('errors',{})[k]=LABELS[k]+' · '+err
            else:
                info.setdefault('errors',{}).pop(k,None)
                if k!='user':
                    if k in ('pr','issue'):
                        previous={r['uid']:r['state'] for r in self.cache.get(p,{}).get(k,[])}
                        changed=[r for r in data if r['uid'] in previous and r['state']!=previous[r['uid']]]
                        if changed:self.ui.tray.showMessage('GitPulse · '+p+' 状态变更',changed[0]['repo']+'  ·  '+str(len(changed))+' 个 '+LABELS[k]+' 状态已更新')
                    self.cache.setdefault(p,{})[k]=data
                    info.setdefault('limited',{})[k]=limit
                    info['time']=time.strftime('%H:%M:%S')
                    if k=='inbox':
                        ids={r['uid'] for r in data if r['state']=='mention'}
                        if p in self.seen:
                            fresh=[r for r in data if r['unread'] and r['state']=='mention' and r['uid'] not in self.seen[p]]
                            if fresh:self.ui.tray.showMessage('GitPulse · '+p+' 有新的 @我',fresh[0]['repo']+'  ·  '+str(len(fresh))+' 条新提及')
                        self.seen[p]=ids
        self.publish()
    def publish(self):
        p=self.active
        self.update.emit(json.dumps(dict(site=p,paths={p:self.paths[p]},info={p:self.info[p]},busy=[p] if p in self.busy else [],
            rows=[{k:v for k,v in row.items() if not k.startswith('_')} for items in self.cache.get(p,{}).values() for row in items]),ensure_ascii=False))
    @Slot()
    def stopSummary(self):
        if self.job:self.job[0].set()
        self.job=None
    @Slot(object)
    def deliver(self,message):
        token,key,request,stage,payload=message
        if not self.job or self.job[0] is not token:return
        partial=any('未获取' in msg for msg in payload.get('context',{}).get('材料限制',[]))
        if stage=='ready' and not payload.get('custom') and not partial:
            if len(self.answers)>=60:self.answers.pop(next(iter(self.answers)))
            self.answers[key]=(time.monotonic(),payload)
        self.summary.emit(json.dumps(dict(request=request,stage=stage,**payload),ensure_ascii=False))
    @Slot(str,str,str,str,str,bool,str)
    def analyze(self,request,kind,uid,site,provider,force,extra):
        self.stopSummary()
        p=self.active
        me=self.info[p].get('login')
        row=next((r for r in self.cache.get(p,{}).get(kind,[]) if r['uid']==uid),None)
        if not me or not row or site!=p or provider not in digest.PROVIDERS:
            self.summary.emit(json.dumps(dict(request=request,stage='error',error='记录已更新，请返回列表重试。')))
            return
        if kind=='inbox' and (target:=digest.target(row)):
            related=next((item for group in ('pr','issue','assigned','review') for item in self.cache[p].get(group,[])
                          if digest.target(item)==target and item.get('_body')),None)
            if related:
                row={**row,'_body':related['_body'],'_related':related['title']}
        row=digest.link_work(row,self.cache[p].get('pr',[]))
        key=(p,me,kind,uid,row['url'],row['stamp'],provider,str(row.get('_count')),row.get('_latest'),hash(row.get('_body','')),row['state'],row['title'],hash(str(row.get('_linked'))))
        token=threading.Event()
        self.job=(token,key)
        if not force and not extra and key in self.answers and time.monotonic()-self.answers[key][0]<600:
            self.summary.emit(json.dumps(dict(request=request,stage='ready',cached=True,**self.answers[key][1]),ensure_ascii=False))
            return
        path=self.paths[p]
        def run():
            def post(stage,**payload):
                self.progress.emit((token,key,request,stage,payload))
            try:
                context=digest.materials(row,path,me,token,extra[:3000].strip())
                if token.is_set():return
                post('reading',context=context)
                answer=digest.summarize(context,provider,token)
                if answer:post('ready',context=context,answer=answer,custom=bool(extra),at=time.strftime('%H:%M'))
            except sources.Failure as exc:post('error',error=str(exc))
            except Exception:post('error',error='读取或分析时遇到错误，请检查 CLI 配置后重试。')
        threading.Thread(target=run,daemon=True).start()
    @Slot(str)
    def switchSite(self,p):
        if p not in self.paths:return
        self.stopSummary()
        self.active=p
        self.settings.setValue('activePlatform',p)
        self.publish()
    @Slot(str)
    def refresh(self,p):
        if p not in self.paths or p in self.busy:return
        for k in LABELS:
            if k!='inbox' or not self.info[p].get('login'): self.last.pop((p,k),None)
        self.sync()
    @Slot(str)
    def choose(self,p):
        if p not in self.paths:return
        path,_=QFileDialog.getOpenFileName(self.ui,'选择 '+p+' 官方命令行程序','','CLI (*.exe)')
        if not path:return
        if Path(path).name.lower() not in (['gh.exe'] if p=='GitHub' else ['gitcode.exe','gc.exe']):
            QMessageBox.warning(self.ui,'CLI 路径','请选择 gh.exe 或 GitCode 官方的 gc.exe / gitcode.exe')
            return
        self.paths[p]=path
        self.settings.setValue(p,path)
        self.gen[p]+=1
        self.busy.discard(p)
        self.info[p]={}
        self.cache.pop(p,None)
        self.seen.pop(p,None)
        self.refresh(p)
    @Slot(str)
    def login(self,p):
        path=self.paths.get(p)
        if not path or not Path(path).is_file():return
        if QMessageBox.question(self.ui,'登录 '+p,'通过以下 CLI 打开官方网页登录？\n'+path)!=QMessageBox.Yes:return
        try:
            subprocess.Popen([path,'auth','login','--web']+(['--hostname','github.com'] if p=='GitHub' else []),
                 creationflags=subprocess.CREATE_NEW_CONSOLE,cwd=str(BASE))
        except OSError:QMessageBox.warning(self.ui,'启动失败','请重新选择 CLI 路径')
    @Slot(str)
    def visit(self,url):
        if any(sources.safe(url,p) for p in self.paths): QDesktopServices.openUrl(QUrl(url))

class Desk(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('个人工作台   ·   GitPulse')
        self.resize(1240,795)
        self.setMinimumSize(940,610)
        icon=QIcon(str(BASE/'logo.svg'))
        self.setWindowIcon(icon)
        self.tray=QSystemTrayIcon(icon,self)
        self.tray.setToolTip('GitPulse · 个人工作台')
        menu=QMenu(self)
        menu.addAction('显示工作台',self.raise_desk)
        menu.addAction('退出',self.close)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason:self.raise_desk() if reason==QSystemTrayIcon.Trigger else None)
        self.tray.show()
        view=QWebEngineView(self)
        page=Page(view)
        view.setPage(page)
        view.setContextMenuPolicy(Qt.NoContextMenu)
        page.settings().setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls,False)
        self.channel=QWebChannel(page)
        self.backend=Backend(self)
        self.channel.registerObject('bridge',self.backend)
        self.network = NetworkPanel(self)
        self.channel.registerObject('networkPanel', self.network)
        page.setWebChannel(self.channel)
        self.setCentralWidget(view)
        view.load(QUrl.fromLocalFile(str(BASE/'index.html')))
    def raise_desk(self):
        if self.isMinimized():self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()
    def connect_pipe(self):
        while self.server.hasPendingConnections():
            sock=self.server.nextPendingConnection()
            self.raise_desk()
            sock.write(b'visible')
            sock.flush()
            sock.disconnectFromServer()
if __name__=='__main__':
    app=QApplication(sys.argv)
    server=QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    if not server.listen(PIPE):sys.exit(0 if focus() else 1)
    window=Desk()
    window.server=server
    server.newConnection.connect(window.connect_pipe)
    window.show()
    sys.exit(app.exec())
