# Record handwriting trials on the Mac

Run these commands from the AirWrite checkout using the probe's Python 3.11 environment. Stop any active dashboard recording so AirWrite can open the band connection. [macOS Neural Band probe](https://github.com/callbacked/neural-band-poc/tree/a3d217b736181783e6eacff6a1bacb7004092158)

```bash
POC=../neural-band-poc
mkdir -p band/recordings
"$POC/.venv/bin/python" "$POC/instrumentation/scan_band.py" --output band/recordings/scan.json
cat band/recordings/scan.json
```

Copy the band's `address` from the scan into the command below. Choose a new session directory for each run.

```bash
"$POC/.venv/bin/python" -m band.trials record band/recordings/session-01 \
    --poc "$POC" --band "UUID_FROM_SCAN"
```

Enter the wrist and band placement. Once the Mac receives both `emg_config_received` and `emg_batch`, it prints the channel count, sample rate and first prompt. Use the other hand to press Return to start and finish each attempt. Trace each letter once on a tabletop. For rest, keep the writing hand still for about two seconds. The probe allows five minutes from the first samples.

The five mixed rounds each contain one `H`, one `I` and one rest. The first three rounds supply nine calibration trials. The last two supply six evaluation trials.

## Replay

```bash
python3 -m band.trials verify band/recordings/session-01
python3 -m decoder.handwriting band/recordings/session-01
python3 -m decoder.handwriting band/recordings/session-01 --trial t10
```

The first command reopens the local files, checks sample shape, sequence gaps and trial assignments, and reports frames and missing batches per interval. The second prints each held-out prompt, exact prediction and total correct. The last prints only the transcript for one trial. An empty string is the expected transcript for rest.

- `samples.jsonl` stores one row per received batch with the original ADC frames, device `timestamp_us`, UTC host receipt time (`timestamp`), `sequence`, `missing_before` in batches, and `trial_id`. Between attempts the ID is null.
- `manifest.json` stores wrist placement, the reported sensor configuration, and each trial's ID, prompt, split and marks. A mark takes effect at the next received batch. The zero-based `start_batch` is inclusive and `end_batch` is exclusive. An interrupted trial keeps a null end and fails verification. Both files stay in the Git-ignored recordings directory.

The Mac classifier measures per-channel RMS after removing the mean of each 125 ms window. Each calibration trial contributes one mean feature vector to its prompt's centroid. For each full window in a test trial, the nearest centroid supplies `H`, `I` or rest. The decoder applies Rokid Lumen's greedy CTC rule to those predictions. It collapses consecutive equal letters and uses rest as the blank that permits a repeated letter. A missing batch drops the unfinished window and resets repeat state. [Rokid Lumen reference decoder](https://github.com/beyondlevi/rokid-lumen/blob/4fe237668683cbe7e613e3c0121723a9f176102a/rust/band-core/src/handwriting.rs)

Run the recorder and decoder regression tests with `python3 -m unittest discover -s tests/integration -v`.
