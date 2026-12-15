# Calibration experiment log

All times are UTC. The tests ran on 15 December 2026. Two Skiff providers used the [same Curio revision](https://github.com/filecoin-project/curio/tree/83dd053e58ae0d43408a00c910b31247a9e4eba8), built separately in one cloud zone. Their image digests differ. Each provider stored one deterministic file and used a dedicated development registration. The client selected each provider explicitly.

| Role | Provider | Dataset | Rail | Baseline accepted proof epochs |
|---|---:|---:|---:|---|
| Target | 77 | 62863 | 71255 | 4,332,517 and 4,332,748 |
| Control | 78 | 62864 | 71256 | 4,332,518 and 4,332,749 |

## Service restart

| Time | Observation |
|---|---|
| 04:34:02 | The target service stopped. The control stayed up. |
| 06:25:30 to 06:35:30 | The target returned HTTP 502 during a full proving window and missed its deadline. The control returned its file and proved at 4,332,989. |
| 06:39:46 | The verifier recorded the miss at finalized height 4,333,008, 256 seconds after the deadline. |
| 06:39:47 | The restart script started the original container. The marks were 7,545 seconds apart. |
| 06:40:55 | The observer had verified the original target file by this time. |
| 08:25:30 | The next complete target proving window opened. |
| 08:27:00 | The original dataset proved at epoch 4,333,228. The control proved one epoch later. |

The restart script reacted to the verifier decision. The operator requested settlement separately. No additional proving repair appears in the journal. The observer checked the file again after the proof. The target and control each earned 333,339,956,267,280 gross test USDFC base units for their recovery periods.

[Journal](../results/restart/journal.csv) · [Service samples](../results/hosts/report.json) · [Early reads](../results/hosts/extra-reads.csv) · [Proof and payment receipts](../results/restart/events.csv) · [Second RPC comparison](../results/restart/crosscheck.json)

## Scheduler pause

At 08:46:20 the operator recorded the [test criteria](../evidence/owned/cordon/precommit.json). The operator paused new task assignments to the target from 10:10:57 through 10:40:18. The pause affected scheduling generally. The longest gap between scheduler samples was 35 seconds.

A direct target read started at 10:27:09 and took 10.641 seconds. All 1,048,576 bytes matched. The control returned the correct file and proved at epoch 4,333,469. The target missed deadline 4,333,485. The verifier recorded the miss 286 seconds after that deadline.

The target received [zero](https://filecoin-testnet.blockscout.com/tx/0x1be777a2215df77a7cd2d735fb0173362a7f1d7440b78f4791db6c437ab97c12) for the isolated period. The control received [positive payment](https://filecoin-testnet.blockscout.com/tx/0x2080b259a15f98a1e19c95c80490b7940234f6d80241ca61efc3066eaee46a26). Both files matched again after scheduling resumed.

[Read observations](../results/cordon/retrieval.csv) · [Scheduler samples](../results/cordon/scheduler.csv) · [Verifier decision](../results/cordon/detection.csv) · [Payment boundaries](../results/cordon/periods.csv)

## Failed attempts and closure

The first upload failed before dataset creation. The operator restarted both containers to initialize attached storage and retried the original bytes. A separate preparation attempt ended before the scheduled stop. Stale RPC responses were discarded before the final decision. The [attempt log](../evidence/owned/attempts.json) records these events.

The [early checks](../results/calibration/attempts.csv) and [setup checks](../results/setup/attempts.csv) describe conditions before the lab started. The [later balance checks](../results/deposits/observations.csv) confirmed the test deposits. Earlier shortfalls remain visible in the record.

The providers consented to termination at epochs 4,333,509 and 4,333,510. Both rails still had 24 epochs left to settle. A first settlement attempt failed. Final settlement succeeded after the following deadlines, and both datasets were cleaned up. The [final inventory](../results/cleanup/report.json) recorded zero remaining instances, disks and addresses. The [cost estimate](../results/cleanup/cost.csv) was USD 5.25 before tax and credits. The archive contains no final invoice.

The two report intervals overlap. Counting each transaction hash and log index once gives eight proof events and eight settlement events across the two test reports, excluding later cleanup.
