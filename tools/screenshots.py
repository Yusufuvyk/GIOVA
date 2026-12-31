"""Pictures of GIOVA for the README and the website: the window drawn off screen, with settings of its own
(not the user's).

Home; the Workbench running CSP + LDA on Cho2017 subject 1 with its results; band power per condition
(left and right hand) on the same subject with its result; Help on a block's page; HAPPE from the Library; and, when
a folder of recordings is given, the Live monitor playing the first of them and Compare, each person's first two
recordings against the later ones. Writes <out>/<name>-<theme>.png; the dark theme also writes report.png, two
pages of the CSP + LDA report, and social-preview.png, the picture GitHub shows with a link to the repository.

Run: .venv/Scripts/python tools/screenshots.py <folder with Cho2017 s01.mat> [dark|light] [out folder] [scale]
     [folder with sub-... recordings for the Live monitor and Compare]
A scale of 1.5 draws every picture at 1.5 times its pixels, for sharp images on the web.
"""
import os
import sys
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"            # also gives the tests' own settings file, not the user's
if len(sys.argv) > 4:
    os.environ["QT_SCALE_FACTOR"] = sys.argv[4]
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SIZE = (1440, 900)


def settle(app, seconds=0.5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.02)


def run_and_show(app, page, graph, block_type):
    """`graph` in a tab of its own, run to the end, fitted, with `block_type`'s block selected."""
    for sheet in list(page.sheets):
        page.close_sheet(sheet)
    page.new_tab(graph=graph)
    settle(app)
    page.run()
    end = time.monotonic() + 300
    settle(app, 2.0)
    while page.sheet.busy and time.monotonic() < end:     # the run is in the background
        settle(app, 1.0)
    for sheet in [s for s in page.sheets if s is not page.sheet]:
        page.close_sheet(sheet)
    page.canvas.fit()
    page.canvas.select(next(n for n, node in page.sheet.graph.nodes.items() if node.type == block_type))
    settle(app, 3.0)


HAPPE = "Gabard-Durnam 2018 · HAPPE"


def compare_later(app, window, files, save):
    """Compare on `files`: CSP + LDA beside a Riemannian pipeline, trained on each person's first two recordings."""
    from eeg.pipeline import batch, templates
    from eeg.ui.workbench.compare import CompareWindow
    compare = CompareWindow(None)
    compare.recordings.clear()
    for build in (templates.csp_lda, templates.riemann):
        graph = build(str(files[0]), "")
        for node_id in graph.sources("epochs"):
            graph.set(node_id, tmin=0.5, tmax=4.5)
        compare.add_pipeline(graph, "template")
    for path in files:
        compare._add_recording(path)
    compare.evaluation.setCurrentIndex(compare.evaluation.findData(batch.LATER))
    compare.resize(1440, 900)
    compare.show()
    compare.run()
    while compare.job is not None:
        settle(app, 0.5)
    for row in range(compare.recordings.count()):          # their names are enough, not where they lie here
        compare.recordings.item(row).setText(Path(compare.recordings.item(row).text()).name)
    settle(app, 1.0)
    save("compare", compare)
    compare.close()


def play(app, window, path, save, start=60.0, seconds=14.0):
    """The Live monitor playing `path` from `start` seconds, after `seconds` of it have gone by."""
    page = window.page("Monitor")
    page.open_file(str(path))
    page._seek(int(start * page.fs))
    settle(app, seconds)
    save("monitor")
    page.stop()


def report_pages(page, out, height=1500, gap=48):
    """Two pages of the report on the pipeline shown, side by side: the first, and the one with the scores."""
    import tempfile
    from pyqtgraph.Qt import QtCore, QtGui
    from PySide6.QtPdf import QPdfDocument
    with tempfile.TemporaryDirectory() as folder:
        page.save_report(str(Path(folder) / "report.pdf"))
        printed = QtCore.QBuffer()                      # not the file itself: it would stay open
        printed.setData((Path(folder) / "report.pdf").read_bytes())
    printed.open(QtCore.QIODevice.OpenModeFlag.ReadOnly)
    document = QPdfDocument()
    document.load(printed)
    size = document.pagePointSize(0)
    width = round(height * size.width() / size.height())
    picture = QtGui.QImage(2 * width + 3 * gap, height + 2 * gap, QtGui.QImage.Format.Format_RGB32)
    picture.fill(QtGui.QColor("#AEB8C5"))
    painter = QtGui.QPainter(picture)
    for k, number in enumerate((0, 3)):
        at = QtCore.QRect(gap + k * (width + gap), gap, width, height)
        painter.fillRect(at, QtCore.Qt.GlobalColor.white)
        painter.drawImage(at.topLeft(), document.render(number, at.size()))
    painter.end()
    document.close()
    picture.save(str(out / "report.png"))


def social_preview(window, out):
    """1280 x 640: the logo, what GIOVA is, and the window as it stands. GitHub takes up to 1 MB."""
    from pyqtgraph.Qt import QtCore, QtGui
    picture = QtGui.QImage(1280, 640, QtGui.QImage.Format.Format_RGB32)
    picture.fill(QtGui.QColor("#12161C"))
    painter = QtGui.QPainter(picture)
    painter.setRenderHints(QtGui.QPainter.RenderHint.Antialiasing | QtGui.QPainter.RenderHint.SmoothPixmapTransform)
    smooth = QtCore.Qt.TransformationMode.SmoothTransformation
    logo = QtGui.QImage(str(ROOT / "eeg" / "ui" / "assets" / "giova_dark.png"))
    painter.drawImage(64, 96, logo.scaledToWidth(112, smooth))
    font = QtGui.QFont(window.font())
    for text, top, size, bold, colour in (
            ("GIOVA", 236, 68, True, "#FFFFFF"),
            ("EEG, from the electrodes\nto a result you can defend", 336, 29, False, "#D5DCE5"),
            ("Free and open source · Windows", 508, 21, False, "#5FB4D9")):
        font.setPixelSize(size)
        font.setBold(bold)
        painter.setFont(font)
        painter.setPen(QtGui.QColor(colour))
        painter.drawText(QtCore.QRect(64, top, 460, 160), QtCore.Qt.AlignmentFlag.AlignLeft, text)
    shot = window.grab().toImage()
    shot.setDevicePixelRatio(1.0)
    shot = shot.scaledToHeight(560, smooth)
    frame = QtGui.QPainterPath()
    frame.addRoundedRect(QtCore.QRectF(532, 40, shot.width(), 560), 12, 12)
    painter.setClipPath(frame)
    painter.drawImage(532, 40, shot)
    painter.end()
    picture.save(str(out / "social-preview.png"))


def main():
    cho = Path(sys.argv[1]).resolve() / "s01.mat" if len(sys.argv) > 1 else None
    theme = sys.argv[2] if len(sys.argv) > 2 else "dark"
    out = Path(sys.argv[3]).resolve() if len(sys.argv) > 3 else ROOT / "docs" / "images"
    from pyqtgraph.Qt import QtWidgets
    from eeg.ui import app as giova
    from eeg.ui.fonts import load_fonts
    from eeg.ui.theme import set_theme, use_theme
    from eeg.ui.preferences import user_settings
    from eeg.pipeline import templates
    from eeg.ui.workbench.page import ready_made
    user_settings().clear()
    user_settings().setValue("ui/theme", theme)
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    load_fonts(application)
    set_theme(theme)
    use_theme(application)
    out.mkdir(parents=True, exist_ok=True)
    window = giova.MainWindow()
    window.resize(*SIZE)
    window.show()

    def save(name, widget=window):
        widget.grab().save(str(out / "{}-{}.png".format(name, theme)))

    window.open_mode("Home")
    settle(application, 1.5)
    save("home")
    recordings = sorted(Path(sys.argv[5]).resolve().rglob("sub-*.bdf")) if len(sys.argv) > 5 else []
    if recordings:
        window.open_mode("Monitor")
        settle(application)
        play(application, window, recordings[0], save)
    if cho is not None and cho.is_file():
        window.open_mode("Workbench")
        settle(application)
        page = window.page("Workbench")
        os.chdir(cho.parent)                  # the report names the file, not where it lies here
        run_and_show(application, page, templates.csp_lda(cho.name), "cross_validate")
        save("workbench")
        if theme == "dark":
            social_preview(window, out)
            report_pages(page, out)
        # band power per condition: left and right hand imagery, the imagery period, bars per band and hand
        graph = templates.band_power(str(cho))
        loader = next(n for n, node in graph.nodes.items() if node.type == "load")
        trials = next(n for n, node in graph.nodes.items() if node.type == "epochs")
        graph.nodes[loader].params["condition"] = templates.CHO2017_IMAGERY
        graph.nodes[trials].params.update(tmin=2.0, tmax=5.0)
        run_and_show(application, page, graph, "band_power")
        save("results")
        page.cache.clear()                    # nothing computed yet: no block says that it has changed
        page.new_tab(graph=ready_made(HAPPE))
        for sheet in [s for s in page.sheets if s is not page.sheet]:
            page.close_sheet(sheet)
        settle(application)
        page.canvas.fit()
        page.canvas.select(next(n for n, node in page.sheet.graph.nodes.items() if node.type == "wavelet_ica"))
        settle(application, 1.0)
        save("cleaning")
    if recordings:
        compare_later(application, window, recordings, save)
    help_dialog = window.open_help("block:csp")
    help_dialog.resize(1100, 720)
    settle(application, 1.0)
    save("help", help_dialog)
    print("saved in", out)


if __name__ == "__main__":
    main()
