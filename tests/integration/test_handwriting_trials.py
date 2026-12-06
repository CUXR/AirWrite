import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from band.trials import PLAN, Recorder, load_session
from decoder.handwriting import collapse, fit, predict, rms_windows


# Deliberately small, synthetic ADC batches with a DC offset like the Mac probe's.
CONFIG = {"channels": 2, "sample_rate": 64, "samples_per_batch": 4, "adc_bits": 16, "encoding": 0}
AMPLITUDES = {"H": (9, 2), "I": (2, 9), "rest": (1, 1)}


def batch(sequence, label, missing=0):
    x, y = AMPLITUDES[label]
    return {"sequence": sequence, "timestamp_us": sequence * 62500, "missing_before": missing,
            "samples": [[32000 + sign*x, 33000 + sign*y] for sign in (-1, 1, -1, 1)]}


def make_session(directory):
    at = datetime(2026, 1, 1, tzinfo=timezone.utc)

    with (directory / "samples.jsonl").open("x") as output:
        writer = Recorder(directory, output, "synthetic")
        writer.configure(CONFIG)

        def timestamp():
            return (at + timedelta(seconds=writer.batch_count / 16)).isoformat()

        def write(label):
            writer.batch(timestamp(), batch(writer.batch_count, label))

        for i, (prompt, _) in enumerate(PLAN):
            write("rest")  # Unmarked interval between trials.
            writer.mark(timestamp())
            for _ in range(4):
                write("I" if i == 9 else prompt)  # The first held-out H looks like I.
            writer.mark(timestamp())
        write("rest")


class CaptureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        make_session(self.directory)

    def test_raw_samples_and_half_open_intervals_survive_replay(self):
        manifest, by_id = load_session(self.directory)
        self.assertEqual(manifest["config"], CONFIG)
        self.assertEqual(len(by_id), 15)
        for prompt in AMPLITUDES:
            splits = [t["split"] for t in manifest["trials"] if t["prompt"] == prompt]
            self.assertEqual(splits, ["calibration"] * 3 + ["evaluation"] * 2)
        first = by_id["t01"]
        self.assertEqual([b["sequence"] for b in first], [1, 2, 3, 4])
        self.assertEqual(first[0]["timestamp_us"], 62500)
        self.assertEqual(first[0]["samples"], batch(1, "H")["samples"])
        self.assertNotIn("prompt", first[0])
        self.assertTrue(all(len(rows) == 4 for rows in by_id.values()))

    def test_rejects_truncation_and_missing_marks(self):
        samples = self.directory / "samples.jsonl"
        original = samples.read_text()
        samples.write_text("\n".join(original.splitlines()[:-2]) + "\n")
        with self.assertRaisesRegex(ValueError, "ends before"):
            load_session(self.directory)
        samples.write_text(original)
        path = self.directory / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["trials"][-1]["end_batch"] = None
        path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "unfinished"):
            load_session(self.directory)

    def test_rejects_misalignment_and_unreported_loss(self):
        path = self.directory / "samples.jsonl"
        rows = path.read_text().splitlines()
        row = json.loads(rows[1])
        for changes, message in [({"trial_id": None}, "trial ID"), ({"sequence": 3}, "sequence gap")]:
            with self.subTest(message=message):
                rows[1] = json.dumps(dict(row, **changes))
                path.write_text("\n".join(rows) + "\n")
                with self.assertRaisesRegex(ValueError, message):
                    load_session(self.directory)

    def test_replays_reported_packet_loss_without_filling_the_gap(self):
        path = self.directory / "samples.jsonl"
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        rows[3]["missing_before"] = 2
        for row in rows[3:]:
            row["sequence"] += 2
            row["timestamp_us"] += 2 * 62500
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
        _, by_id = load_session(self.directory)
        first = by_id["t01"]
        self.assertEqual([b["sequence"] for b in first], [1, 2, 5, 6])
        self.assertEqual(sum(b["missing_before"] for b in first), 2)

    def test_predictions_use_only_calibration_samples(self):
        manifest, by_id = load_session(self.directory)
        trials = manifest["trials"]
        width = CONFIG["sample_rate"] // 8
        centroids = fit(trials, by_id, width)
        self.assertEqual(centroids, {label: list(amplitudes) for label, amplitudes in AMPLITUDES.items()})
        self.assertEqual(predict(by_id["t10"], centroids, width), "I")
        self.assertEqual(predict(by_id["t11"], centroids, width), "")


class DecodingTests(unittest.TestCase):
    def test_lumen_repeats_and_blanks(self):
        self.assertEqual(collapse(["H", "H", "rest", "I"]), "HI")
        self.assertEqual(collapse(["I", "rest", "I"]), "II")
        self.assertEqual(collapse(["rest", "rest"]), "")
        self.assertEqual(collapse(["H", None, "H"]), "HH")

    def test_a_missing_batch_breaks_the_window_and_the_repeat(self):
        rows = [batch(0, "H"), batch(2, "I", missing=1)]
        self.assertEqual(list(rms_windows(rows, 8)), [None])
        with self.assertRaisesRegex(ValueError, "no complete"):
            predict(rows, AMPLITUDES, 8)
        rows = [batch(0, "H"), batch(1, "H"), batch(3, "H", missing=1), batch(4, "H")]
        self.assertEqual(predict(rows, AMPLITUDES, 8), "HH")
