"""Anitta's page in a web view, and the bridge `window.giova` that the page finds there.

Only this module loads QtWebEngine. The view opens her address and nothing else: other links go to the user's
browser, downloads ask where to be saved, and every permission but the clipboard and the folders the user chose is
refused. Chats and chosen folders stay in a profile of its own.
"""
import json
import os
from pathlib import Path
import time

from pyqtgraph.Qt import QtCore, QtGui, QtWidgets
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import (QWebEngineDownloadRequest, QWebEnginePage, QWebEnginePermission,
                                     QWebEngineProfile, QWebEngineScript, QWebEngineSettings)
from PySide6.QtWebEngineWidgets import QWebEngineView

from ..theme import color, window_is_dark

#: What the page gets before its own scripts run. Not in a frame, and not at another address. A script of the
#: browser itself, so the page's Content-Security-Policy does not apply to it.
BRIDGE = """
(() => {
  if (window !== window.top || location.origin !== %(origin)s) return;
  %(library)s
  // The page follows the window when the theme there has changed, and keeps its own choice otherwise.
  if (localStorage.getItem('giova-window-theme') !== %(theme)s) {
    localStorage.setItem('giova-window-theme', %(theme)s);
    localStorage.setItem('giova-theme', %(theme)s);
  }
  const ready = new Promise((done) => new QWebChannel(qt.webChannelTransport,
    (channel) => done(channel.objects.giova)));
  const call = async (name, ...values) => JSON.parse(await (await ready)[name](...values));
  window.giova = Object.freeze({
    version: 1,
    openPipeline: (request) => call('openPipeline', JSON.stringify(request)),
    place: () => call('place'),
    setPlace: (place) => call('setPlace', String(place)),
    project: () => call('project'),
    useProjectFolder: () => call('useProjectFolder'),
    block: () => call('block'),
  });
})();
"""


class Bridge(QtCore.QObject):
    """The other end of `window.giova`. Everything travels as JSON text; `host` does the work (places.Places)."""

    def __init__(self, page, host):
        super().__init__(page)
        self.page, self.host = page, host

    def _answer(self, work):
        if not self.page.is_home(self.page.url()):
            return "null"
        return json.dumps(work())

    @QtCore.Slot(str, result=str)
    def openPipeline(self, request):
        def work():
            said = json.loads(request)
            if not isinstance(said, dict):
                said = {}
            ok, message = self.host.open_pipeline(str(said.get("title") or ""), said.get("text"),
                                                  str(said.get("node") or ""), said.get("front") is not False,
                                                  str(said.get("folder") or ""))
            return {"ok": ok, "message": message}
        return self._answer(work)

    @QtCore.Slot(result=str)
    def place(self):
        return self._answer(self.host.place)

    @QtCore.Slot(str, result=str)
    def setPlace(self, place):
        # after this answer: the page is not moved while it waits for it
        if place in ("panel", "main"):
            QtCore.QTimer.singleShot(0, self, lambda: self.host.set_place(place))
        return self._answer(lambda: place in ("panel", "main"))

    @QtCore.Slot(result=str)
    def project(self):
        return self._answer(self.host.project)

    @QtCore.Slot(result=str)
    def block(self):
        return self._answer(self.host.block)

    @QtCore.Slot(result=str)
    def useProjectFolder(self):
        return self._answer(self.page.use_project_folder)


class Page(QWebEnginePage):
    #: a folder picker counts as the one that was asked for, for so many seconds
    SOON = 20

    def __init__(self, profile, home, host):
        super().__init__(profile)
        self.home, self.host = QtCore.QUrl(home), host
        self._project_folder_until = 0.0
        self.setBackgroundColor(QtGui.QColor(color("canvas")))
        settings = self.settings()
        kinds = QWebEngineSettings.WebAttribute
        for kind, on in ((kinds.JavascriptCanAccessClipboard, True), (kinds.NavigateOnDropEnabled, False),
                         (kinds.PluginsEnabled, False), (kinds.PdfViewerEnabled, False),
                         (kinds.ScreenCaptureEnabled, False), (kinds.HyperlinkAuditingEnabled, False),
                         (kinds.ErrorPageEnabled, False)):
            settings.setAttribute(kind, on)
        self.bridge = Bridge(self, host)
        channel = QWebChannel(self)
        channel.registerObject("giova", self.bridge)
        self.setWebChannel(channel)
        self.scripts().insert(self._script())
        self.newWindowRequested.connect(self._new_window)
        self.fileSystemAccessRequested.connect(self._folder_wanted)
        self.permissionRequested.connect(self._permission)

    def _script(self):
        file = QtCore.QFile(":/qtwebchannel/qwebchannel.js")
        file.open(QtCore.QIODevice.OpenModeFlag.ReadOnly)
        library = bytes(file.readAll()).decode("utf-8")
        script = QWebEngineScript()
        script.setName("giova")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(BRIDGE % dict(
            library=library, origin=json.dumps("{}://{}".format(self.home.scheme(), self.home.authority())),
            theme=json.dumps("dark" if window_is_dark() else "light")))
        return script

    def is_home(self, url):
        return url.scheme() == self.home.scheme() and url.authority() == self.home.authority()

    def tell(self, detail):
        """A `giova` event on the page."""
        self.runJavaScript("window.dispatchEvent(new CustomEvent('giova', {{ detail: {} }}))".format(
            json.dumps(detail)))

    # ---------------- where it may go ----------------

    def acceptNavigationRequest(self, url, kind, is_main):
        if self.is_home(url) or url.toString() == "about:blank" or (not is_main and url.scheme() in ("about", "blob")):
            return True
        if kind == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            self._outside(url)
        return False

    def _new_window(self, wanted):
        if wanted.isUserInitiated() and not self.is_home(wanted.requestedUrl()):
            self._outside(wanted.requestedUrl())

    @staticmethod
    def _outside(url):
        """A web link opens in the user's browser. Nothing else ever starts a program."""
        if url.scheme() in ("http", "https"):
            QtGui.QDesktopServices.openUrl(url)

    def _permission(self, permission):
        copying = permission.permissionType() == QWebEnginePermission.PermissionType.ClipboardReadWrite
        if copying and self.is_home(permission.origin()):
            permission.grant()
        else:
            permission.deny()

    # ---------------- files and folders ----------------

    def _folder_wanted(self, request):
        """Files and folders the user has picked. The page itself asks before it writes anything."""
        if self.is_home(request.origin()):
            path = Path(request.filePath().toLocalFile())
            if path.is_dir():
                self.host.folder_opened(str(path))
            else:
                self.host.files_added([path])
            request.accept()
        else:
            request.reject()

    def use_project_folder(self):
        """The next folder picker gives the project's folder. False when there is none."""
        project = self.host.project()
        self._project_folder_until = time.monotonic() + self.SOON if project else 0.0
        return project is not None

    def _closed_place(self, paths):
        """Chromium refuses files from the program data of Windows without a word, so the page says it."""
        closed = [Path(os.environ[name]).resolve() for name in ("APPDATA", "LOCALAPPDATA") if os.environ.get(name)]
        if any(Path(path).resolve().is_relative_to(place) for path in paths for place in closed):
            self.tell({"type": "notice", "text": "Files in the AppData folder of Windows cannot be opened here. "
                                                 "Copy them to another folder, such as Documents, and add them again."})

    def chooseFiles(self, mode, old_files, accepted):
        """showDirectoryPicker, showOpenFilePicker and showSaveFilePicker of the page all end here."""
        modes = QWebEnginePage.FileSelectionMode
        project = self.host.project()
        start = project["folder"] if project else ""
        window = self.host.window
        if mode == modes.FileSelectUploadFolder:
            asked, self._project_folder_until = time.monotonic() < self._project_folder_until, 0.0
            if asked and project:
                return [str(Path(project["folder"]))]
            folder = QtWidgets.QFileDialog.getExistingDirectory(window, "Open a folder", start)
            self._closed_place([folder] if folder else [])
            return [folder] if folder else []
        if mode == modes.FileSelectSave:
            name = Path(old_files[0]).name if old_files else ""
            path, _ = QtWidgets.QFileDialog.getSaveFileName(window, "Save", str(Path(start) / name))
            return [path] if path else []
        if mode == modes.FileSelectOpenMultiple:
            paths, _ = QtWidgets.QFileDialog.getOpenFileNames(window, "Open files", start)
        else:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(window, "Open a file", start)
            paths = [path] if path else []
        self._closed_place(paths)
        self.host.files_added(paths)
        return paths


class View(QWebEngineView):
    """The page's view. Its menu has what belongs to text and pictures: a Reload would end a running answer."""

    def dropEvent(self, event):
        # The page gets the files without their place, and the Workbench needs it to open a recording again.
        page = self.page()
        if isinstance(page, Page):
            page.host.files_added([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])
        super().dropEvent(event)

    def contextMenuEvent(self, event):
        request = self.lastContextMenuRequest()
        if request is None:
            return
        actions = QWebEnginePage.WebAction
        menu = QtWidgets.QMenu(self)
        if request.isContentEditable():
            wanted = (actions.Cut, actions.Copy, actions.Paste, actions.SelectAll)
        elif request.selectedText():
            wanted = (actions.Copy,)
        elif request.mediaType() == request.MediaType.MediaTypeImage:
            wanted = (actions.CopyImageToClipboard, actions.DownloadImageToDisk)
        elif request.linkUrl().isValid() and not self.page().is_home(request.linkUrl()):
            wanted = (actions.CopyLinkToClipboard,)
        else:
            return
        for action in wanted:
            menu.addAction(self.page().action(action))
        menu.exec(event.globalPos())


class Web(QtCore.QObject):
    """The one view with its page and profile."""

    #: the page is there (True), or did not load
    loaded = QtCore.Signal(bool)
    #: the view has drawn its first, empty page
    warm = QtCore.Signal()
    RELOADS = 3

    def __init__(self, home, folder, host):
        super().__init__()
        self.home, self.host = QtCore.QUrl(home + "/"), host
        self.profile = QWebEngineProfile("anitta")
        self.profile.setPersistentStoragePath(str(Path(folder) / "profile"))
        self.profile.setCachePath(str(Path(folder) / "cache"))
        self.profile.setSpellCheckEnabled(False)
        self.profile.downloadRequested.connect(self._download)
        self.page = Page(self.profile, home, host)
        self.view = View()
        self.view.setPage(self.page)
        self.is_warm, self.is_loaded, self._reloads = False, False, 0
        self.page.loadFinished.connect(self._load_finished)
        self.page.renderProcessTerminated.connect(self._page_died)
        self.page.load(QtCore.QUrl("about:blank"))

    def open(self):
        self.page.load(self.home)

    def _load_finished(self, ok):
        if not self.is_warm:
            self.is_warm = True
            self.warm.emit()
        if not self.page.is_home(self.page.requestedUrl()):
            return
        self.is_loaded = ok
        self.loaded.emit(ok)

    def _page_died(self, _status, _code):
        self.is_loaded = False
        if self._reloads < self.RELOADS:
            self._reloads += 1
            QtCore.QTimer.singleShot(0, self, self.open)

    def _download(self, item):
        if item.page() is not self.page or item.state() != QWebEngineDownloadRequest.DownloadState.DownloadRequested:
            return item.cancel()
        project = self.host.project()
        start = Path(project["folder"]) if project else Path(item.downloadDirectory())
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self.host.window, "Save", str(start / item.downloadFileName()))
        if not path:
            return item.cancel()
        item.setDownloadDirectory(str(Path(path).parent))
        item.setDownloadFileName(Path(path).name)
        item.accept()

    def close(self):
        """The page before its profile, or Qt keeps the profile's files open."""
        self.view.setPage(None)
        self.page.deleteLater()
        self.view.deleteLater()
        QtCore.QCoreApplication.sendPostedEvents(self.page, QtCore.QEvent.Type.DeferredDelete)
        self.profile.deleteLater()


def check():
    """For the self-test of the packaged program: a page of its own in a view, as strict as Anitta's, that must
    reach the window through the bridge."""
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import tempfile
    import threading

    class Answer(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.end_headers()
            self.wfile.write(b"<title>check</title>")

        def log_message(self, *_):
            pass

    class Host:
        window = None

        def place(self):
            return "here"

    server = HTTPServer(("127.0.0.1", 0), Answer)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    folder = tempfile.mkdtemp(prefix="giova-web-")
    web = Web("http://127.0.0.1:{}".format(server.server_port), folder, Host())
    said = []
    ask = "giova.place().then((place) => { document.title = 'place ' + place })"
    web.loaded.connect(lambda ok: web.page.runJavaScript(ask) if ok else said.append("not loaded"))
    web.page.titleChanged.connect(lambda title: title.startswith("place ") and said.append(title))
    web.view.show()
    web.open()
    end = time.monotonic() + 30
    while not said and time.monotonic() < end:
        QtCore.QCoreApplication.processEvents(QtCore.QEventLoop.ProcessEventsFlag.WaitForMoreEvents, 100)
    web.close()
    server.shutdown()
    if said != ["place here"]:
        raise RuntimeError("The page did not reach the window: {}".format(said))
    return "a page with its bridge"
