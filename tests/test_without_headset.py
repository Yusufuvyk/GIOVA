"""The calculations must run without BrainFlow, with the same numbers. Anitta uses them that way."""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

CODE = """
import sys
class No:
    def find_spec(self, name, path=None, target=None):
        if name.split('.')[0] in ('brainflow', 'PySide6', 'pyqtgraph', 'pywt'):
            raise ImportError(name)
sys.meta_path.insert(0, No())
sys.path.insert(0, sys.argv[1])
from eeg.pipeline import templates
from eeg.core import boards, config
assert templates.erd(path='x.edf').problems() == []
assert (config.FS, len(config.EEG_ROWS), config.TIMESTAMP_ROW) == (125, 16, 30)
assert [b.label for b in boards.BOARDS] == ['Cyton+Daisy', 'Unicorn Hybrid Black', 'Cyton only - 8 channels']
print('fine')
"""


class WithoutHeadset(unittest.TestCase):
    def test_the_kept_descriptions_are_those_of_brainflow(self):
        from brainflow.board_shim import BoardIds, BoardShim

        from eeg.core import noheadset
        for name, number in vars(noheadset.BoardIds).items():
            if name.startswith("_"):
                continue
            real = BoardShim.get_board_descr(getattr(BoardIds, name))
            self.assertEqual(int(getattr(BoardIds, name)), number)
            for key, value in noheadset.DESCRIPTIONS[number].items():
                self.assertEqual(real[key], value, "{} {}".format(name, key))

    def test_pipelines_load_and_check_without_brainflow_and_qt(self):
        done = subprocess.run([sys.executable, "-B", "-c", CODE, str(ROOT)], capture_output=True, text=True, timeout=90)
        self.assertEqual(done.stdout.strip(), "fine", done.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
