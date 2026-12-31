"""Compare: cleaning methods judged by one classifier, the first recordings against later ones, one person left out,
and what cleaning did to a recording, before and after."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("_MNE_FAKE_HOME_DIR", str(ROOT / "tests" / ".tmp"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import numpy as np  # noqa: E402
from pyqtgraph.Qt import QtWidgets  # noqa: E402

from test_epochs import lateralised  # noqa: E402
from test_pipeline import imagery, save_fif  # noqa: E402
from test_trial_analysis import scratch  # noqa: E402
from eeg.pipeline import Runner, batch, learn, literature, provenance, templates  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def sessions(directory, people=("ann", "bob"), runs=(1, 2, 10), trials=16):
    return [save_fif(lateralised(trials=trials, seed=10 * k + r), directory, "sub-{}_run-{}_raw.fif".format(p, r))
            for k, p in enumerate(people) for r in runs]


class WhoseTests(unittest.TestCase):
    def test_whose_a_recording_is(self):
        for path, person in (("D/sub-1/ses-0/eeg/sub-1_ses-0_task-imagery_acq-R1acquisition_run-0_eeg.bdf", "sub-1"),
                             ("D/sub-07/eeg/recording.edf", "sub-07"), ("Cho2017/s01.mat", "s01"),
                             ("Cho2017/s02.mat", "s02"), ("p/S001R03.edf", "S001"), ("alice_session2.csv", "alice"),
                             ("alice/session.csv", "alice"), ("bob_2026-12-30_14-05-01.csv", "bob"),
                             ("Mary_run_1.edf", "Mary"), ("p1_raw.fif", "p1"), ("run-1.edf", "run-1")):
            self.assertEqual(batch.person_of(path), person)

    def test_a_persons_recordings_are_in_the_order_people_count(self):
        paths = ["sub-1_run-{}.edf".format(k) for k in (10, 2, 1)] + ["sub-2_run-1.edf"]
        self.assertEqual(batch.first_and_later(paths, 2), {"sub-1": ([2, 1], [0]), "sub-2": ([3], [])})
        said = batch.grouping(paths, batch.LATER, 2).split("\n")
        self.assertEqual(said[0], "sub-1: trained on sub-1_run-1, sub-1_run-2; tested on sub-1_run-10")
        self.assertIn("too few", said[1])
        self.assertEqual(batch.grouping(paths, batch.WITHIN), "")


class LaterTests(unittest.TestCase):
    def test_trained_on_the_first_tested_on_the_later(self):
        seen = []
        real = learn.fit_and_test

        def spy(model, seed, x_train, y_train, x):
            seen.append((len(y_train), len(x)))
            return real(model, seed, x_train, y_train, x)

        with scratch() as directory:
            files = sessions(directory)
            graph, _, _ = imagery(files[0])
            learn.fit_and_test = spy
            try:
                result = batch.across([graph], files[::-1], evaluation=batch.LATER, train=2)
            finally:
                learn.fit_and_test = real
            self.assertEqual(sorted(result.subjects), ["sub-ann_run-10_raw", "sub-bob_run-10_raw"])
            self.assertEqual(seen, [(32, 16), (32, 16)])             # two recordings of the same person, no more
            self.assertTrue((result.accuracy > 0.7).all(), result.accuracy)
            scores = result.scores[(result.subjects[0], result.columns[0])]
            self.assertEqual(scores.scheme, learn.LATER)
            self.assertIn("first recordings", scores.split_text())
            self.assertEqual(result.people[result.subjects[0]][:4], "sub-")

            from eeg.ui.workbench.report import comparison_report
            said = " ".join(c for kind, c in comparison_report(result).parts if kind == "p")
            self.assertIn("first 2 recording(s)", said)
            self.assertNotIn("Leave one recording out", said)
            with self.assertRaisesRegex(ValueError, "nothing is left to test"):
                batch.across([graph], files, evaluation=batch.LATER, train=3)

    def test_a_person_whose_first_recording_fails_is_not_tested(self):
        with scratch() as directory:
            files = sessions(directory)
            Path(files[0]).write_bytes(b"not a recording")
            graph, _, _ = imagery(files[1])
            result = batch.across([graph], files, evaluation=batch.LATER, train=2)
        self.assertEqual([np.isfinite(a) for a in result.accuracy[:, 0]], [False, True])
        self.assertIn("could not be trained on", result.errors[("sub-ann_run-10_raw", graph.name)])

    def test_nobody_is_judged_by_a_model_that_saw_them(self):
        with scratch() as directory:
            files = sessions(directory, ("ann", "bob", "eve"), (1, 2))
            graph, _, _ = imagery(files[0])
            result = batch.across([graph], files, evaluation=batch.PEOPLE)
            self.assertEqual(result.accuracy.shape, (6, 1))
            self.assertTrue(np.isfinite(result.accuracy).all())
            groups = [(n, None, None, None) for n in result.subjects]
            (_, tests, _), = batch._rounds(groups, batch.PEOPLE, result.people, {}, result, "")
            for k, others in tests:
                self.assertEqual(len(others), 4)
                self.assertNotIn(result.people[result.subjects[k]], [result.people[result.subjects[j]] for j in others])
            with self.assertRaisesRegex(ValueError, "at least two people"):
                batch.across([graph], files[:2], evaluation=batch.PEOPLE)

    def test_the_paired_test_counts_people_not_files(self):
        accuracy = np.array([[0.9, 0.5], [0.7, 0.5], [0.6, 0.6], [0.8, 0.6]])
        names = ["a1", "a2", "b1", "b2"]
        result = batch.Comparison([("x", "1"), ("y", "1")], names, accuracy, accuracy,
                                  people=dict(a1="a", a2="a", b1="b", b2="b"))
        (_, _, mean, _, n), = result.paired()
        self.assertEqual(n, 2)
        self.assertAlmostEqual(mean, 0.2)
        result.people = {}
        self.assertEqual(result.paired()[0][-1], 4)


class CleaningTests(unittest.TestCase):
    def test_every_method_ends_in_the_same_classifier(self):
        ends = []
        for title in (literature.NO_CLEANING, *literature.CLEANING):
            graph = literature.judged(title, mains=50.0)
            self.assertEqual(graph.problems(), [])
            self.assertEqual(len(batch.score_nodes(graph)), 1)
            ends.append([(graph.nodes[n].type, graph.params(n)) for n in graph.nodes
                         if graph.nodes[n].type in ("trial_filter", "window", "csp", "lda", "cross_validate")])
            for n, node in graph.nodes.items():
                self.assertNotIn(60.0, [graph.params(n).get("mains"), graph.params(n).get("notch")])
        self.assertTrue(all(end == ends[0] for end in ends))
        self.assertEqual(literature.judged("Levin 2018 · BEAPP").name, "BEAPP")

    def test_events_and_window_come_from_the_users_pipeline(self):
        with scratch() as directory:
            path = save_fif(lateralised(trials=20), directory)
            mine, _, _ = imagery(path)
            cut = mine.params(mine.sources("epochs")[0])
            for title in (literature.NO_CLEANING, "Nolan 2010 · FASTER"):
                graph = literature.judged(title, mine)
                own = graph.params(graph.sources("epochs")[0])
                self.assertEqual((own["tmin"], own["tmax"]), (cut["tmin"] - 0.5, cut["tmax"] + 0.5))
                window = graph.params(graph.sources("window")[0])
                self.assertEqual((window["start"], window["end"]), (cut["tmin"], cut["tmax"]))
            result = batch.compare([literature.judged(literature.NO_CLEANING, mine)], [path])
            self.assertEqual(result.errors, {})
            self.assertGreater(result.accuracy[0, 0], 0.7)

    def test_what_no_later_pipeline_reads_is_let_go(self):
        with scratch() as directory:
            path = save_fif(lateralised(trials=20), directory)
            one, _, _ = imagery(path)
            two = one.copy()
            two.name = "other band"
            two.set(two.sources("filter")[0], low=10.0)
            held, real = [], batch._forget

            def spy(cache, graphs, sources, path):
                before = len(cache)
                real(cache, graphs, sources, path)
                held.append((before, len(cache)))

            batch._forget = spy
            try:
                both = batch.compare([one, two], [path])
            finally:
                batch._forget = real
            self.assertEqual([after for _, after in held][-1], 0)
            # the recording is still there for the second pipeline, the first one's filtered copy is not
            self.assertTrue(0 < held[0][1] < held[0][0] - 2, held)
            for graph, j in ((one, 0), (two, 1)):
                self.assertEqual(batch.compare([graph], [path]).accuracy[0, 0], both.accuracy[0, j])

    def test_the_window_offers_them(self):
        from eeg.ui.workbench.compare import CompareWindow
        window = CompareWindow(templates.csp_lda("a.mat"))
        try:
            window.add_cleaning(mains=50)
            self.assertEqual([g.name for g, _ in window.graphs],
                             ["CSP + LDA", "No cleaning", "PREP", "FASTER", "HAPPE", "BEAPP"])
            window.recordings.clear()
            window.recordings.addItems(["sub-1_run-1.edf", "sub-1_run-2.edf", "sub-1_run-3.edf"])
            self.assertTrue(window.train.isHidden() and window.whose.isHidden())
            window.evaluation.setCurrentIndex(window.evaluation.findData(batch.LATER))
            self.assertFalse(window.train.isHidden())
            self.assertIn("tested on sub-1_run-3", window.whose.text())
            window.train.setValue(1)
            self.assertIn("tested on sub-1_run-2, sub-1_run-3", window.whose.text())
            # long names are counted, so that the results keep their room, and listed when pointed at
            long = ["sub-{}_{}_run-{}.edf".format(who, "task-imagery" * 6, run) for who in (1, 2) for run in (1, 2, 3)]
            window.recordings.clear()
            window.recordings.addItems(long)
            self.assertEqual(window.whose.text(), "sub-1: trained on 1; tested on 2\nsub-2: trained on 1; tested on 2")
            self.assertIn("tested on " + long[1][:-4], window.whose.toolTip())
        finally:
            window.close()


class BeforeAfterTests(unittest.TestCase):
    def test_what_cleaning_did_is_measured_and_said(self):
        with scratch() as directory:
            graph, _, _ = imagery(save_fif(lateralised(trials=12), directory))
            load, epochs = graph.sources("load")[0], graph.sources("epochs")[0]
            reference = graph.add("reference")
            graph.connect(load, "raw", reference, "raw")
            graph.connect(reference, "raw", epochs, "raw")
            outputs = Runner(graph, {}).run()
            changed = provenance.change(graph, outputs, reference)
            before, after = outputs[load]["raw"], outputs[reference]["raw"]
            for k, name in enumerate(before.channel_names):
                self.assertAlmostEqual(changed[name], np.std(after.data[k] - before.data[k]) / np.std(before.data[k]),
                                       places=2)
            self.assertIn("middle channel", provenance.change_line(changed))
            rows = dict(provenance.before_after(graph, outputs))
            self.assertIn("12 used, 0 left out", rows["Trials"])
            self.assertIn("read", rows["Channels"])
            self.assertEqual(provenance.change(graph, outputs, epochs), {})
            # a flat channel that came back, and one that was left alone
            self.assertIn("it was flat", provenance.change_line({"Cz": float("inf"), "C3": 0.0, "C4": 0.0}))
            self.assertEqual(provenance.change_line({"Cz": 0.0}), "the signal is unchanged")

            from eeg.ui.workbench.report import comparison_report, pipeline_report
            self.assertIn("Before and after cleaning", [c for c in map(str, sum(map(list, (
                p[1:] for p in pipeline_report(graph, outputs).parts)), [])) if c.startswith("Before")][0])
            result = batch.compare([graph], [graph.params(load)["path"]])
            self.assertTrue(result.cleaning)
            comparison_report(result)

    def test_a_pipeline_that_cleans_nothing_says_nothing(self):
        with scratch() as directory:
            graph, _, _ = imagery(save_fif(lateralised(trials=12), directory))
            self.assertEqual(provenance.before_after(graph, Runner(graph, {}).run()), [])


if __name__ == "__main__":
    unittest.main()
