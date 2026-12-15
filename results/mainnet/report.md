# Mainnet payment rail changes

**INCONCLUSIVE** for end-to-end recovery.

Chain 314, epochs 6,594,000 to 6,628,000, 25 original datasets.
Verified 232 accepted proofs, 25 payee retargets and 4 settlement events against receipts and block transactions.

This historical sample contains public chain records only. It lacks a controlled restart, direct file reads and a complete record of operator actions.

25 of 25 datasets have an accepted proof after their last observed rail change. 5 missed at least one full challenge window after that change (23 faulted periods). Timing alone cannot identify a cause.

## What the first deadline showed

At the epoch after each first complete window, 20 datasets had a proof receipt and a matching contract flag. The five listed below remained active on their new rails. Their first misses were visible in archived state before December 7. This analysis was retrospective.

| Dataset | Provider | New rail | First missed deadline | Check epoch |
|---:|---:|---:|---:|---:|
| 550 | 1 | 3212 | 6597380 | 6597381 |
| 851 | 1 | 3236 | 6600154 | 6600155 |
| 1477 | 36 | 3496 | 6605150 | 6605151 |
| 1492 | 36 | 3502 | 6605143 | 6605144 |
| 1607 | 36 | 3509 | 6605155 | 6605156 |

Provider 36 illustrates why a provider-level recovery signal can be misleading. 1493 proved in its first complete window. 1477, 1492 and 1607 each missed four.

## Dataset 851

FWSS marked periods 219 and 236 proven. 16 intervening periods were unproven after their deadlines. The last proven epochs are 17 days apart. The duration of any service outage is unknown.
The next challenge changed from 6,568,414 to 6,614,494 at 6,611,696. The operator reported a manual reset.

Accepted at [6,614,498](https://filecoin.blockscout.com/tx/0x7d72ea9dad0130374a3d448177f9c5620cc706cc5553e0945ce86888cbc3dd05).

## Settlement evidence

Dataset 1225 settled on its original rail before retargeting. Only 1429 and 1655 show positive settlement events on replacement rails in this interval. The remaining replacement rails showed no settlement beyond their creation epoch. Their payment outcomes remain unknown.

| Dataset | Rail | Settlement block | Settled through | Gross | Net |
|---:|---:|---:|---:|---:|---:|
| 1429 | 3300 | [6623085](https://filecoin.blockscout.com/tx/0xb80fbdc01b2183dff77f2fc52de67c77691097683865c2f881bf4cb7c6ae2950) | 6621807 | 117242906554621316 | 116656692021848209 |
| 1225 | 2160 | [6599567](https://filecoin.blockscout.com/tx/0x835b8deca0ef0ee479bd2b61931bb07d6c678e01b630c68f3c259898bd72965d) | 6597013 | 49999999999968000 | 49749999999968160 |
| 1655 | 3518 | [6611196](https://filecoin.blockscout.com/tx/0x5adfd9b6726ce9088cedae04cda6541f76cb2cae654750b751487ba181d2005d) | 6611170 | 12230273509210573 | 12169122141664520 |
| 1655 | 3518 | [6619844](https://filecoin.blockscout.com/tx/0x18aa57ae8020df942c3b468a105e89fb5569ff2fd5f8cbffda54b9103e2a5e38) | 6619810 | 12581813980893355 | 12518904910988888 |

Amounts are integer USDFC base units. This covers PDP streaming rails only.

## Same IDs across rail changes

Misses count only expired windows that opened strictly after the last retarget. Elapsed hours run from the retarget transaction to the next verified proof. The cursor is the final rail’s settled-through epoch. It can start at rail creation.

| ID | Provider | Rails | First proof after change | Hours | Misses | Cursor | Intervention |
|---:|---:|:---|---:|---:|---:|---:|:---|
| 474 | 1 | 585 → 3204 | 6599652 | 19.72 | 0 | 6597286 | unknown |
| 550 | 1 | 706 → 3212 | 6614604 | 144.31 | 6 | 6597287 | unknown |
| 722 | 1 | 1058 → 3220 | 6597923 | 5.30 | 0 | 6597287 | unknown |
| 774 | 1 | 1162 → 3228 | 6598755 | 12.22 | 0 | 6597288 | unknown |
| 851 | 1 | 1316 → 3236 | 6614498 | 143.41 | 5 | 6597289 | [reported](https://github.com/filecoin-project/curio/pull/1717#issuecomment-7561064699) |
| 1122 | 1 | 1872 → 3244 | 6597753 | 3.86 | 0 | 6597290 | unknown |
| 1208 | 1 | 2107 → 3260 | 6599480 | 18.24 | 0 | 6597291 | unknown |
| 1218 | 1 | 2146 → 3268 | 6597490 | 1.66 | 0 | 6597291 | unknown |
| 1331 | 1 | 2352 → 3284 | 6599822 | 21.08 | 0 | 6597292 | unknown |
| 1429 | 1 | 2489 → 3300 | 6598710 | 11.81 | 0 | 6621807 | unknown |
| 1437 | 1 | 2497 → 3308 | 6598831 | 12.81 | 0 | 6597294 | unknown |
| 1597 | 1 | 2681 → 3316 | 6597443 | 1.23 | 0 | 6597295 | unknown |
| 1627 | 1 | 2711 → 3324 | 6598769 | 12.28 | 0 | 6597295 | unknown |
| 1651 | 1 | 2739 → 3332 | 6597492 | 1.63 | 0 | 6597296 | unknown |
| 1730 | 1 | 2819 → 3340 | 6599644 | 19.56 | 0 | 6597297 | unknown |
| 1770 | 1 | 2874 → 3348 | 6598404 | 9.22 | 0 | 6597297 | unknown |
| 1852 | 1 | 2960 → 3356 | 6599412 | 17.62 | 0 | 6597298 | unknown |
| 1907 | 1 | 3017 → 3364 | 6599379 | 17.33 | 0 | 6597299 | unknown |
| 1954 | 1 | 3064 → 3372 | 6599247 | 16.23 | 0 | 6597300 | unknown |
| 1225 | 2 | 2160 → 3490 | 6602716 | 8.43 | 0 | 6601704 | unknown |
| 1493 | 36 | 2562 → 3503 | 6605573 | 23.84 | 0 | 6602712 | unknown |
| 1655 | 37 | 2743 → 3518 | 6605353 | 21.89 | 0 | 6619810 | unknown |
| 1477 | 36 | 2546 → 3496 | 6616613 | 115.84 | 4 | 6602712 | [reported](https://github.com/filecoin-project/curio/issues/1714#issuecomment-7515038223) |
| 1492 | 36 | 2561 → 3502 | 6616606 | 115.78 | 4 | 6602712 | [reported](https://github.com/filecoin-project/curio/issues/1714#issuecomment-7515038223) |
| 1607 | 36 | 2691 → 3509 | 6616618 | 115.88 | 4 | 6602713 | [reported](https://github.com/filecoin-project/curio/issues/1714#issuecomment-7515038223) |

The sample includes known incidents and cannot estimate network failure rates. Operator statements describe actions. They cannot establish that a reset was necessary.

See [events](events.csv) for transactions and [periods](periods.csv) for deadline coverage. A payment rail can advance through a missed period with zero payment. A positive settlement may cover several periods.
