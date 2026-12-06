"""Recognize surface-written H and I from a marked Mac sEMG session."""

import argparse
import json
from itertools import groupby
from math import dist, sqrt
from pathlib import Path

from band.trials import load_session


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


def fit(trials, by_id, width):
    means = {"H": [], "I": [], "rest": []}
    for trial in trials:
        if trial["split"] == "calibration":
            windows = [v for v in rms_windows(by_id[trial["id"]], width) if v is not None]
            if not windows:
                raise ValueError(f"{trial['id']} has no complete sEMG window")
            means[trial["prompt"]].append(mean_vector(windows))
    return {label: mean_vector(vectors) for label, vectors in means.items()}


def collapse(labels):
    """Lumen's greedy CTC rule, with rest as blank and gaps resetting repeat state."""
    return "".join(label for label, _ in groupby(labels) if label not in ("rest", None))


def predict(batches, centroids, width):
    labels = []
    for features in rms_windows(batches, width):
        if features is None:
            labels.append(None)
        else:
            labels.append(min(centroids, key=lambda label: dist(features, centroids[label])))
    if not any(label is not None for label in labels):
        raise ValueError("trial has no complete sEMG window")
    return collapse(labels)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    parser.add_argument("--trial", help="print just the text predicted for this trial ID")
    args = parser.parse_args()
    try:
        manifest, by_id = load_session(args.session)
        width = max(1, round(manifest["config"]["sample_rate"] / 8))
        trials = manifest["trials"]
        centroids = fit(trials, by_id, width)
        if args.trial:
            if args.trial not in by_id:
                raise ValueError(f"unknown trial ID {args.trial}")
            print(predict(by_id[args.trial], centroids, width))
        else:
            held_out = [trial for trial in trials if trial["split"] == "evaluation"]
            correct = 0
            print("Trial  Prompt  Prediction")
            for trial in held_out:
                text = predict(by_id[trial["id"]], centroids, width)
                correct += text == ("" if trial["prompt"] == "rest" else trial["prompt"])
                print(f"{trial['id']}  {trial['prompt']:4}  {json.dumps(text)}")
            print(f"{correct}/{len(held_out)} exact matches")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
