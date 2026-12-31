"""What the calculations need to know about the amplifiers when BrainFlow is not installed.

Analysing a file needs no headset. Anitta runs the pipelines in a Python of its own without BrainFlow, so the board
descriptions are kept here, copied from BrainFlow. tests/test_without_headset.py compares them with the real ones.
Streaming still needs BrainFlow and says so when it starts (core.sources).

No Qt, no I/O - safe to import anywhere.
"""


class BoardIds:
    CYTON_DAISY_BOARD = 2
    CYTON_BOARD = 0
    UNICORN_BOARD = 8
    SYNTHETIC_BOARD = -1


DESCRIPTIONS = {
    2: {
        "sampling_rate": 125,
        "eeg_channels": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16],
        "timestamp_channel": 30,
        "marker_channel": 31,
        "num_rows": 32,
        "eeg_names": "Fp1,Fp2,C3,C4,P7,P8,O1,O2,F7,F8,F3,F4,T7,T8,P3,P4",
        "accel_channels": [17, 18, 19],
    },
    0: {
        "sampling_rate": 250,
        "eeg_channels": [1, 2, 3, 4, 5, 6, 7, 8],
        "timestamp_channel": 22,
        "marker_channel": 23,
        "num_rows": 24,
        "eeg_names": "Fp1,Fp2,C3,C4,P7,P8,O1,O2",
        "accel_channels": [9, 10, 11],
    },
    8: {
        "sampling_rate": 250,
        "eeg_channels": [0, 1, 2, 3, 4, 5, 6, 7],
        "timestamp_channel": 17,
        "marker_channel": 18,
        "num_rows": 19,
        "eeg_names": "Fz,C3,Cz,C4,Pz,PO7,Oz,PO8",
        "accel_channels": [8, 9, 10],
        "gyro_channels": [11, 12, 13],
    },
    -1: {
        "sampling_rate": 250,
        "eeg_channels": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16],
        "timestamp_channel": 30,
        "marker_channel": 31,
        "num_rows": 32,
        "eeg_names": "Fz,C3,Cz,C4,Pz,PO7,Oz,PO8,F5,F7,F3,F1,F2,F4,F6,F8",
        "accel_channels": [17, 18, 19],
        "gyro_channels": [20, 21, 22],
    },
}


class BoardShim:
    """The questions that GIOVA asks BrainFlow about a board, answered from the table."""

    @staticmethod
    def get_board_descr(board_id):
        return DESCRIPTIONS[int(board_id)]

    @staticmethod
    def get_sampling_rate(board_id):
        return DESCRIPTIONS[int(board_id)]["sampling_rate"]

    @staticmethod
    def get_eeg_channels(board_id):
        return list(DESCRIPTIONS[int(board_id)]["eeg_channels"])

    @staticmethod
    def get_timestamp_channel(board_id):
        return DESCRIPTIONS[int(board_id)]["timestamp_channel"]
