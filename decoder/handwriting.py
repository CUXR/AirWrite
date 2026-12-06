"""Recognize surface-written H and I from a marked Mac sEMG session."""

import argparse
import json
from itertools import groupby
from math import ceil, sqrt
from pathlib import Path

from band.trials import load_session


WINDOWS_PER_LETTER = 4  # Four contiguous 125 ms RMS windows cover the fastest stroke.


def rms_width(sample_rate):
    return ceil(sample_rate / 8)


def rms_windows(batches, width):
    """Per-channel, mean-centered RMS over contiguous windows. None marks a packet gap."""
    pending = []
    for batch in batches:
        if batch["missing_before"]:
            pending.clear()
            yield None
        pending.extend(batch["samples"])
        while len(pending) >= width:
            window, pending = pending[:width], pending[width:]
            features = []
            for channel in zip(*window):
                mean = sum(channel) / width
                features.append(sqrt(sum((v - mean) ** 2 for v in channel) / width))
            yield features


def mean_vector(vectors):
    return [sum(channel) / len(channel) for channel in zip(*vectors)]


def letter_windows(batches, width, stride):
    """Pool half a second of contiguous RMS features, advancing by stride RMS windows."""
    pending = []
    complete = False
    for features in rms_windows(batches, width):
        if features is None:
            pending.clear()
            yield None
            continue
        pending.append(features)
        if len(pending) < WINDOWS_PER_LETTER:
            continue
        complete = True
        yield mean_vector(pending)
        del pending[:stride]
    if not complete:
        raise ValueError("trial has no complete letter window (need 0.5 s of contiguous samples)")


def stroke_window(windows, rest):
    """Find the half-second with the greatest relative increase above resting RMS."""
    def activity(window):
        return sum((max(0, value - quiet) / max(1, quiet)) ** 2 for value, quiet in zip(window, rest))

    return max(windows, key=activity)


def fit(trials, by_id, width):
    examples = {"H": [], "I": [], "rest": []}
    for trial in trials:
        if trial["split"] == "calibration":
            try:
                windows = letter_windows(by_id[trial["id"]], width, stride=1)
                examples[trial["prompt"]].append([w for w in windows if w is not None])
            except ValueError as error:
                raise ValueError(f"{trial['id']}: {error}") from error
    rest = mean_vector([mean_vector(windows) for windows in examples["rest"]])
    centroids = {"rest": rest}
    for label in ("H", "I"):
        centroids[label] = mean_vector([stroke_window(windows, rest) for windows in examples[label]])
    return centroids


def closest_class(window, centroids):
    # Compare each channel in units of its own resting RMS.
    def distance(label):
        return sum(((value - center) / max(1, quiet)) ** 2
                   for value, center, quiet in zip(window, centroids[label], centroids["rest"]))

    return min(("rest", "H", "I"), key=distance)


def collapse(labels):
    """Lumen's greedy CTC rule, with rest as blank and gaps resetting repeat state."""
    return "".join(label for label, _ in groupby(labels) if label not in ("rest", None))


def predict(batches, centroids, width, *, single_letter=False):
    """Decode a sequence, or select the strongest half-second in one marked attempt."""
    if single_letter:
        windows = letter_windows(batches, width, stride=1)
        stroke = stroke_window((w for w in windows if w is not None), centroids["rest"])
        return collapse([closest_class(stroke, centroids)])
    windows = letter_windows(batches, width, stride=WINDOWS_PER_LETTER)
    return collapse(closest_class(w, centroids) if w is not None else None for w in windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    parser.add_argument("--trial", help="print just the text predicted for this trial ID")
    args = parser.parse_args()
    try:
        manifest, by_id = load_session(args.session)
        width = rms_width(manifest["config"]["sample_rate"])
        trials = manifest["trials"]
        centroids = fit(trials, by_id, width)
        if args.trial:
            if args.trial not in by_id:
                raise ValueError(f"unknown trial ID {args.trial}")
            print(predict(by_id[args.trial], centroids, width, single_letter=True))
        else:
            held_out = [trial for trial in trials if trial["split"] == "evaluation"]
            correct = 0
            print("Trial  Prompt  Prediction")
            for trial in held_out:
                text = predict(by_id[trial["id"]], centroids, width, single_letter=True)
                correct += text == ("" if trial["prompt"] == "rest" else trial["prompt"])
                print(f"{trial['id']}  {trial['prompt']:4}  {json.dumps(text)}")
            print(f"{correct}/{len(held_out)} exact matches")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
