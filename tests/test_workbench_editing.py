"""Editing a pipeline on the sheet: several blocks at once, the clipboard, undo, the block search, number boxes,
and what the time-frequency maps say they are measured against.

Run: .venv/Scripts/python -m unittest discover -s tests -p "test_*.py"
"""
import os
from pathlib import Path
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("_MNE_FAKE_HOME_DIR", str(ROOT / "tests" / ".tmp"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import numpy as np  # noqa: E402
from pyqtgraph.Qt import QtCore, QtGui, QtTest, QtWidgets  # noqa: E402

from eeg.core import epochs as ep  # noqa: E402
from eeg.pipeline import REGISTRY, Graph, compute, literature, templates  # noqa: E402
from eeg.pipeline.data import Epochs  # noqa: E402
from eeg.ui.workbench import WorkbenchPage  # noqa: E402
from eeg.ui.workbench import canvas as cv  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
CTRL = QtCore.Qt.KeyboardModifier.ControlModifier
SHIFT = QtCore.Qt.KeyboardModifier.ShiftModifier


def wires(graph):
    return sorted((w.source, w.output, w.target, w.input) for w in graph.wires)


def shape(graph, node_ids):
    """The blocks and the wires among them without their ids: what a copy must keep."""
    order = {n: k for k, n in enumerate(node_ids)}
    return ([(graph.nodes[n].type, graph.nodes[n].label, graph.params(n)) for n in node_ids],
            sorted((order[w.source], w.output, order[w.target], w.input) for w in graph.wires
                   if w.source in order and w.target in order))


def mouse(kind, canvas, point, button, buttons, modifiers=QtCore.Qt.KeyboardModifier.NoModifier):
    """One mouse event as Qt sends it to the sheet."""
    view = canvas.viewport()
    event = QtGui.QMouseEvent(kind, QtCore.QPointF(point), QtCore.QPointF(view.mapToGlobal(point)), button, buttons,
                              modifiers)
    {QtCore.QEvent.Type.MouseButtonPress: canvas.mousePressEvent, QtCore.QEvent.Type.MouseMove: canvas.mouseMoveEvent,
     QtCore.QEvent.Type.MouseButtonRelease: canvas.mouseReleaseEvent}[kind](event)


class EditingTests(unittest.TestCase):
    def setUp(self):
        self.page = WorkbenchPage()
        self.page.set_graph(templates.csp_lda("a.fif"))
        self.canvas = self.page.canvas
        self.graph = self.page.graph
        self.page.resize(1300, 800)
        self.page.show()
        self.canvas.setFocus()
        app.processEvents()

    def tearDown(self):
        self.page.modified = False
        self.page.close()

    RIGHT = QtCore.Qt.MouseButton.RightButton

    def right_drag(self, start, end, modifiers=QtCore.Qt.KeyboardModifier.NoModifier):
        kinds, none = QtCore.QEvent.Type, QtCore.Qt.MouseButton.NoButton
        mouse(kinds.MouseButtonPress, self.canvas, start, self.RIGHT, self.RIGHT, modifiers)
        for k in (0.3, 1.0):
            here = start + QtCore.QPoint(int((end - start).x() * k), int((end - start).y() * k))
            mouse(kinds.MouseMove, self.canvas, here, none, self.RIGHT, modifiers)
        mouse(kinds.MouseButtonRelease, self.canvas, end, self.RIGHT, none, modifiers)

    def menus(self, reason=QtGui.QContextMenuEvent.Reason.Mouse, at=QtCore.QPoint(5, 5)):
        """How many menus a context-menu event opens."""
        shown = []
        self.canvas.open_menu = lambda *a: shown.append(a)
        self.canvas.contextMenuEvent(QtGui.QContextMenuEvent(reason, at, self.canvas.mapToGlobal(at)))
        return len(shown)

    def test_the_right_button_dragged_selects_and_clicked_opens_the_menu(self):
        cards = [self.canvas.cards[n] for n in ("load1", "filter1")]
        box = [self.canvas.mapFromScene(c.sceneBoundingRect()).boundingRect() for c in cards]
        start, end = box[0].topLeft() - QtCore.QPoint(12, 12), box[1].center()
        before = {n: c.pos() for n, c in self.canvas.cards.items()}
        view = self.canvas.view_state()
        self.right_drag(start, end)
        self.assertEqual(set(self.canvas.selected_blocks()), {"load1", "filter1"})
        self.assertEqual(self.menus(), 0)                       # its release opens no menu
        self.assertEqual({n: c.pos() for n, c in self.canvas.cards.items()}, before)
        self.assertEqual(self.canvas.view_state(), view)        # neither blocks nor the sheet moved
        lda = self.canvas.mapFromScene(self.canvas.cards["lda1"].sceneBoundingRect()).boundingRect()
        self.right_drag(lda.topLeft() - QtCore.QPoint(8, 8), lda.center(), CTRL)
        self.assertEqual(set(self.canvas.selected_blocks()), {"load1", "filter1", "lda1"})   # Ctrl adds
        # a press and release in place: the menu, and the selection it is for is kept
        here = box[0].center()
        self.right_drag(here, here)
        self.assertEqual(self.menus(at=here), 1)
        self.assertEqual(set(self.canvas.selected_blocks()), {"load1", "filter1", "lda1"})
        self.assertEqual(self.menus(QtGui.QContextMenuEvent.Reason.Keyboard), 1)

    def test_where_the_menu_is_asked_for_at_the_press_it_waits_for_the_release(self):
        kinds, none = QtCore.QEvent.Type, QtCore.Qt.MouseButton.NoButton
        for drag, menus in ((60, 0), (0, 1)):                   # Linux: press, menu event, move, release
            here = QtCore.QPoint(30, 30)
            mouse(kinds.MouseButtonPress, self.canvas, here, self.RIGHT, self.RIGHT)
            self.assertEqual(self.menus(at=here), 0)
            end = here + QtCore.QPoint(drag, drag)
            mouse(kinds.MouseMove, self.canvas, end, none, self.RIGHT)
            shown = []
            self.canvas.open_menu = lambda *a: shown.append(a)
            mouse(kinds.MouseButtonRelease, self.canvas, end, self.RIGHT, none)
            self.assertEqual(len(shown), menus)

    def test_a_long_pipeline_stands_in_lines_and_tidy_up_places_blocks_anew(self):
        faster = literature.faster()
        order = faster.order()
        places = {n: faster.nodes[n].position for n in order}
        lines = sorted({y for _, y in places.values()})
        self.assertEqual(len(lines), 2)
        # ten blocks: broken where the recording is cut into trials
        self.assertEqual(faster.nodes[next(n for n in order if places[n][1] == lines[1])].type, "epochs")
        self.assertEqual(templates.csp_lda().nodes["load1"].position[1],
                         templates.csp_lda().nodes["cross_validate1"].position[1])        # short ones: one line
        self.page.resize(2100, 900)                                  # five blocks or more fit side by side
        self.page.set_graph(faster)
        app.processEvents()
        canvas = self.canvas
        for n, k in zip(order, range(20)):                           # one long tail, as it was before
            canvas.cards[n].setPos(220 * k, 40)
        canvas.moved.emit()
        tail = {n: canvas.graph.nodes[n].position for n in order}
        wired = wires(canvas.graph)
        self.key(QtCore.Qt.Key.Key_T, QtCore.Qt.KeyboardModifier.NoModifier)
        tidied = {n: canvas.graph.nodes[n].position for n in order}
        self.assertEqual(len({y for _, y in tidied.values()}), 2)
        self.assertEqual({n: (c.pos().x(), c.pos().y()) for n, c in canvas.cards.items()}, tidied)
        self.assertEqual(wires(canvas.graph), wired)
        boxes = [c.sceneBoundingRect() for c in canvas.cards.values()]
        self.assertFalse(any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[:i]))
        # the wire to the next line passes no block
        back = [w for w in canvas.scene().items() if isinstance(w, cv.WireItem)
                and w.target.scenePos().x() < w.source.scenePos().x()]
        self.assertEqual(len(back), 1)
        for card in canvas.cards.values():
            body = QtCore.QRectF(card.pos(), QtCore.QSizeF(cv.WIDTH, card.height)).adjusted(1, 1, -1, -1)
            self.assertFalse(any(body.contains(back[0].path().pointAtPercent(k / 400)) for k in range(401)))
        self.assertFalse(canvas.tidy())                              # tidy already: nothing to do, nothing to undo
        canvas.undo()
        self.assertEqual({n: canvas.graph.nodes[n].position for n in order}, tail)
        canvas.select_blocks(order[3:5])                             # two selected: only those
        canvas.cards[order[4]].setPos(900, 700)
        canvas.moved.emit()
        self.assertTrue(canvas.tidy())
        self.assertEqual(canvas.graph.nodes[order[4]].position, (tail[order[3]][0] + 220, 40))
        self.assertEqual(canvas.graph.nodes[order[5]].position, tail[order[5]])

    def test_lines_break_where_the_data_change_and_hold_every_column(self):
        from eeg.pipeline.graph import _lines
        for n in range(1, 40):
            for per_line in (1, 4, 6):
                lines = _lines(["raw"] * (n // 2) + ["epochs"] * (n - n // 2), per_line)
                self.assertEqual([k for a, b in lines for k in range(a, b)], list(range(n)))
                self.assertTrue(all(0 < b - a <= per_line for a, b in lines))
                self.assertEqual(len(lines), -(-n // per_line))
        self.assertEqual(_lines(["raw"] * 3 + ["epochs"] * 5, 6), [(0, 3), (3, 8)])

    def test_a_result_no_block_takes_is_a_ring_and_draws_no_wire(self):
        ica = self.canvas.add_block("ica")
        cleaned, components = self.canvas.cards[ica].outputs
        self.assertFalse(cleaned.only_shown)
        self.assertTrue(components.only_shown)
        self.assertIn("No block takes it", components.toolTip())
        said = []
        self.canvas.message.connect(said.append)
        self.canvas.fit()
        point = self.canvas.mapFromScene(components.scenePos())
        left = QtCore.Qt.MouseButton.LeftButton
        mouse(QtCore.QEvent.Type.MouseButtonPress, self.canvas, point, left, left)
        self.assertIsNone(self.canvas._drag)
        self.assertEqual(self.canvas.selected_blocks(), [ica])
        self.assertIn("look at", said[-1])

    def key(self, key, modifiers=CTRL):
        QtTest.QTest.keyClick(self.canvas, key, modifiers)
        app.processEvents()

    def test_the_whole_pipeline_copied_and_pasted_keeps_settings_names_and_wires(self):
        blocks = list(self.graph.nodes)
        self.graph.nodes[blocks[1]].label = "My filter"
        self.graph.set("csp1", n_components=2)
        self.canvas.note_change()
        before = shape(self.graph, blocks)
        self.key(QtCore.Qt.Key.Key_A)
        self.assertEqual(self.canvas.selected_blocks(), blocks)
        self.key(QtCore.Qt.Key.Key_C)
        self.key(QtCore.Qt.Key.Key_V)
        added = self.canvas.selected_blocks()
        self.assertEqual(len(added), len(blocks))
        self.assertFalse(set(added) & set(blocks))
        self.assertEqual(shape(self.graph, added), before)
        self.assertEqual(shape(self.graph, blocks), before)
        # nothing joins the copy to the original, and it does not lie on top of it
        self.assertFalse([w for w in self.graph.wires if (w.source in added) != (w.target in added)])
        self.assertFalse([n for n in added for m in blocks if self.canvas.cards[n].sceneBoundingRect().intersects(
            self.canvas.cards[m].sceneBoundingRect())])
        self.canvas.settle()                                     # and both are in view
        seen = self.canvas.mapToScene(self.canvas.viewport().rect()).boundingRect()
        self.assertTrue(all(seen.contains(card.pos()) for card in self.canvas.cards.values()))
        self.assertTrue(self.page.modified)
        # a copy is its own: its settings leave the original's alone
        copy = next(n for n in added if self.graph.nodes[n].type == "csp")
        self.graph.set(copy, n_components=3)
        self.assertEqual(self.graph.params("csp1")["n_components"], 2)

    def test_pasted_into_another_tab(self):
        blocks = list(self.graph.nodes)[:3]
        before = shape(self.graph, blocks)
        self.canvas.select_blocks(blocks)
        self.canvas.copy_selected()
        self.page.new_tab(graph=Graph("other"))
        other = self.page.graph
        self.assertIsNot(other, self.graph)
        added = self.page.canvas.paste()
        self.assertEqual(shape(other, added), before)
        self.assertEqual(len(other.nodes), 3)

    def test_what_is_copied_is_as_it_was_then_and_nothing_else_on_the_clipboard_is_pasted(self):
        self.canvas.select_blocks(["csp1"])
        self.canvas.copy_selected()
        was = self.graph.params("csp1")["n_components"]
        self.graph.set("csp1", n_components=was + 2)
        self.assertEqual(self.graph.params(self.canvas.paste()[0])["n_components"], was)
        QtWidgets.QApplication.clipboard().setText("some text")
        count = len(self.graph.nodes)
        self.assertFalse(self.canvas.can_paste())
        self.assertEqual(self.canvas.paste(), [])
        said = []
        self.canvas.message.connect(said.append)
        for broken in ('{"nodes": [{"type": "no such block"}]}}', '{"nodes": [', "[]}", '{"wires": 3}}'):
            QtWidgets.QApplication.clipboard().setText(cv.PIECE_MARK + broken)
            self.assertEqual(self.canvas.paste(), [], broken)
            self.assertIn("Cannot paste", said.pop(), broken)
        self.assertEqual(len(self.graph.nodes), count)

    def test_cut_duplicate_and_undo_back_to_the_start_and_forward_again(self):
        start, first = wires(self.graph), list(self.graph.nodes)
        self.canvas.select_blocks(first[:2])
        self.key(QtCore.Qt.Key.Key_D)
        self.assertEqual(len(self.graph.nodes), len(first) + 2)
        self.key(QtCore.Qt.Key.Key_A)
        self.key(QtCore.Qt.Key.Key_X)
        self.assertEqual(len(self.graph.nodes), 0)
        self.assertEqual(len([i for i in self.canvas.scene().items() if isinstance(i, cv.NodeItem)]), 0)
        self.key(QtCore.Qt.Key.Key_Z)
        self.assertEqual(len(self.graph.nodes), len(first) + 2)
        self.key(QtCore.Qt.Key.Key_Z)
        self.assertEqual(list(self.graph.nodes), first)
        self.assertEqual(wires(self.graph), start)
        self.assertEqual(len([i for i in self.canvas.scene().items() if isinstance(i, cv.WireItem)]), len(start))
        self.assertFalse(self.canvas.undo())                    # nothing before the pipeline as it was opened
        self.key(QtCore.Qt.Key.Key_Y)
        self.assertEqual(len(self.graph.nodes), len(first) + 2)
        self.key(QtCore.Qt.Key.Key_Z, CTRL | SHIFT)
        self.assertEqual(len(self.graph.nodes), 0)
        self.assertFalse(self.canvas.redo())

    def test_undo_takes_back_a_setting_a_move_and_a_wire(self):
        self.canvas.select("csp1")
        field = self.page.inspector.fields["n_components"]
        was = self.graph.params("csp1")["n_components"]
        for value in (was + 1, was + 2, was + 3):               # typed or clicked in one go: one step back
            field.widget.setValue(value)
        self.assertEqual(self.graph.params("csp1")["n_components"], was + 3)
        self.assertTrue(self.canvas.undo())
        self.assertEqual(self.graph.params("csp1")["n_components"], was)
        self.assertEqual(self.canvas.selected(), "csp1")
        self.assertEqual(self.page.inspector.fields["n_components"].widget.value(), was)     # the panel says so too
        card = self.canvas.cards["csp1"]
        place = card.pos()
        card.setPos(place + QtCore.QPointF(150, 60))
        self.page._moved()
        self.canvas.undo()
        self.assertLess((self.canvas.cards["csp1"].pos() - place).manhattanLength(), 1)
        before = wires(self.graph)
        self.canvas.select_blocks(["csp1"])
        self.canvas.delete_selected()
        self.assertNotEqual(wires(self.graph), before)
        self.canvas.undo()
        self.assertEqual(wires(self.graph), before)

    def test_an_edit_after_undo_forgets_what_was_undone_and_a_new_pipeline_starts_afresh(self):
        self.canvas.add_block("psd")
        self.canvas.undo()
        self.canvas.add_block("fft")
        self.assertFalse(self.canvas.redo())
        self.page.set_graph(Graph("empty"))
        self.assertFalse(self.page.canvas.undo())

    def test_the_right_click_keeps_several_blocks_selected_and_acts_on_them_all(self):
        chosen = list(self.graph.nodes)[:3]
        self.canvas.fit()
        self.canvas.select_blocks(chosen)
        point = self.canvas.mapFromScene(self.canvas.cards[chosen[1]].sceneBoundingRect().center())
        viewport = self.canvas.viewport()
        press = QtGui.QMouseEvent(QtCore.QEvent.Type.MouseButtonPress, QtCore.QPointF(point),
                                  QtCore.QPointF(viewport.mapToGlobal(point)), QtCore.Qt.MouseButton.RightButton,
                                  QtCore.Qt.MouseButton.RightButton, QtCore.Qt.KeyboardModifier.NoModifier)
        QtWidgets.QApplication.sendEvent(viewport, press)
        menu = self.canvas.menu_at(point)
        self.assertEqual(self.canvas.selected_blocks(), chosen)
        delete = next(a for a in menu.actions() if a.text().startswith("Delete"))
        self.assertIn("3", delete.text())
        delete.trigger()
        self.assertFalse(set(chosen) & set(self.graph.nodes))
        # on a block outside the selection it is about that one
        rest = list(self.graph.nodes)
        self.canvas.select_blocks(rest[:2])
        self.canvas.menu_at(self.canvas.mapFromScene(self.canvas.cards[rest[-1]].sceneBoundingRect().center()))
        self.assertEqual(self.canvas.selected_blocks(), rest[-1:])

    def test_undo_right_after_choosing_from_a_list_in_the_settings(self):
        self.canvas.select("filter1")
        design = self.page.inspector.fields["design"].widget
        was = design.currentText()
        design.setFocus()
        design.setCurrentIndex((design.currentIndex() + 1) % design.count())
        self.assertNotEqual(self.graph.params("filter1")["design"], was)
        QtTest.QTest.keyClick(design, QtCore.Qt.Key.Key_Z, CTRL)
        self.assertEqual(self.graph.params("filter1")["design"], was)

    def test_each_tab_has_an_undo_of_its_own(self):
        self.canvas.add_block("psd")
        first = self.page.sheet
        self.page.new_tab(graph=Graph("other"))
        self.page.canvas.add_block("load")
        self.page.activate(first)
        self.assertTrue(self.page.canvas.undo())
        self.assertNotIn("psd", [n.type for n in self.page.graph.nodes.values()])
        self.assertEqual(len(self.page.sheets[-1].graph.nodes), 1)

    def test_the_keys_belong_to_a_text_field_while_typing_in_it(self):
        self.canvas.select("csp1")
        name = self.page.block_search
        name.setFocus()
        name.setText("abc")
        QtTest.QTest.keyClick(name, QtCore.Qt.Key.Key_A, CTRL)
        self.assertEqual(name.selectedText(), "abc")
        self.assertEqual(self.canvas.selected_blocks(), ["csp1"])


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.page = WorkbenchPage()
        self.page.set_graph(Graph("t"))

    def shown(self):
        found = []

        def walk(item):
            if item.isHidden():
                return
            kind = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
            if kind:
                found.append(kind)
            for k in range(item.childCount()):
                walk(item.child(k))
        for i in range(self.page.palette.topLevelItemCount()):
            walk(self.page.palette.topLevelItem(i))
        return found

    def test_blocks_are_found_by_name_setting_and_purpose(self):
        everything = self.shown()
        self.assertEqual(set(everything), {t for t in REGISTRY if t in everything})
        for text, wanted in (("ERD", "erd"), ("alpha", "band_power"), ("notch", "filter"), ("welch", "psd"),
                             ("blink", "ica"), ("MU beta", "erd")):
            self.page.block_search.setText(text)
            self.assertIn(wanted, self.shown(), text)
            self.assertLess(len(self.shown()), len(everything), text)
        self.page.block_search.setText("zzzz")
        self.assertEqual(self.shown(), [])
        self.page.block_search.clear()
        self.assertEqual(self.shown(), everything)

    def test_the_other_names_belong_to_blocks_there_are(self):
        from eeg.ui.help_blocks import ALSO
        self.assertLessEqual(set(ALSO), set(REGISTRY))

    def test_enter_adds_the_block_named_so_before_one_that_mentions_it(self):
        for text, wanted in (("filter", "filter"), ("erd", "erd"), ("welch", "psd"), ("alpha", "band_power"),
                             ("spectrogram", "erd"), ("lda", "lda"), ("csp", "csp")):
            self.page.block_search.setText(text)
            self.page.block_search.returnPressed.emit()
            added = list(self.page.graph.nodes.values())[-1]
            self.assertEqual(added.type, wanted, text)
        count = len(self.page.graph.nodes)
        self.page.block_search.setText("zzzz")
        self.page.block_search.returnPressed.emit()
        self.assertEqual(len(self.page.graph.nodes), count)


class NumberBoxTests(unittest.TestCase):
    def test_a_point_is_a_point_on_a_turkish_windows(self):
        from eeg.ui.widgets import NoScrollIntBox, NoScrollSpinBox
        from eeg.ui.workbench.inspector import NumberBox
        before = QtCore.QLocale()
        QtCore.QLocale.setDefault(QtCore.QLocale(QtCore.QLocale.Language.Turkish, QtCore.QLocale.Country.Turkey))
        try:
            for kind in (NoScrollSpinBox, NumberBox):
                for typed, value in (("9.6", 9.6), ("9,6", 9.6), ("-0,5", -0.5), ("1250.5", 1250.5)):
                    box = kind()
                    box.setRange(-10000, 10000)
                    box.setDecimals(3)
                    box.setSuffix(" s")
                    box.show()
                    box.selectAll()
                    QtTest.QTest.keyClicks(box.lineEdit(), typed)
                    QtTest.QTest.keyClick(box, QtCore.Qt.Key.Key_Return)
                    self.assertAlmostEqual(box.value(), value, msg="{} in {}".format(typed, kind.__name__))
                    self.assertNotIn(",", box.text())
            whole = NoScrollIntBox()
            whole.setRange(0, 100000)
            whole.setValue(12500)
            self.assertEqual(whole.text(), "12500")
        finally:
            QtCore.QLocale.setDefault(before)

    def test_every_number_box_of_the_program_is_one_of_these(self):
        import re
        for path in (ROOT / "eeg" / "ui").rglob("*.py"):
            for line in path.read_text(encoding="utf-8").splitlines():
                if re.search(r"QtWidgets\.Q(Double)?SpinBox\(\)", line):
                    self.fail("{}: {}".format(path.name, line.strip()))


def two_conditions(fs=128, n=12, drop=0.5):
    """Trials from -2 to 3 s whose 10 Hz rhythm loses `drop` of its power in `imagery` after time zero."""
    rng = np.random.default_rng(0)
    t = np.arange(-2 * fs, 3 * fs) / fs
    labels = ["rest", "imagery"] * n
    data = [np.stack([10 * np.sin(2 * np.pi * 10 * t + rng.uniform(0, 6.28)) *
                      np.where((t > 0) & (label == "imagery"), np.sqrt(1 - drop), 1.0)]) for label in labels]
    return Epochs(np.array(data) + rng.normal(0, 0.01, (2 * n, 1, t.size)), fs, ["C3"], labels, -2.0,
                  list(range(1, 2 * n + 1)))


class ReferenceSaidTests(unittest.TestCase):
    def settings(self, **changes):
        return ep.EpochSettings(**{**dict(tmin=-2.0, tmax=3.0, baseline=[-1.0, 0.0], active=[0.5, 2.5]), **changes})

    def test_the_seconds_are_said_and_a_baseline_the_event_reaches_into(self):
        said = ep.reference_text(self.settings())
        self.assertIn("ERD baseline: -1 to 0 s", said)
        self.assertIn("up to 0.5 s of signal from after the event", said)
        self.assertIn("ends by -0.5 s", said)
        self.assertEqual(ep.reference_text(self.settings(baseline=[-1.5, -0.5])),
                         "ERD baseline: -1.5 to -0.5 s of each trial.")
        self.assertEqual(ep.reference_text(self.settings(window=0.25, smooth=0.0, baseline=[-1.0, -0.13])),
                         "ERD baseline: -1 to -0.13 s of each trial.")
        # a baseline inside the trial, before the cue the active window waits for
        later = dict(tmin=0.0, tmax=7.0, baseline=[0.5, 1.5], active=[2.5, 4.5])
        self.assertEqual(ep.reference_text(self.settings(**later)), "ERD baseline: 0.5 to 1.5 s of each trial.")
        self.assertIn("in the active window", ep.reference_text(self.settings(**{**later, "active": [1.75, 4.5]})))

    def test_the_warning_is_true_of_the_numbers(self):
        """The rhythm loses half its power: read against a baseline the event leaks into it is less than half."""
        def erd(baseline):
            result = compute.time_frequency(two_conditions(), channels=["C3"], baseline=baseline, active=[1.0, 2.0])
            tf = result.tf[0]
            rows = (tf.freqs >= 8) & (tf.freqs <= 13)
            during = (tf.times >= 1.0) & (tf.times <= 2.0)
            power = tf.power["imagery"][:, rows][:, :, during].mean()
            base = tf.baseline["imagery"][:, rows].mean()
            return 100 * (power - base) / base
        near, clear = erd([-1.0, 0.0]), erd([-1.5, -0.5])
        self.assertAlmostEqual(clear, -50, delta=0.5)
        self.assertGreater(near, clear + 1)

    def test_a_reference_condition_is_named_and_the_map_of_itself_says_so(self):
        settings = self.settings(baseline_mode=ep.CONDITION, reference="rest")
        self.assertEqual(ep.reference_text(settings, ("imagery",)), "Reference: rest, 0.5 to 2.5 s.")
        self.assertIn("This is the reference condition itself", ep.reference_text(settings, ("rest",)))
        self.assertIn("rest is the reference condition itself", ep.reference_text(settings, ("rest", "imagery")))

    def test_the_maps_say_it_where_it_applies(self):
        from eeg.ui.workbench.previews import TF_KINDS, TFPreview
        result = compute.time_frequency(two_conditions(), channels=["C3"], baseline_mode=ep.CONDITION)
        self.addCleanup(setattr, TFPreview, "kind", TFPreview.kind)
        preview = TFPreview(result)
        kinds = [k[1] for k in TF_KINDS]
        preview.kind_box.setCurrentIndex(kinds.index(ep.ERD_MAP))
        preview.condition.setCurrentIndex(result.conditions.index("rest"))
        self.assertIn("Reference: rest, 0.5 to 2.5 s. This is the reference condition itself", preview.caption.text())
        preview.condition.setCurrentIndex(result.conditions.index("imagery"))
        self.assertIn("Reference: rest", preview.caption.text())
        self.assertNotIn("itself", preview.caption.text())
        preview.kind_box.setCurrentIndex(kinds.index(ep.AMPLITUDE_MAP))
        self.assertNotIn("Reference", preview.caption.text())
        for k in range(preview.view_box.count()):                # every other view of ERD says it as well
            preview.kind_box.setCurrentIndex(kinds.index(ep.ERD_MAP))
            preview.view_box.setCurrentIndex(k)
            if "Scalp" not in preview.caption.text():
                self.assertIn("Reference: rest", preview.caption.text(), preview.view_box.currentText())

    def test_the_settings_stand_in_a_group_of_their_own_under_their_new_name(self):
        page = WorkbenchPage()
        page.set_graph(Graph("t"))
        erd = page.canvas.add_block("erd")
        page.canvas.select(erd)
        inspector = page.inspector
        self.assertEqual(inspector.fields["baseline"].label, "ERD baseline (s)")
        self.assertEqual([h[3] for h in inspector.headings], ["ERD / ERS", "ERD / ERS"])
        form, heading, under, _ = inspector.headings[0]
        self.assertEqual([p.name for p in under], ["baseline", "active"])
        rows = [form.itemAt(k, QtWidgets.QFormLayout.ItemRole.FieldRole) for k in range(form.rowCount())]
        order = [row.widget() for row in rows if row is not None]
        self.assertLess(order.index(inspector.fields["method"]), order.index(inspector.fields["baseline"]))
        # a file saved before keeps its baseline: the key is the same
        self.assertEqual(Graph.from_dict(page.graph.to_dict()).params(erd)["baseline"], [-1.0, 0.0])


class ReferenceChannelTests(unittest.TestCase):
    def test_the_channel_everything_was_referenced_to_counts_again_after_another_reference(self):
        """Fz as the only reference is flat, so not measured; the average of all as reference gives it a signal."""
        from test_epochs import lateralised
        raw = lateralised()
        names = list(raw.channel_names)
        referenced = compute.rereference(raw, "channels", [names[0]])
        self.assertEqual(referenced.reference, names[0])
        label = raw.events.unique_labels()[0]
        trials = compute.cut_epochs(referenced, conditions=[label], tmin=0.0, tmax=2.0)
        self.assertEqual(trials.unmeasured, [names[0]])
        again = compute.rereference_trials(trials, "average")
        self.assertEqual((again.unmeasured, again.reference), ([], ""))
        self.assertGreater(np.ptp(again.data[:, 0]), 0)
        # a channel that was switched off is still not measured, whatever the reference
        trials.unmeasured = [names[0], names[1]]
        self.assertEqual(compute.rereference_trials(trials, "average").unmeasured, [names[1]])


if __name__ == "__main__":
    unittest.main()
