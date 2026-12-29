"""Run from either plugin, without keeping the invoking terminal attached."""
import sys, subprocess, time, os, getpass, hashlib
from pathlib import Path
from PySide6.QtCore import QCoreApplication
from PySide6.QtNetwork import QLocalSocket

PIPE='GitPulse-Desk-'+hashlib.sha256((getpass.getuser()+os.environ.get('USERPROFILE','')).encode()).hexdigest()[:16]

def focus():
    s=QLocalSocket()
    s.connectToServer(PIPE)
    if not s.waitForConnected(250): return False
    ok=s.waitForReadyRead(2000) and bytes(s.readAll())==b'visible'
    s.close()
    return ok

if __name__=='__main__':
    app=QCoreApplication(sys.argv)
    if focus(): print('GitPulse window activated.'); sys.exit()
    child=subprocess.Popen([str(Path(sys.executable).with_name('pythonw.exe')),'-B',str(Path(__file__).with_name('desk.py'))],
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP,close_fds=True)
    for _ in range(75):
        time.sleep(.2)
        if focus(): print('GitPulse window opened.'); sys.exit()
        if child.poll() is not None: break
    sys.exit('No window acknowledgement. Run python -B desk.py to diagnose.')
