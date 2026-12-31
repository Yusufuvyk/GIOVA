"""Anitta's part of the window without her: where she is found, her process (a stand-in), and pipelines from her page.

Run: .venv/Scripts/python -m unittest discover -s tests -p "test_*.py"
"""
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("_MNE_FAKE_HOME_DIR", str(ROOT / "tests" / ".tmp"))
sys.path.insert(0, str(ROOT))

from pyqtgraph.Qt import QtWidgets  # noqa: E402

from eeg.pipeline import templates  # noqa: E402
from eeg.pipeline.graph import REGISTRY  # noqa: E402
from eeg.ui.anitta import pack, pipelines, service, setup  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

#: stands in for apps/chat/run.mjs: a page's address with /status and /stop, and a child of its own
LAUNCHER = '''
import http.server, json, os, pathlib, subprocess, sys, threading, time
here = pathlib.Path(__file__).parent
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
names = {k: v for k, v in os.environ.items() if k.startswith(("ANITTA", "QT", "PYTHON"))}
(here / "seen.json").write_text(json.dumps({"run": os.getpid(), "child": child.pid, "env": names}))
print("loading", flush=True)
if MODE == "fails":
    print("file:///C:/anitta/run.mjs:20\\n    throw Error('Missing the engine.');\\n    ^\\n\\n"
          "Error: Missing the engine.\\n    at run.mjs:20:9\\n\\nNode.js v22.17.1", flush=True)
    child.kill(); sys.exit(1)
class Answer(http.server.BaseHTTPRequestHandler):
    def say(self, value):
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(value).encode())
    def do_GET(self):
        self.say({"app": APP, "installed": True})
    def do_POST(self):
        if self.path == "/stop" and self.headers["X-Anitta-Control"] == "stop-maverick":
            (here / "asked.txt").write_text("asked")
            self.say({})
            if MODE != "deaf":
                child.kill(); threading.Timer(0.1, lambda: os._exit(0)).start()
    def log_message(self, *_): pass
http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Answer).serve_forever()
'''


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(condition, seconds=15):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)
    return condition()


def lives(pid):
    done = subprocess.run(["tasklist", "/FI", "PID eq {}".format(pid), "/NH"], capture_output=True, text=True,
                          errors="replace", creationflags=service.NO_WINDOW)
    return " {} ".format(pid) in done.stdout


class Folder(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="giova-anitta-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)

    def put(self, name, text=""):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class SetupTests(Folder):
    def test_without_the_file_it_says_which_file_is_missing(self):
        found = setup.read_setup(self.folder)
        self.assertIn(setup.FILE, found.problem)

    def test_each_missing_part_is_named(self):
        self.put(setup.FILE, "{")
        self.assertIn("cannot be read", setup.read_setup(self.folder).problem)
        self.put(setup.FILE, "[]")
        self.assertIn("does not name", setup.read_setup(self.folder).problem)
        self.put(setup.FILE, json.dumps({"anitta": "code"}))
        self.assertIn("Her code is not in", setup.read_setup(self.folder).problem)
        self.put("code/apps/chat/run.mjs")
        self.assertIn("Her models are not in", setup.read_setup(self.folder).problem)
        self.put(setup.FILE, json.dumps({"anitta": "code", "assets": "big", "node": "none.exe"}))
        self.put("big/runtime/x")
        self.assertEqual(setup.read_setup(self.folder).problem, "Node.js was not found.")

    def test_paths_may_be_relative_and_the_carried_node_comes_first(self):
        self.put(setup.FILE, json.dumps({"anitta": "code", "assets": "big", "node": ""}))
        self.put("code/apps/chat/run.mjs")
        self.put("big/runtime/x")
        carried = self.put("code/node.exe")
        found = setup.read_setup(self.folder)
        self.assertEqual((found.problem, found.node.resolve()), ("", carried.resolve()))
        self.assertTrue((found.giova / "eeg" / "pipeline" / "api.py").is_file())

    def test_a_test_never_starts_the_real_one(self):
        self.assertIn("not started in a test", setup.read_setup().problem)


class PackTests(Folder):
    @unittest.skipUnless(shutil.which("git"), "needs git")
    def test_the_last_commit_is_packed_and_the_rest_is_named(self):
        def git(*words):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.org", "-C",
                            str(self.folder / "code"), *words], check=True, capture_output=True)
        for name in ("apps/chat/run.mjs", "tools/a.py", "agents/x/profile.md", "README.md", "docs/no.md",
                     "evaluation/owner-store.mjs", "evaluation/learning.mjs", "evaluation/checks.mjs"):
            self.put("code/" + name, "committed")
        git("init")
        git("add", ".")
        git("commit", "-m", "x")
        self.put("code/tools/a.py", "changed")
        self.put("code/apps/new.mjs")
        self.put("big/apps/chat/vendor/pyodide/p.wasm")
        found = setup.Setup(self.folder / "code", self.folder / "big", self.put("node.exe", "node"))
        target = pack.pack(self.folder / "program", found)
        self.assertEqual((target / "tools/a.py").read_text(), "committed")
        said = json.loads((target / pack.MANUAL).read_text(encoding="utf-8"))     # this version's Help
        self.assertEqual({one["type"] for one in said["blocks"]}, set(REGISTRY))
        self.assertTrue(all(one["text"] and "<" not in one["type"] for one in said["blocks"]))
        self.assertIn("Troubleshooting", {one["topic"] for one in said["topics"]})
        self.assertTrue((target / "node.exe").is_file() and (target / pack.PYODIDE / "p.wasm").is_file())
        self.assertFalse((target / "docs").exists() or (target / "apps/new.mjs").exists())
        self.assertEqual(sorted(pack.not_committed(found.code)), ["apps/new.mjs", "tools/a.py"])
        said = json.loads((self.folder / "program" / setup.FILE).read_text())
        self.assertEqual(said, {"anitta": "anitta", "assets": (self.folder / "big").as_posix(), "node": ""})


class PipelineTests(Folder):
    def test_only_a_pipeline_is_read(self):
        for text in (None, "", "[]", "{}", "print(1)", json.dumps({"nodes": 3})):
            with self.assertRaises(ValueError, msg=repr(text)):
                pipelines.read(text)
        graph = templates.TEMPLATES["Band power per condition"]()
        again = pipelines.read(json.dumps(graph.to_dict()), "PSD of C3")
        self.assertEqual(again.to_dict()["nodes"], graph.to_dict()["nodes"])

    def test_a_recording_is_found_by_its_path_then_by_its_name(self):
        rest = self.put("study/sub-01/rest.edf")
        for folder, wanted in ((".", "study/sub-01/rest.edf"), (".", "sub-01/rest.edf"), (".", "REST.edf"),
                               # the project is a folder inside the one she worked in
                               ("study/sub-01", "study/sub-01/rest.edf")):
            self.assertEqual(pipelines.find([self.folder / folder], wanted), rest.resolve(), (folder, wanted))

    def test_the_folder_of_the_chat_counts_beside_the_project(self):
        used = self.put("chat/imagery.edf")
        self.put("project/other.edf")
        both = [self.folder / "project", self.folder / "chat"]
        self.assertEqual(pipelines.find(both, "imagery.edf"), used.resolve())
        self.put("project/deep/imagery.edf")                                     # its path fits, not only its name
        self.assertEqual(pipelines.find(both, "imagery.edf"), used.resolve())
        self.put("project/imagery.edf", "another recording")
        self.assertIsNone(pipelines.find(both, "imagery.edf"))                   # which one did she use?
        self.assertEqual(pipelines.find(both[1:], "imagery.edf"), used.resolve())

    def test_equal_copies_are_one_recording(self):
        for folder in ("a", "b"):
            self.put(folder + "/odour.vhdr", "header")
            self.put(folder + "/odour.eeg", "signal")
        both = [self.folder / "a", self.folder / "b"]
        self.assertEqual(pipelines.find(both, "odour.vhdr"), (self.folder / "a/odour.vhdr").resolve())
        self.put("b/odour.eeg", "sIgnal")                                        # the header alone does not tell
        self.assertIsNone(pipelines.find(both, "odour.vhdr"))

    def test_another_recording_never_slips_in(self):
        self.put("sub-02/rest.edf")
        self.assertIsNone(pipelines.find([self.folder], "sub-01/rest.edf"))      # another subject
        self.put("sub-03/rest.edf")
        self.assertIsNone(pipelines.find([self.folder], "rest.edf"))             # which one?
        outside = self.put("secret.edf")
        self.assertIsNone(pipelines.find([self.folder / "sub-02"], "../secret.edf"))
        self.assertIsNone(pipelines.find([self.folder / "sub-02"], str(outside)))
        self.assertIsNone(pipelines.find([], "rest.edf"))
        self.assertIsNone(pipelines.find([self.folder / "gone"], "rest.edf"))

    def test_synthetic_test_data_is_said_and_never_looked_for(self):
        self.put(".anitta/synthetic_raw.fif")
        graph = templates.TEMPLATES["Band power per condition"]()
        load = graph.sources("load")[0]
        graph.set(load, path=".anitta/synthetic_raw.fif")
        missing = pipelines.place_recordings(graph, [self.folder])
        self.assertEqual(graph.params(load)["path"], "")
        self.assertIn("synthetic test data", pipelines.message(graph, missing))

    def test_a_missing_recording_is_named_and_left_open(self):
        graph = templates.TEMPLATES["Band power per condition"]()
        load = graph.sources("load")[0]
        graph.set(load, path="sub-01/rest.edf")
        missing = pipelines.place_recordings(graph, [self.folder])
        self.assertEqual((missing, graph.params(load)["path"]), (["sub-01/rest.edf"], ""))
        self.assertIn("Choose the recording sub-01/rest.edf", pipelines.message(graph, missing))
        rest = self.put("sub-01/rest.edf")
        graph.set(load, path="sub-01/rest.edf")
        self.assertEqual(pipelines.place_recordings(graph, [self.folder]), [])
        self.assertEqual(Path(graph.params(load)["path"]), rest.resolve())

    def test_a_recording_added_to_the_chat_is_found_where_it_was_taken_from(self):
        graph = templates.TEMPLATES["Band power per condition"]()
        load = graph.sources("load")[0]
        odour = self.put("measured/odour.edf")
        graph.set(load, path="attached/odour.edf")
        self.assertEqual(pipelines.place_recordings(graph, [self.folder / "measured"]), [])
        self.assertEqual(Path(graph.params(load)["path"]), odour.resolve())


@unittest.skipUnless(os.name == "nt", "a Windows job")
class ServiceTests(Folder):
    def service(self, mode="", app_name=service.APP, **options):
        self.port = free_port()
        head = "MODE, APP, PORT = {!r}, {!r}, {}\n".format(mode, app_name, self.port)
        self.put("apps/chat/run.mjs", head + textwrap.dedent(LAUNCHER))
        # a venv's python.exe starts the real one as its child, so that one is taken directly
        made = setup.Setup(self.folder, self.folder, Path(sys._base_executable), ROOT)
        her = service.Service(made, self.folder / "log" / "anitta.log", "http://127.0.0.1:{}".format(self.port),
                              gate="", **options)
        self.heard = []
        her.changed.connect(lambda *said: self.heard.append(said))
        self.addCleanup(self.end, her)
        return her

    @staticmethod
    def end(her):
        her.stop()
        if her.worker is not None:
            her.worker.join(15)

    def seen(self):
        return json.loads((self.folder / "apps/chat/seen.json").read_text())

    def test_she_starts_answers_and_ends_with_her_children(self):
        her = self.service()
        with mock.patch.dict(os.environ, {"PYTHONHOME": "", "QT_SCALE": "1"}):
            her.start()
            self.assertTrue(wait(lambda: her.state == service.READY), self.heard)
        wait(lambda: len(self.heard) == 2)
        self.assertEqual([said[0] for said in self.heard], [service.STARTING, service.READY])
        seen = self.seen()
        self.assertEqual(seen["env"], {"ANITTA_ASSETS": str(self.folder), "ANITTA_GIOVA": str(ROOT)})
        self.assertTrue(lives(seen["run"]) and lives(seen["child"]))
        started = time.monotonic()
        her.stop()
        self.assertLess(time.monotonic() - started, 0.2)              # the window does not wait
        her.worker.join(15)
        self.assertTrue((self.folder / "apps/chat/asked.txt").exists())
        self.assertFalse(lives(seen["run"]) or lives(seen["child"]))

    def test_one_that_does_not_listen_is_ended_all_the_same(self):
        her = self.service("deaf")
        with mock.patch.object(service, "GOODBYE", 1):
            her.start()
            self.assertTrue(wait(lambda: her.state == service.READY), self.heard)
            seen = self.seen()
            self.end(her)
        self.assertFalse(lives(seen["run"]) or lives(seen["child"]))

    def test_a_failure_says_the_last_line_and_can_be_tried_again(self):
        her = self.service("fails")
        her.start()
        self.assertTrue(wait(lambda: her.state == service.FAILED))
        self.assertEqual((her.sentence, her.detail), ("Anitta could not start.", "Missing the engine."))
        wait(lambda: len(self.heard) == 2)
        run = self.folder / "apps/chat/run.mjs"
        run.write_text(run.read_text(encoding="utf-8").replace("'fails'", "''"), encoding="utf-8")
        her.start()
        self.assertTrue(wait(lambda: her.state == service.READY), self.heard)

    def test_one_that_runs_already_is_used_and_not_ended(self):
        her = self.service()
        outside = subprocess.Popen([sys._base_executable, str(self.folder / "apps/chat/run.mjs")],
                                   stdout=subprocess.DEVNULL, creationflags=service.NO_WINDOW)
        try:
            self.assertTrue(wait(her.answers))
            her.start()
            self.assertTrue(wait(lambda: her.state == service.READY))
            self.assertIsNone(her.process)
            self.end(her)
            self.assertIsNone(outside.poll())
            self.assertFalse((self.folder / "apps/chat/asked.txt").exists())
        finally:
            subprocess.run(["taskkill", "/PID", str(outside.pid), "/T", "/F"], capture_output=True,
                           creationflags=service.NO_WINDOW)
            outside.wait(10)

    def test_another_program_at_her_address_is_said(self):
        her = self.service()
        with socket.socket() as other:
            other.bind(("127.0.0.1", self.port))
            other.listen()
            her.start()
            self.assertTrue(wait(lambda: her.state == service.FAILED))
        self.assertIn("Another program uses", her.sentence)
        self.assertFalse((self.folder / "apps/chat/seen.json").exists())

    def test_nothing_is_left_when_giova_is_ended_by_force(self):
        her = self.service()
        code = textwrap.dedent("""
            import os, sys, time; sys.path.insert(0, {root!r})
            from pathlib import Path
            from pyqtgraph.Qt import QtCore
            from eeg.ui.anitta import service, setup
            app = QtCore.QCoreApplication([])
            made = setup.Setup(Path({folder!r}), Path({folder!r}), Path(sys._base_executable), None)
            her = service.Service(made, Path({folder!r}) / "log2", {address!r}, gate="")
            print(os.getpid(), flush=True)          # python.exe of a venv is only the parent of the real one
            her.start()
            time.sleep(60)
        """).format(root=str(ROOT), folder=str(self.folder), address=her.address)
        giova = subprocess.Popen([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, text=True,
                                 creationflags=service.NO_WINDOW)
        self.addCleanup(giova.stdout.close)
        real = int(giova.stdout.readline())
        self.assertTrue(wait(her.answers, 30))
        seen = self.seen()
        os.kill(real, signal.SIGTERM)               # at once and without a word, on Windows
        giova.wait(10)
        self.assertTrue(wait(lambda: not lives(seen["run"]) and not lives(seen["child"]), 10))

    def test_the_last_words_of_a_log(self):
        for text, words in (("CUDA0 buffer\nError: No GPU memory.\n    at x (y:1)\n\nNode.js v22", "No GPU memory."),
                            ("one\ntwo\n", "two"), ("", "")):
            self.assertEqual(service.last_words(self.put("log.txt", text)), words)
        self.assertEqual(service.last_words(self.folder / "none"), "")


if __name__ == "__main__":
    unittest.main()
