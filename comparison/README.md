# Comparing the dataset check with Dealbot

The two checks answer different questions. The dataset verifier checks whether a particular window expired without an accepted proof. Dealbot estimates how many whole proving periods a provider's indexed sets are overdue. It also records confirmed fault totals separately.

## Offline calculation

Run `python -B comparison/verify.py` from the repository root. The full replay runs this check automatically. It uses the [saved transaction fields and logs](observations.json) and the [restart](../results/restart/detection.csv) and [scheduler](../results/cordon/detection.csv) decisions.

Both providers registered with [serviceStatus=dev](https://probelab.io/filecoin/foc/methodology/approval-criteria/), which opts them out of normal Dealbot testing. The comparison models a single eligible proof set with a current index at each recorded finalized height. It does not measure live alerts, polling latency or notification delivery.

| Input or result | Service restart | Scheduler pause |
|---|---:|---:|
| Evaluation height | 4,333,008 | 4,333,488 |
| Reconstructed indexed deadline | 4,332,765 | 4,333,485 |
| Deadline of the missed window | 4,333,005 | 4,333,485 |
| Whole overdue periods contributed by this set | 1 | 0 |
| Dataset verdict | Overdue | Overdue |
| Subsequent fault record at epoch | [4,333,015](https://filecoin-testnet.blockscout.com/tx/0x89edd6f92e9b8bb44c1bd3e559d69821396b5bb578581704b38509bd066d2875) | [4,333,496](https://filecoin-testnet.blockscout.com/tx/0xca10ca3debeea2e6fabea52f59204912a0925e991939a5863bba38e89e8db7d0) |

The [Dealbot query](https://github.com/FilOzone/dealbot/blob/53f68080368ee36b843f56abc55a762bd4724a9b/apps/backend/src/pdp-subgraph/queries.ts#L2-L14) selects proving sets with past deadlines. The [overdue calculation](https://github.com/FilOzone/dealbot/blob/53f68080368ee36b843f56abc55a762bd4724a9b/apps/backend/src/data-retention/data-retention.service.ts#L374-L395) uses integer division. For a past deadline and a nonzero period, the contribution is `(height - indexed_deadline - 1) // period_length`.

During the restart the [index](https://github.com/FilOzone/pdp-explorer/blob/0c1f0308a8ffc8265929c2a688d9c98447c32226/subgraph/src/pdp-verifier.ts#L810-L864) would still have pointed to the prior deadline. The numerator was 242 epochs, yielding one whole period of 240 epochs. Before the scheduler pause, the [next period had already been scheduled](https://filecoin-testnet.blockscout.com/tx/0x7e2e7be3a27e2762e42c63858956a62f749c31b2d786cd05d878349140cf9068). That left just two epochs in the numerator, yielding zero whole periods. The dataset check could already establish the missed window from the contract flag and proof logs.

Both faults appear in later onchain records. A zero estimate at the second checkpoint does not establish that Dealbot missed a live incident.

## Three mainnet rail changes

[Dealbot issue 794](https://github.com/FilOzone/dealbot/issues/794) identifies three datasets whose payment rails changed. The replay follows those same IDs through mainnet epoch 6,628,000. The sample deliberately includes these known cases.

| Dataset | Old rail | New rail | First full window after change | Positive settlements on new rail |
|---|---:|---:|---|---:|
| [1225](https://filecoin.blockscout.com/tx/0x2b0d84ca8727aeb931927791207c2bc7e24087b7b77c657c338c0ad1fb1076d0) | 2160 | 3490 | Proven | 0 |
| [1493](https://filecoin.blockscout.com/tx/0x47b7d71aa368fcff15313b4da8b15dd4630aa0eea6adf23eb769c3dfc3412515) | 2562 | 3503 | Proven | 0 |
| [1655](https://filecoin.blockscout.com/tx/0xacca938f1dd38775be5e45bd3d239236b25944f875492a280b0b876d566121d8) | 2743 | 3518 | Proven | 2 |

The first two rows show zero **events** on the replacement rail during the observation interval. Their payment outcomes remain unresolved. In the controlled Calibration tests, a settlement event explicitly recorded a zero **amount** for the affected target period. The [mainnet event log](../results/mainnet/events.csv) preserves the distinction.
