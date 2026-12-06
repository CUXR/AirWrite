# Start the AirWrite handwriting test on macOS

## Set up the Mac

For a fresh checkout of AirWrite, run the following from your projects folder.

```bash
git clone https://github.com/CUXR/AirWrite.git
```

Use a Bluetooth-enabled Mac with uv installed and a Meta Neural Band. [Install uv](https://docs.astral.sh/uv/getting-started/installation/) Wear it on the wrist used for calibration. From the folder containing AirWrite, clone the capture tool alongside it.

```bash
git clone https://github.com/callbacked/neural-band-poc.git
cd neural-band-poc
git checkout a3d217b736181783e6eacff6a1bacb7004092158
cd ../AirWrite
```

## Find the band

Run these commands from the AirWrite checkout. Stop any active dashboard recording so AirWrite can open the band connection. [macOS Neural Band probe](https://github.com/callbacked/neural-band-poc/tree/a3d217b736181783e6eacff6a1bacb7004092158)

```bash
POC=../neural-band-poc  # Use an absolute path if the checkout is elsewhere.
mkdir -p band/recordings
uv run --python 3.11 --with-requirements "$POC/requirements.txt" "$POC/instrumentation/scan_band.py" --output band/recordings/scan.json
cat band/recordings/scan.json
```

Copy the band's `address` from the scan. If the list is empty, wake the band, allow Bluetooth access for Terminal in macOS settings, and scan again.

```bash
BAND="UUID_FROM_SCAN"
```

## Start a live test

Set `SESSION` to the directory containing your local `manifest.json` and `samples.jsonl`. On this project's original Mac, the existing session is `band/recordings/2026-12-06-handwriting-01` in the original AirWrite checkout. Use an absolute path if you run the code from another worktree. On a fresh Mac, first follow **Record a calibration session** below.

```bash
SESSION=band/recordings/2026-12-06-handwriting-01
uv run --python 3.11 --with-requirements "$POC/requirements.txt" -m decoder.live "$SESSION" --poc "$POC" --band "$BAND"
```

Wait for **AirWrite is ready**. With your other hand, press Return to start, trace one H or I on the table in 0.5–1 second, then press Return to see the prediction. Repeat for another letter. Type `q` and press Return to finish. Each connection lasts up to five minutes.

## Record a calibration session

Choose a new session directory for each run.

```bash
uv run --python 3.11 --with-requirements "$POC/requirements.txt" -m band.trials record band/recordings/session-01 \
    --poc "$POC" --band "$BAND"
```

Enter the wrist and band placement. Once the Mac receives both `emg_config_received` and `emg_batch`, it prints the channel count, sample rate and first prompt. Use the other hand to press Return to start and finish each attempt. Trace each letter once on a tabletop. For rest, keep the writing hand still for about two seconds. The probe allows five minutes from the first samples.

The five mixed rounds each contain one `H`, one `I` and one rest. The first three rounds supply nine calibration trials. The last two supply six evaluation trials.

## Replay

```bash
uv run --python 3.11 -m band.trials verify band/recordings/session-01
uv run --python 3.11 -m decoder.handwriting band/recordings/session-01
uv run --python 3.11 -m decoder.handwriting band/recordings/session-01 --trial t10
```

The first command reopens the local files, checks sample shape, sequence gaps and trial assignments, and reports frames and missing batches per interval. The second prints each held-out prompt, exact prediction and total correct. The last prints only the transcript for one trial. An empty string is the expected transcript for rest.

- `samples.jsonl` stores one row per received batch with the original ADC frames, device `timestamp_us`, UTC host receipt time (`timestamp`), `sequence`, `missing_before` in batches, and `trial_id`. Between attempts the ID is null.
- `manifest.json` stores wrist placement, the reported sensor configuration, and each trial's ID, prompt, split and marks. A mark takes effect at the next received batch. The zero-based `start_batch` is inclusive and `end_batch` is exclusive. An interrupted trial keeps a null end and fails verification. Both files stay in the Git-ignored recordings directory.

Each marked attempt produces one `H`, one `I`, or a blank. The classifier pools four 125 ms RMS windows and slides that half-second window through the attempt. It selects the half-second with the largest increase in muscle activity relative to the wearer's resting channels. Calibration uses the same selection for each labeled letter. The classifier compares the selected window to the H, I and rest centroids, scaling each channel by its resting RMS. This lets the wearer pause before or after a 0.5–1 second stroke.

For a multi-letter sequence, `decoder.handwriting.predict` scores successive, nonoverlapping half-seconds. Rokid Lumen's greedy CTC rule collapses identical adjacent decisions and allows a repeated letter after a blank. A packet gap clears pending samples and resets the repeat. An attempt needs at least half a second of contiguous samples. [Rokid Lumen reference decoder](https://github.com/beyondlevi/rokid-lumen/blob/4fe237668683cbe7e613e3c0121723a9f176102a/rust/band-core/src/handwriting.rs)

Run the recorder and decoder regression tests with `uv run --python 3.11 -m unittest discover -s tests/integration -v`.
