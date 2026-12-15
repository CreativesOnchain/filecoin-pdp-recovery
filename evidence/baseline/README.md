# Filecoin PDP recovery checks

This pilot follows 25 existing Filecoin mainnet data sets before and after their payment rails changed. All 25 were live at five observed heights. Five still showed the December 1 last-proven value on December 7. They warrant a check even though other data sets at the same providers had moved forward.

Open [index.html](index.html) locally to filter by provider and observation date. [pilot.json](pilot.json) contains the historical results for other tools. To regenerate both files from the captures run `python publish.py`. They are historical records, with no live feed.

## Reproduce the finding

Use Python 3.9 or newer. On Windows, replace `python` with `py` if needed. The default run is offline. It needs no wallet, packages, access keys or node.

```sh
python recovery.py
python proof851/verify.py
python -m unittest -v
```

Open [pilot.csv](pilot.csv) to see all 125 rows. To regenerate it at a new path use `python recovery.py --csv comparison.csv`. The program refuses to overwrite an existing CSV. An incomplete or inconsistent capture exits with a nonzero code. A successful replay verifies the observations, not the health of a provider.

| UTC observation in 2026 | Epoch | Rail ID changed | Last-proven field advanced | Still at initial value |
|---|---:|---:|---:|---:|
| Dec 1 12:00 | 6,594,000 | Baseline | Baseline | Baseline |
| Dec 2 18:16 | 6,597,632 | 19 | 4 | 21 |
| Dec 4 12:43 | 6,602,726 | 25 | 20 | 5 |
| Dec 7 15:03:30 | 6,611,647 | 25 | 20 | 5 |
| Dec 13 07:20 | 6,628,000 | 25 | 25 | 0 |

Every column compares with December 1. On December 7, all 20 advancing values were later than the December 4 observation. By December 13 all 25 were later than the December 7 observation.

## How the cases were selected

This is a retrospective, incident-enriched sample. It cannot estimate a network failure rate or prospective alert accuracy.

- The discovery file contains 36 `railToDataSet` reads at epoch 6,597,632. The range starts at 3,204, increments by eight and ends at 3,484. It was chosen around known case 851, on rail 3,236. All 19 positive results were retained. They mapped to provider 1. The other 17 returned zero and are excluded. This is not a census.
- Three further IDs (1225, 1493, 1655) come from [Dealbot 794](https://github.com/FilOzone/dealbot/issues/794). Three (1477, 1492, 1607) come from [Cello's comment](https://github.com/filecoin-project/curio/issues/1714#issuecomment-7515038223). They cover providers 2, 36 and 37. The sample does not cover provider 32.
- IDs 550 and 851 at provider 1 and 1477, 1492 and 1607 at provider 36 had unchanged fields on both December 4 and 7. Cello specifically reported a manual scheduling reset on its three. Provider 1 reported manual recovery of 851. This evidence does not assign a cause to 550.
- For data set 1655 the [retarget transaction](https://filecoin.blockscout.com/tx/0xacca938f1dd38775be5e45bd3d239236b25944f875492a280b0b876d566121d8) was at epoch 6,602,726. The program checks rail 2743 one epoch earlier and 3518 at the transaction height. Its last-proven value at that transition was 6,602,473, which predates the change. Progress versus December 1 alone would not establish a post-change proof.

## Where the numbers came from

Blockscout historical contract reads on Filecoin mainnet, chain 314, collected December 14 UTC (December 13 in Toronto). Each JSON file in [evidence](evidence/) records the call targets, calldata, order and unmodified return byte strings from Multicall3 `tryAggregate(false, calls)`. There are seven batches with 552 subcalls. Five checkpoints × 25 sets × four fields give 500, with 36 discovery reads and 16 reads at the additional boundary height. The [851 case](proof851/README.md) has six separate decoded observations including both sides of the field change. The SHA-256 manifest protects against accidental change. The capture is a record from one service, not a cryptographic state proof.

| Field | Source | Interpretation |
|---|---|---|
| Initial and current rail | FWSS v1.7 getDataSet, zero-based word 0 | Identifies the payment channel. An ID change alone establishes no settlement. |
| Provider, data set, end | Same tuple, words 9, 12 and 8 | Provider ID, data set ID and recorded end epoch. The 13-word shape is checked. |
| Live | PDPVerifier dataSetLive | The set exists and is outside cleanup mode. |
| Leaves | getDataSetLeafCount | Nonzero at all sampled heights. Quantity can change without a proof. |
| Last | getDataSetLastProvenEpoch | A field that can also be written at creation, initialization or emptying. Verify a successful PossessionProven event to claim an accepted proof. |

[Contract addresses and generated ABI](https://github.com/FilOzone/synapse-sdk/blob/562c82f9e1d17deaf33af9ccf7c357d26bdc69ba/packages/synapse-core/src/abis/generated.ts) · [Verifier source](https://github.com/FilOzone/pdp/blob/591b8746fe6e678ed1ed1abb7f84c295a9389d73/src/PDPVerifier.sol) · [Network settings](https://github.com/FilOzone/synapse-sdk/blob/562c82f9e1d17deaf33af9ccf7c357d26bdc69ba/packages/synapse-core/src/chains.ts) · [FWSS payment rules](https://github.com/FilOzone/filecoin-services/blob/c9a022fec30eab123e142cde686cf29ed8d995aa/SPEC.md#L220-L247)

## Optional independent replay

Set the environment variable `FILECOIN_RPC_URL` to a Filecoin mainnet endpoint that serves the historical heights. These optional modes use read-only calls, including individual contract reads instead of the original batches. Respect the endpoint's usage limits. An archive provider may charge for queries.

```sh
python recovery.py --online
python proof851/verify.py --online
python recovery.py --ids 1477 1493 --heights 6594000 6611647 --csv cello.csv
```

The full check compares 552 returned values byte for byte. The custom mode takes up to 25 distinct live IDs and two supplied heights. Use finalized heights under the supported contract layout. Use only the initial replay to verify the published result. Custom runs are separate observations. Missing archive history, a deleted set that cannot be read, an ABI mismatch or a provider ID change stops the comparison. There is no fallback to latest state. A readable ended or empty set is marked for lifecycle review.

The offline replay and negative controls ran locally. The direct RPC path was tested against a local HTTP server serving the captures. It has not been repeated end to end against a second live archive. The pilot did not retrieve customer bytes, run a test provider or verify payment amounts. It makes no claim of data loss, lost revenue or a current outage.
