"""First-run guidance. Only decisions and a cursor are stored, never credentials."""
import importlib.util
import json
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot, QUrl
from PySide6.QtGui import QDesktopServices

import company
import lines
import cli_tools
import clash_picker
import network_panel

SITES = ("GitCode", "GitHub")
KEY = "setup/v1/"
HOME = {"GitCode": "https://github.com/atomgit-cli/cli/releases",
        "GitHub": "https://cli.github.com/"}


def summary(source):
    """Count readable profiles. Never inspect the Windows password vault."""
    valid = invalid = 0
    try:
        for name in source.names():
            try:
                source.read(name)
                valid += 1
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                invalid += 1
    except OSError:
        invalid += 1
    return {"count": valid, "invalid": invalid}


def local_network(settings):
    # Lightweight local inspection only. No port tests, OTP, or route changes.
    try:
        server_engine = lines.engine().is_file()
    except (OSError, ValueError):
        server_engine = False
    try:
        clash = clash_picker.status(settings)
    except (OSError, TypeError, ValueError):
        clash = dict(selected=False,found=False,skipped=False)
    return {
        "company": dict(**summary(company), engine=company.ENGINE.is_file()
                        and company.ENGINE.with_name("wintun.dll").is_file()),
        "server": dict(**summary(lines), engine=server_engine),
        "clash": clash["selected"],
        "clashFound": clash["found"],
        "clashSkipped": clash["skipped"],
        "helper": lines.HELPER.is_file(),
        "vault": importlib.util.find_spec("win32cred") is not None,
        "monitor": network_panel.psutil is not None,
    }


def account(backend, site):
    path = backend.paths.get(site, "")
    info = backend.info.get(site, {})
    errors = info.get("errors", {})
    try:
        found = bool(path) and Path(path).is_file()
    except OSError:
        found = False
    login = info.get("login", "")
    error = errors.get("user", "")
    reason = ""
    tool = backend.tool_state.get(site,{})
    if tool.get("stage"):
        state = tool["stage"]
    elif not found:
        state = "missing"
        reason = tool.get("issue","missing")
    elif site in backend.logins:
        state = "authorizing"
    elif login:
        state = "verified"
    elif site in backend.busy or "login" not in info:
        state = "checking"
    elif "请先登录" in error:
        state = "signedOut"
    else:
        state = "failed"
        if "403" in error:
            reason = "denied"
        elif "429" in error:
            reason = "limited"
        elif "启动" in error or "格式" in error or "JSON" in error:
            reason = "invalid"
        else:
            reason = "network"
    release = cli_tools.RELEASES[site]
    return dict(state=state, login=login if state == "verified" else "",
                version=tool.get("version",""), origin=tool.get("origin",""),
                downloadVersion=release.version, mb=round(release.size/1048576,1),
                percent=tool.get("percent",0),
                reason=reason, interrupted=site in backend.login_failed,
                partial=bool(login and any(key != "user" for key in errors)))


class SetupGuide(QObject):
    changed = Signal(str)

    def __init__(self, desk):
        super().__init__(desk)
        self.backend = desk.backend
        self.network = desk.network
        self.settings = self.backend.settings
        self.busy = False
        self.last = None
        try:
            self.step = int(self.settings.value(KEY+"step", 0))
        except (ValueError, TypeError):
            self.step = 0
        if self.step not in range(4):
            self.step = 0
        self.mode = self.settings.value(KEY+"mode", "")
        if self.mode not in ("active", "paused", "done"):
            # Respect pre-guide installations with any Personal Workbench-specific choices.
            known = any(self.settings.contains(k) for k in ("activePlatform", *SITES, "FlClash"))
            try:
                known = known or bool(company.names())
            except OSError:
                pass
            self.mode = "done" if known else "active"
            self.save()
        self.net = {}
        self.backend.update.connect(self.publish)

    def save(self):
        self.settings.setValue(KEY+"step", self.step)
        self.settings.setValue(KEY+"mode", self.mode)
        self.settings.sync()

    def encode(self):
        return json.dumps(dict(mode=self.mode, step=self.step, home=self.settings.value("activePlatform", ""),
                               accounts={p: account(self.backend, p) for p in SITES}
                               if self.mode == "active" else {}, network=self.net),
                          ensure_ascii=False, separators=(",", ":"))

    @Slot(str)
    def publish(self, _message=""):
        if self.mode == "active":
            msg = self.encode()
            if msg != self.last:
                self.last = msg
                self.changed.emit(msg)

    @Slot(result=str)
    def start(self):
        if self.mode == "active" and self.step >= 2:
            self.net = local_network(self.settings)
        self.last = self.encode()
        return self.last

    @Slot(int, result=str)
    def go(self, step):
        if step in range(4) and not self.busy:
            if self.step!=step and self.step<2:
                self.cancelDownload(SITES[self.step])
            self.step, self.mode = step, "active"
            self.save()
        return self.start()

    @Slot(str, result=str)
    def leave(self, selected):
        if self.busy:
            return self.start()
        if self.step<2:
            self.cancelDownload(SITES[self.step])
        ready = [p for p in SITES if account(self.backend, p)["state"] == "verified"]
        self.mode = "done" if selected in ready else "paused"
        if self.mode == "done":
            self.step = 0
            self.backend.switchSite(selected)
        self.net = {}
        self.save()
        return self.start()

    @Slot(str)
    def download(self, site):
        if (self.mode=="active" and site in SITES and self.step==SITES.index(site)
                and account(self.backend,site)["state"]=="missing"):
            self.backend.find_tool(site,"download")

    @Slot(str)
    def cancelDownload(self, site):
        if (self.mode=="active" and site in SITES and self.step==SITES.index(site)
                and self.backend.tool_state[site].get("stage")=="downloading"):
            job=self.backend.tool_jobs.get(site)
            if job:
                job.set()
                self.backend.tool_state[site]=dict(stage="cancelling")
                self.publish()

    @Slot(str)
    def official(self, site):
        if site in HOME and self.mode=="active" and self.step==SITES.index(site):
            QDesktopServices.openUrl(QUrl(HOME[site]))

    @Slot(str, result=str)
    def configure(self, kind):
        """Keep all form data inside the native dialog, including on error."""
        if self.mode != "active" or self.step != 2 or kind not in ("company", "server", "clash", "skipClash"):
            return "invalid"
        if self.busy or self.network.lock.locked():
            return "busy"
        self.busy = True
        try:
            if kind == "skipClash":
                self.settings.setValue(clash_picker.SKIP, True)
                self.settings.sync()
                return "skipped"
            if kind == "clash":
                return self.network.pick_clash(allow_skip=True)
            from connection_form import ConnectionForm
            dialog = ConnectionForm(self.parent(), kind, "", "")
            try:
                if not dialog.exec():
                    if dialog.name and dialog.needs_login:
                        return "incomplete"
                    return "cancel"
                return dialog.kind
            finally:
                dialog.password.clear()
                dialog.user.clear()
                dialog.deleteLater()
        except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError):
            return "error"
        finally:
            self.busy = False
            self.net = local_network(self.settings)
            self.publish()
