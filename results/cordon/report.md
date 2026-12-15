# Calibration scheduler pause

**PASS** for a byte-verified direct read during a missed target proving window.

Chain 314159, epochs 4,333,010 to 4,333,502, 2 original datasets.
Verified 3 accepted proofs, 0 payee retargets and 8 settlement events against receipts and block transactions.

The operator paused new task assignments for 1761 seconds. The largest interval between scheduler samples was 35 seconds.
The target file comparison returned PASS. The control returned its original file and proved.
Only the scheduler was paused. The test covers one read per provider during the target window. It did not track a second recovery proof.

The verifier recorded the miss 286 seconds after deadline 4,333,485 at finalized height 4,333,488.

## Periods and payments

Gross amounts are in test USDFC base units. Each amount below covers exactly one period. A pending period or a combined settlement has no separate amount here.

| Dataset | Rail | Deadline | Proof | Gross |
|---:|---:|---:|---|---:|
| 62863 | 71255 | 4,333,245 | SUCCESS | [333339956267280](https://filecoin-testnet.blockscout.com/tx/0x5a8ccc8f579c3f1199458b8b6f7f33872affffd3795731696d9df35c845129b9) |
| 62863 | 71255 | 4,333,485 | OVERDUE | [0](https://filecoin-testnet.blockscout.com/tx/0x1be777a2215df77a7cd2d735fb0173362a7f1d7440b78f4791db6c437ab97c12) |
| 62864 | 71256 | 4,333,246 | SUCCESS | [333339956267280](https://filecoin-testnet.blockscout.com/tx/0x50bd7c17d7b742d2de8f4c9994420b700014f751dc5aaa539727e80f43644254) |
| 62864 | 71256 | 4,333,486 | SUCCESS | [333339956267280](https://filecoin-testnet.blockscout.com/tx/0x2080b259a15f98a1e19c95c80490b7940234f6d80241ca61efc3066eaee46a26) |

See [events](events.csv) for transactions and [periods](periods.csv) for deadline coverage. A payment rail can advance through a missed period with zero payment. A positive settlement may cover several periods.
