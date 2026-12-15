# Filecoin PDP recovery checks

**Creatives Onchain**

After a storage provider restarts, can it serve the original file, submit a new proof for the same dataset and receive payment on the correct rail?

This repository checks those three outcomes separately. It replays Filecoin Proof of Data Possession (PDP) receipts, direct HTTP reads and Filecoin Pay settlement records. A rail is the payment channel attached to a storage agreement.

In one Calibration test, the provider returned the entire 1 MiB file during its proving window. It then missed the deadline and received **zero streaming payment for that period**. The control provider returned its file, submitted an accepted proof and received payment. A successful download alone would have missed the problem.

## Run the offline checks

Use Python 3.11 or later. From the directory containing this README, run the following command.

```sh
python -B reproduce.py
```

On Windows, use `py -3 -B reproduce.py` if Python is installed through the Windows launcher. The replay uses the Python standard library. It needs no Filecoin node, wallet or cloud account. The tests start a temporary HTTP server on the local loopback interface.

The command verifies the capture checksums, runs 14 baseline tests and 117 additional tests, regenerates the reports in a temporary directory and compares them with the published files. It then checks the supplemental transaction records and the Dealbot calculation.

A successful run ends with `Replay complete. All reports and test inventories match.` Exit code 0 means the evidence reproduced. The historical mainnet recovery result remains `INCONCLUSIVE` because that study had no controlled interruption or direct reads of the original files.

## Results from 15 December 2026

Both tests used the same two providers on Filecoin Calibration. The target was dataset **62863** on rail **71255**. The control was dataset **62864** on rail **71256**.

| Observation | [Service restart](results/restart/report.md) | [Scheduler pause](results/cordon/report.md) |
|---|---|---|
| What stopped | The target Skiff service for 2 h 5 min 45 s | New task assignments for 29 min 21 s |
| Direct read during the affected window | HTTP 502 | HTTP 200, all 1,048,576 bytes matched |
| Target proof | Missed one complete window | Missed one complete window |
| Recorded decision after the deadline | 4 min 16 s | 4 min 46 s |
| Target payment for the missed period | Zero | Zero |
| Control result | File matched, proof accepted, payment positive | File matched, proof accepted, payment positive |

After the restart, a direct read verified the original file within 68 seconds. The [next accepted proof](https://filecoin-testnet.blockscout.com/tx/0xc2b45d9463d3059b14c08633647e30ee5a17bac905b556765bb8a7a418241629) arrived 1 h 47 min 13 s after restart, 90 seconds into the first full proving window. The [recovery period settled](https://filecoin-testnet.blockscout.com/tx/0x5a8ccc8f579c3f1199458b8b6f7f33872affffd3795731696d9df35c845129b9) on the original rail. Most of the elapsed time came from the proof schedule.

The scheduler test ended after scheduling resumed and the files were checked again. It establishes one successful read during a missed window. It does not establish continuous availability or a second recovery proof.

## Inspect the evidence

| Question | Where to look |
|---|---|
| What did the verifier see when the deadline passed? | [Restart decision](results/restart/detection.csv), [scheduler decision](results/cordon/detection.csv) |
| Did the provider return the same file? | [Early reads](results/hosts/extra-reads.csv), [scheduler reads](results/cordon/retrieval.csv), [reference digests](evidence/captures/vectors.json) |
| Was the amount zero or still unsettled? | [Payment ledger](results/cleanup/charges.csv), [settlement rules](docs/method.md) |
| What happened after 25 mainnet rail changes? | [Historical analysis](results/mainnet/report.md), [first complete windows](results/mainnet/first-window.csv) |
| How did five datasets selected before their windows opened perform? | [Selection rule](evidence/prospective/rule.md), [all five outcomes](results/prospective/windows.csv) |
| What does Dealbot's overdue estimate measure? | [Offline comparison and sources](comparison/README.md) |
| Which failures and interventions occurred? | [Experiment log](docs/experiments.md), [failed attempts](evidence/owned/attempts.json), [cleanup](results/cleanup/report.json) |

## Run individual checks

Use a new output directory for each run. The restart command reads the saved capture and writes its own report. It returns 0 for `PASS`, 1 for `FAIL` and 2 for `INCONCLUSIVE`.

```sh
python -B experiment.py evidence/owned replay --out independent-review
```

To compare the restart results with the second recorded RPC response, run `python -B -m pdp.crosscheck`. To repeat the Dealbot calculation, run `python -B comparison/verify.py`.

## Scope

The repository contains a verifier and recorded experiments. It does not run a continuous monitoring service. The detector ran on the target host, outside Skiff. Losing the entire host would also have stopped that detector. The recorded decision time excludes notification delivery.

The [operator tools](operator/README.md) document the original lab. The temporary hosts have been deleted. Treat the recorded IP addresses as historical data. Do not send requests to them.

## License

The project code is available under the [MIT License](LICENSE). The recorded transaction data identifies its source network and contracts. Third party dependencies retain their own licenses.
