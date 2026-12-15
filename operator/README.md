# Calibration lab tools

These scripts record how the December 2026 experiment was run. The original providers were retired and the addresses in the captures are historical. Use the [offline replay](../README.md#run-the-offline-checks) to verify the published results. It never invokes these scripts.

## Optional contract decoding

The following commands use Node.js 24 and the versions in the package lock. Run them from this directory. Installation downloads dependencies. The three checks read local data and require no signing key.

```sh
npm ci --ignore-scripts
node crosscheck.mjs
node provider.mjs vectors
node provider.mjs dev-check
```

The decoder checks historical FWSS views, accepted proofs, payment events, prospective results and public Calibration lifecycle records. The other commands regenerate the two test vectors and check the development registration encoding.

## What the lab scripts do

| Files | Purpose |
|---|---|
| `stack.sh`, `forest.yaml`, `https.conf.in` | Configure the pinned Skiff build, chain node and HTTPS endpoint. |
| `sample.py`, `status.mjs` | Record host and contract observations. |
| `interruption.sh` | Stop the target Skiff service, check the deadline and restart the original container. |
| `scheduler_trial.py`, `scheduler_client.py` | Pause new work through the local scheduler, sample its state and resume scheduling. |
| `provider.mjs`, `dev.mjs` | Generate test data and encode registrations. Live modes also register providers, upload pieces and submit transactions. |
| `exit-check.mjs`, `retire.mjs` | Check settlement readiness, remove offerings, revoke payment approval and withdraw remaining test funds. |
| `limit-egress.sh` | Limit outgoing traffic on the temporary lab host. |

A new live test requires two isolated providers under the operator's control, separate Calibration accounts, fresh HTTPS endpoints, dedicated storage and a new working directory. The original scripts bind live actions to the lab identities. The published addresses are for verification only. No private keys or cloud credentials are distributed.

The [experiment log](../docs/experiments.md) records the actual sequence, including the failed upload, retry and delayed final settlement.
