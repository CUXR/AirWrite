"""Mark and replay a single wearer's H, I and rest trials on the Mac."""

import argparse
import json
import select
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace


# Each round contains every prompt. The last two rounds are held out.
ROUNDS = ("H I rest", "I rest H", "rest H I", "H rest I", "rest I H")
PLAN = [
    (prompt, "calibration" if round_number < 3 else "evaluation")
    for round_number, prompts in enumerate(ROUNDS)
    for prompt in prompts.split()
]
CONFIG_FIELDS = ("channels", "sample_rate", "samples_per_batch", "adc_bits", "encoding")


class Recorder:
    def __init__(self, directory, samples, placement):
        self.directory = directory
        self.samples = samples
        self.manifest = {"placement": placement, "config": None, "trials": []}
        self.batch_count = 0
        self.active = None
        self.save_manifest()

    def save_manifest(self):
        self.samples.flush()
        path = self.directory / "manifest.tmp"
        path.write_text(json.dumps(self.manifest, indent=2) + "\n")
        path.replace(self.directory / "manifest.json")

    def configure(self, event):
        config = {key: event[key] for key in CONFIG_FIELDS}
        if self.manifest["config"] not in (None, config):
            raise ValueError("sEMG configuration changed during the session")
        self.manifest["config"] = config
        self.save_manifest()

    def mark(self, timestamp):
        trials = self.manifest["trials"]
        if self.active is None:
            prompt, split = PLAN[len(trials)]
            self.active = {"id": f"t{len(trials) + 1:02}", "prompt": prompt, "split": split,
                           "start_batch": self.batch_count, "start_at": timestamp, "end_batch": None}
            trials.append(self.active)
        else:
            self.active.update(end_batch=self.batch_count, end_at=timestamp)
            self.active = None
        self.save_manifest()

    def batch(self, timestamp, event):
        if self.manifest["config"] is None:
            raise ValueError("received emg_batch before emg_config_received")
        row = {key: event[key] for key in ("sequence", "timestamp_us", "missing_before", "samples")}
        row.update(timestamp=timestamp, trial_id=self.active["id"] if self.active else None)
        self.samples.write(json.dumps(row, separators=(",", ":")) + "\n")
        self.batch_count += 1


def record(args):
    # Run the existing probe with its own Python environment and connection lock.
    sys.path.insert(0, str(args.poc.resolve() / "instrumentation"))
    from band_access import band_connection
    from mac_band_probe import run_probe

    placement = input("Band placement (wrist and position): ").strip()
    if not placement:
        raise ValueError("enter the wrist and position for this session")
    args.session.mkdir(parents=True, exist_ok=False)
    with (args.session / "samples.jsonl").open("x") as samples:
        recorder = Recorder(args.session, samples, placement)
        trials = recorder.manifest["trials"]
        stopping = False

        def ready():
            prompt = PLAN[len(trials)][0]
            print(f"[{len(trials) + 1}/{len(PLAN)}] {prompt} — press Return to start.", flush=True)

        def receive(event, **fields):
            nonlocal stopping
            if event == "emg_config_received":
                recorder.configure(fields)
            if event != "emg_batch":
                return
            at = datetime.now(timezone.utc).isoformat()
            if recorder.batch_count == 0:
                config = recorder.manifest["config"]
                if config is None:
                    raise ValueError("missing emg_config_received")
                print(f"Receiving {config['channels']} channels at {config['sample_rate']} Hz.")
                ready()
            elif not stopping and select.select([sys.stdin], [], [], 0)[0]:
                if sys.stdin.readline() == "":
                    stopping = True
                else:
                    recorder.mark(at)
                    if recorder.active:
                        prompt = recorder.active["prompt"]
                        action = ("Rest your hand for about two seconds" if prompt == "rest"
                                  else f"Trace {prompt} once on the table")
                        print(f"{action}. Press Return when finished.", flush=True)
                    elif len(trials) < len(PLAN):
                        ready()
                    else:
                        stopping = True
                if stopping:
                    # The upstream SIGINT handler disables the stream and drains it.
                    signal.raise_signal(signal.SIGINT)
            recorder.batch(at, fields)

        options = SimpleNamespace(identifier=args.band.upper(), seconds=300, stream_control="raw-emg",
                                  query_config=True, query_device_info=False, end_link_setup=False,
                                  hand=None, dial_settings=None)
        print("Connecting. Keep the band in place and press Return with your other hand.", flush=True)
        with band_connection():
            if not run_probe(options, receive):
                raise ValueError("the Mac probe did not establish a stream")
    report(args.session)


def load_session(directory):
    """Check the marking protocol and group complete batches by their recorded interval."""
    manifest = json.loads((directory / "manifest.json").read_text())
    config, trials = manifest["config"], manifest["trials"]
    if not config or any(type(config[k]) is not int or config[k] < 1
                         for k in ("channels", "sample_rate", "samples_per_batch")):
        raise ValueError("missing or invalid sEMG configuration")
    if len(trials) != len(PLAN):
        raise ValueError(f"found {len(trials)} of {len(PLAN)} required trials")
    by_id = {}
    counts = {"H": 0, "I": 0, "rest": 0}
    previous_end = 0
    for trial in trials:
        start, end = trial["start_batch"], trial["end_batch"]
        prompt = trial["prompt"]
        if prompt not in counts or counts[prompt] >= 5:
            raise ValueError(f"unexpected or excess prompt in {trial['id']}")
        split = "calibration" if counts[prompt] < 3 else "evaluation"
        if trial["split"] != split or not trial["id"] or trial["id"] in by_id:
            raise ValueError(f"invalid split or ID in {trial['id']}")
        counts[prompt] += 1
        if type(start) is not int or type(end) is not int or not previous_end <= start < end:
            raise ValueError(f"empty, unfinished or overlapping interval for {trial['id']}")
        by_id[trial["id"]] = []
        previous_end = end

    current = 0
    count = 0
    previous_sequence = previous_time = None
    with (directory / "samples.jsonl").open() as source:
        for index, line in enumerate(source):
            row = json.loads(line)
            while current < len(trials) and index >= trials[current]["end_batch"]:
                current += 1
            trial_id = None
            if current < len(trials) and index >= trials[current]["start_batch"]:
                trial_id = trials[current]["id"]
            if row["trial_id"] != trial_id:
                raise ValueError(f"trial ID disagrees with manifest at batch {index}")
            frames = row["samples"]
            if len(frames) != config["samples_per_batch"] or any(
                len(frame) != config["channels"] or any(type(v) is not int for v in frame)
                for frame in frames
            ):
                raise ValueError(f"invalid sample shape or ADC value at batch {index}")
            sequence, timestamp_us, gap = row["sequence"], row["timestamp_us"], row["missing_before"]
            if (type(sequence) is not int or not 0 <= sequence < 2**32
                    or type(timestamp_us) is not int or timestamp_us < 0
                    or type(gap) is not int or gap < 0
                    or datetime.fromisoformat(row["timestamp"]).tzinfo is None):
                raise ValueError(f"invalid sequence, gap or timestamp at batch {index}")
            if previous_time is not None and (
                timestamp_us <= previous_time or sequence != (previous_sequence + 1 + gap) % 2**32
            ):
                raise ValueError(f"sequence gap or device timestamp disagrees at batch {index}")
            previous_sequence, previous_time = sequence, timestamp_us
            if trial_id is not None:
                by_id[trial_id].append(row)
            count += 1
    if count < previous_end:
        raise ValueError("sample file ends before the final marked boundary")
    return manifest, by_id


def report(directory):
    manifest, by_id = load_session(directory)
    config = manifest["config"]
    print(f"{config['channels']} channels at {config['sample_rate']} Hz")
    for trial in manifest["trials"]:
        batches = by_id[trial["id"]]
        frames = sum(len(b["samples"]) for b in batches)
        gaps = sum(b["missing_before"] for b in batches)
        print(f"{trial['id']}  {trial['prompt']:4}  {trial['split']:11}  {frames} frames  {gaps} missing batches")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("record", help="connect to the band and mark 15 attempts")
    capture.add_argument("session", type=Path, help="a new directory under band/recordings/")
    capture.add_argument("--poc", type=Path, required=True, help="neural-band-poc checkout")
    capture.add_argument("--band", required=True, help="band UUID from the Mac probe's scan")
    verify = commands.add_parser("verify", help="reopen and check all marked intervals")
    verify.add_argument("session", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "record":
            record(args)
        else:
            report(args.session)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError, EOFError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
