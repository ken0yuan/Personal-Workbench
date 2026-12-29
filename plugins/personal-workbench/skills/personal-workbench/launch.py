"""Run from either plugin, without keeping the invoking terminal attached."""
import sys, subprocess, time, os, getpass, hashlib
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket

# Share the existing per-user lock. Two builds must not write the same WebView2 profile at once.
PIPE='GitPulse-Desk-'+hashlib.sha256((getpass.getuser()+os.environ.get('USERPROFILE','')).encode()).hexdigest()[:16]

def focus(timeout=2000):
    s=QLocalSocket()
    s.connectToServer(PIPE)
    if not s.waitForConnected(250): return False
    ok=s.waitForReadyRead(timeout) and bytes(s.readAll())==b'visible'
    s.close()
    return ok

def show():
    if focus():return 'activated'
    child=subprocess.Popen([str(Path(sys.executable).with_name('pythonw.exe')),'-I','-B','-X','utf8',str(Path(__file__).with_name('desk.py'))],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP,close_fds=True,
        cwd=str(Path(__file__).resolve().parent))
    end=time.monotonic()+23
    while time.monotonic()<end:
        time.sleep(.1)
        if focus(min(3500,max(1,int(1000*(end-time.monotonic()))))):return 'opened'
        if child.poll() is not None:break
    raise RuntimeError('No acknowledgement from Personal Workbench. Check Microsoft Edge WebView2 Runtime.')

if __name__=='__main__':
    app=QCoreApplication(sys.argv)
    try:print('Personal Workbench window '+show()+'.')
    except (RuntimeError,OSError) as ex:sys.exit(str(ex))
