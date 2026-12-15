# Calibration restart

**PASS** for end-to-end recovery.

Chain 314159, epochs 4,332,288 to 4,333,254, 2 original datasets.
Verified 7 accepted proofs, 0 payee retargets and 6 settlement events against receipts and block transactions.

The service interruption lasted 7,545 seconds. The target missed 1 complete proving window.
The journal records no extra proving repair between restart and recovery.

The verifier recorded an overdue proof 256 seconds after deadline 4,333,005 at finalized height 4,333,008.

The [first accepted proof](https://filecoin-testnet.blockscout.com/tx/0xc2b45d9463d3059b14c08633647e30ee5a17bac905b556765bb8a7a418241629) arrived at epoch 4,333,228, 6,433 seconds after restart.

## Periods and payments

Gross amounts are in test USDFC base units. Each amount below covers exactly one period. A pending period or a combined settlement has no separate amount here.

| Dataset | Rail | Deadline | Proof | Gross |
|---:|---:|---:|---|---:|
| 62863 | 71255 | 4,333,005 | OVERDUE | [0](https://filecoin-testnet.blockscout.com/tx/0xebb872c925a67ed4b2f13098dc3d887413545828f98728346253a839736a6825) |
| 62863 | 71255 | 4,333,245 | SUCCESS | [333339956267280](https://filecoin-testnet.blockscout.com/tx/0x5a8ccc8f579c3f1199458b8b6f7f33872affffd3795731696d9df35c845129b9) |
| 62864 | 71256 | 4,333,006 | SUCCESS | [333339956267280](https://filecoin-testnet.blockscout.com/tx/0x4fe9281622360ac7afe4285b232c251e028d0d51e3f7f105094e7379f595f49f) |
| 62864 | 71256 | 4,333,246 | SUCCESS | [333339956267280](https://filecoin-testnet.blockscout.com/tx/0x50bd7c17d7b742d2de8f4c9994420b700014f751dc5aaa539727e80f43644254) |

See [events](events.csv) for transactions and [periods](periods.csv) for deadline coverage. A payment rail can advance through a missed period with zero payment. A positive settlement may cover several periods.
