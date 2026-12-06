"""Test surface-written H and I with a calibrated Neural Band on macOS."""

import argparse
import select
import signal
import sys
from pathlib import Path
from types import SimpleNamespace

from band.trials import CONFIG_FIELDS, load_session
from decoder.handwriting import fit, predict, rms_width


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path, help="completed calibration session directory")
    parser.add_argument("--poc", required=True, type=Path, help="neural-band-poc checkout")
    parser.add_argument("--band", required=True, help="band address from the Mac scan")
    args = parser.parse_args()
    sys.path.insert(0, str(args.poc.resolve() / "instrumentation"))
    from band_access import band_connection
    from mac_band_probe import run_probe

    manifest, trials = load_session(args.session)
    config = manifest["config"]
    width = rms_width(config["sample_rate"])
    centroids = fit(manifest["trials"], trials, width)
    options = SimpleNamespace(identifier=args.band.upper(), seconds=300,
                              stream_control="raw-emg", query_config=True,
                              query_device_info=False, end_link_setup=False, hand=None,
                              dial_settings=None)
    batches = None
    ready = stopping = configured = False
    attempts = 0

    def receive(event, **fields):
        nonlocal batches, ready, stopping, attempts, configured
        if stopping:
            return
        if event == "emg_config_received":
            configured = all(fields.get(k) == config[k] for k in CONFIG_FIELDS)
            if not configured:
                print("The band configuration differs from the calibration session.")
                stopping = True
                signal.raise_signal(signal.SIGINT)
            return
        if event != "emg_batch" or not configured:
            return
        if not ready:
            ready = True
            print(f"AirWrite is ready · {config['channels']} channels at {config['sample_rate']} Hz.")
            print("Press Return to start an attempt, or type q and press Return to finish.")
            return
        if select.select([sys.stdin], [], [], 0)[0]:
            line = sys.stdin.readline()
            if not line or line.strip().lower() == "q":
                stopping = True
                signal.raise_signal(signal.SIGINT)
                return
            if line.strip():
                print("Use Return to mark the attempt, or q then Return to finish.")
            elif batches is None:
                batches = []
                print("Trace one H or I in 0.5–1 second. Press Return when done.")
            else:
                try:
                    text = predict(batches, centroids, width, single_letter=True)
                    attempts += 1
                    print(f"Prediction {attempts}: {text or '(blank)'}")
                except ValueError as error:
                    print(f"Try again: {error}.")
                batches = None
                print("Press Return for another attempt, or q then Return to finish.")
        if batches is not None:
            batches.append(fields)

    print("Connecting to your Neural Band. Use your other hand for the Return key.")
    with band_connection():
        ok = run_probe(options, receive)
    if not ok or not ready:
        raise ValueError("No live sEMG batches were ready for testing.")
    print("Live test finished.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        sys.exit(str(error))
