"""Reports as Markdown notes: every word arrives as it was written, a note never takes another's place, and what is
written stays in the vault's folder."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest import mock
from urllib.parse import unquote

os.environ["QT_QPA_PLATFORM"] = "offscreen"
ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("_MNE_FAKE_HOME_DIR", str(ROOT / "tests" / ".tmp"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import numpy as np  # noqa: E402
from PySide6 import QtGui, QtWidgets  # noqa: E402

from eeg.core import obsidian  # noqa: E402
from eeg.pipeline import Graph  # noqa: E402
from eeg.ui import obsidian as window  # noqa: E402
from eeg.ui.preferences import set_setting, setting, user_settings  # noqa: E402
from eeg.ui.workbench.report import Report, ask_path  # noqa: E402
from test_epochs import lateralised, scratch  # noqa: E402
from test_pipeline import save_fif  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
WHEN = datetime(2026, 12, 31, 5, 7)


def make_vault(folder, name="Lab ğ notes"):
    vault = Path(folder) / name
    (vault / ".obsidian").mkdir(parents=True)
    return vault


def shown(markdown):
    """What a reader of Markdown sees: Qt's own (CommonMark and tables) as plain text."""
    document = QtGui.QTextDocument()
    document.setMarkdown(markdown)
    return document.toPlainText()


class WordsTests(unittest.TestCase):
    def test_words_are_shown_letter_for_letter(self):
        for words in ("a*b*c and _d_ and `e`", "[x](y) ![z](w) [[link]]", "# not a heading", "- not a list",
                      "+ nor this", "12. nor a number", "3) nor this", "> no quote", "<b>no html</b>", "a | b",
                      "C:\\Data\\s_01_x.mat", "~~stays~~", "p < 0.05, κ = 0.56 · ± 8.9%", "=== no line"):
            self.assertEqual(shown(obsidian.text(words)).strip(), words)

    def test_what_only_obsidian_reads_is_escaped_too(self):
        self.assertEqual(obsidian.text("#tag $x$ ==y== %%z%% ^id"), r"\#tag \$x\$ \=\=y\=\= \%\%z\%\% \^id")
        self.assertEqual(obsidian.text("trial_id"), "trial_id")            # an underscore in a word is a letter

    def test_a_cell_stays_one_cell(self):
        table = "| {} | {} |\n| --- | --- |\n| {} | {} |".format(
            *map(obsidian.cell, ("A|B", "", "two\nlines", "`x|y`")))
        self.assertEqual(len(table.splitlines()), 3)
        for line in table.splitlines():
            self.assertEqual(len(re.findall(r"(?<!\\)\|", line)), 3)

    def test_code_with_backticks_does_not_end_early(self):
        self.assertTrue(obsidian.fenced("a\n```\nb").startswith("````\n"))
        self.assertTrue(obsidian.fenced("{}").startswith("```\n"))

    def test_properties_are_json_values_which_yaml_reads(self):
        said = obsidian.front_matter({"title": 'A: "b" # c', "n": 0.785, "ok": True, "of": ["x: y", None]})
        self.assertEqual(said.splitlines(), ["---", 'title: "A: \\"b\\" # c"', "n: 0.785", "ok: true", "of:",
                                             '  - "x: y"', "  - null", "---"])


class VaultTests(unittest.TestCase):
    def test_the_vaults_obsidian_knows_and_only_those_that_are_there(self):
        with scratch() as folder:
            old, new = make_vault(folder, "Old"), make_vault(folder, "New")
            listed = folder / "obsidian.json"
            listed.write_text(json.dumps({"vaults": {"a": {"path": str(old), "ts": 1}, "b": {"path": str(new), "ts": 2},
                                                     "c": {"path": str(folder / "gone"), "ts": 3}}}), encoding="utf-8")
            self.assertEqual(obsidian.vaults(listed), [str(new), str(old)])
            for broken in ("", "[]", '{"vaults": []}', '{"vaults": {"a": 1}}', '{"vaults": {"a": {}}}'):
                listed.write_text(broken, encoding="utf-8")
                self.assertEqual(obsidian.vaults(listed), [])
            self.assertEqual(obsidian.vaults(folder / "none.json"), [])

    def test_names_and_links(self):
        self.assertEqual(obsidian.note_name('CSP + LDA: a/b [x] #1 | "y"?'), "CSP + LDA a b x 1 y")
        self.assertEqual(obsidian.note_name(" .. "), "Report")
        with scratch() as folder:
            first = obsidian.new_note(folder, "A", WHEN)
            self.assertEqual(first.name, "A 2026-12-31 05.07.md")
            first.write_text("mine", encoding="utf-8")
            self.assertEqual(obsidian.new_note(folder, "A", WHEN).name, "A 2026-12-31 05.07 (2).md")
            link = obsidian.open_link(folder / "Ölçüm & a+b.md")
            self.assertTrue(link.isascii() and "&" not in link and " " not in link)
            self.assertEqual(Path(unquote(link.split("path=")[1])), (folder / "Ölçüm & a+b.md").resolve())


class WindowTests(unittest.TestCase):
    def setUp(self):
        for key in ("vault", "folder", "open"):
            user_settings().remove("obsidian/" + key)
        self.addCleanup(lambda: [user_settings().remove("obsidian/" + key) for key in ("vault", "folder", "open")])

    def test_the_folder_never_leads_out_of_the_vault(self):
        for typed, used in (("GIOVA", "GIOVA"), ("Results/GIOVA", "Results/GIOVA"), ("../../x", "x"),
                            ("C:\\Windows", "C/Windows"), ("", ""), ("/a//b/", "a/b")):
            set_setting("obsidian/folder", typed)
            self.assertEqual(window.folder(), used)

    def test_connecting_and_restoring(self):
        with scratch() as folder:
            vault = make_vault(folder)
            with mock.patch.object(obsidian, "vaults", return_value=[str(vault)]):
                page = window.ObsidianSettings()
                self.assertIsNone(window.vault())
                self.assertIn("Choose a vault", page.state.text())
                page.vault.setCurrentIndex(1)
                self.assertEqual(window.vault(), vault)
                self.assertIn(str(vault / "GIOVA"), page.state.text())
                again = window.ObsidianSettings()
                self.assertEqual(again.vault.currentData(), str(vault))
                page.vault.setCurrentIndex(0)
                self.assertIsNone(window.vault())
            set_setting("obsidian/vault", str(folder / "gone"))
            self.assertIsNone(window.vault())
            with mock.patch.object(obsidian, "vaults", return_value=[]):
                page.reload()
                self.assertIn("not there now", page.state.text())

    def test_nothing_is_written_without_a_vault(self):
        with mock.patch.object(window, "connect", return_value=None):
            path, said = window.send(lambda: self.fail("no report is made"))
        self.assertIsNone(path)
        self.assertIn("no Obsidian vault", said)

    def test_a_vault_that_cannot_be_written_is_said(self):
        with scratch() as folder:
            vault = make_vault(folder)
            (vault / "GIOVA").write_text("a file, not a folder", encoding="utf-8")
            set_setting("obsidian/vault", str(vault))
            with mock.patch.object(QtWidgets.QMessageBox, "warning") as warned:
                self.assertIsNone(window.send(lambda: Report("x"))[0])
            self.assertTrue(warned.called)

    def test_a_run_becomes_a_note_with_its_figures(self):
        from eeg.ui.workbench.page import WorkbenchPage
        page = WorkbenchPage()
        try:
            with scratch() as folder:
                vault = make_vault(folder)
                set_setting("obsidian/vault", str(vault))
                self.assertIsNone(page.report_to_obsidian())                                    # nothing run yet
                graph = Graph("Left | right #1")
                graph.chain(("load", {"path": str(save_fif(lateralised(trials=20), folder))}),
                            ("epochs", {"tmin": 0.5, "tmax": 2.5}), "psd")
                page.new_tab(graph=graph)
                page.run()
                from test_workbench import wait_for_run
                wait_for_run(page)
                with mock.patch.object(window, "show_note", return_value=True) as opened:
                    first, second = page.report_to_obsidian(), page.report_to_obsidian()
                self.assertEqual(opened.call_count, 2)
                self.assertNotEqual(first, second)
                self.assertEqual(first.parent, vault / "GIOVA")
                words = first.read_text(encoding="utf-8")
                self.assertTrue(words.startswith("---\ntitle: \"Left | right #1\"\ncreated: "))
                self.assertIn('recordings:\n  - "', words)
                self.assertIn("\n# Left \\| right \\#1\n", words)
                figures = re.findall(r"!\[Figure \d+\]\((images/[^)]+)\)", words)
                self.assertGreaterEqual(len(figures), 2)
                for figure in figures:
                    self.assertFalse(QtGui.QImage(str(first.parent / unquote(figure))).isNull())
                code = re.search(r"```\n(\{.*?\n\})\n```", words, re.S)[1]
                self.assertEqual(Graph.from_dict(json.loads(code)).name, graph.name)            # opens again as it was
                set_setting("obsidian/open", False)
                with mock.patch.object(window, "show_note") as opened:
                    page.report_to_obsidian()
                self.assertFalse(opened.called)
        finally:
            page.close()

    def test_the_arrow_offers_both_and_the_button_still_saves_a_file(self):
        button, saved, sent = QtWidgets.QToolButton(), [], []
        button.clicked.connect(lambda: saved.append("click"))
        menu = window.report_menu(button, lambda: saved.append("file"), lambda: sent.append(1))
        button.click()
        self.assertEqual(saved, ["click"])
        menu.actions()[0].trigger()
        menu.actions()[1].trigger()
        self.assertEqual((saved, sent), (["click", "file"], [1]))
        with scratch() as folder:
            set_setting("obsidian/vault", str(make_vault(folder, "A & B")))
            menu.aboutToShow.emit()
            self.assertEqual(menu.actions()[1].text(), "Save to Obsidian · A && B")


class ReportTests(unittest.TestCase):
    def test_markdown_is_a_file_format_of_its_own(self):
        report = Report("T_1 *x*")
        report.heading("Results")
        report.paragraph("· one")
        report.paragraph("· two")
        report.paragraph("After")
        report.table(("Pipeline", "Mean"), [("a|b", "81.5%")])
        image = QtGui.QImage(8, 8, QtGui.QImage.Format.Format_ARGB32)
        image.fill(QtGui.QColor("red"))
        report.image(image)
        with scratch() as folder:
            path = report.save(folder / "my report.md")
            self.assertEqual(path.read_text(encoding="utf-8"),
                             "# T_1 \\*x\\*\n\n## Results\n\n- one\n- two\n\nAfter\n\n"
                             "| Pipeline | Mean |\n| --- | --- |\n| a\\|b | 81.5% |\n\n"
                             "![Figure 1](images/my%20report%2001.png)\n")
            self.assertTrue((folder / "images" / "my report 01.png").is_file())
        with mock.patch.object(QtWidgets.QFileDialog, "getSaveFileName",
                               return_value=("C:/x/r", "Markdown (*.md)")):
            self.assertEqual(ask_path(None, "C:/x/a.pdf").name, "r.md")

    def test_a_comparison_has_its_properties(self):
        from eeg.pipeline import batch
        from eeg.ui.workbench.report import comparison_report
        from eeg.pipeline import templates
        with scratch() as folder:
            path = str(save_fif(lateralised(trials=24), folder))
            graph = templates.riemann(path, "")
            graph.set(graph.sources("epochs")[0], tmin=0.5, tmax=2.5)
            result = batch.compare([graph], [path])
            facts = comparison_report(result).facts
        self.assertEqual(facts["pipelines"], [graph.name])
        self.assertTrue(np.isclose(facts["mean_accuracy"][0], result.accuracy[0, 0], atol=1e-4))
        self.assertEqual(facts["recordings"], result.subjects)


class SettingsTests(unittest.TestCase):
    def test_defaults(self):
        for key in ("vault", "folder", "open"):
            user_settings().remove("obsidian/" + key)
        self.assertEqual([setting("obsidian/" + key) for key in ("vault", "folder", "open")], ["", "GIOVA", True])


if __name__ == "__main__":
    unittest.main()
