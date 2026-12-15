# How the verifier decides

## What an operator needs to establish

For each dataset, keep the chain ID, provider ID, dataset ID, original PieceCID, file digest and payment rail together. A replacement dataset could be healthy while the original one still has a problem. In a restart test the verifier rejects a changed identity. In the mainnet history it follows each recorded payee retarget to the replacement rail.

The inputs come from three sources. Contract calls and transaction receipts describe chain state. HTTP observations record file length, digest, URL path and timing. Local samples and journals document the service state and operator actions. A second saved RPC transcript checks the restart's chain results. It cannot authenticate the local clock, HTTP exchange or operator journal.

## Accepted proofs and expired windows

The verifier uses the activation epoch, period length and challenge window returned by Filecoin Warm Storage Service (FWSS). For zero based period `j`, the deadline is `activation + (j + 1) * period_length`. Both ends of the interval from `deadline - challenge_window` to `deadline` are inclusive.

| Recorded network | Chain ID | Period length in epochs | Challenge window parameter in epochs |
|---|---:|---:|---:|
| Mainnet | 314 | 2,880 | 60 |
| Calibration | 314159 | 240 | 20 |

An epoch spans 30 seconds. A proof counts when a matching `PossessionProven` event belongs to a successful receipt and agrees with the contract's proven flag. The verifier checks the emitter, dataset ID, block hash, transaction position, log index and challenge count. It relies on the contract for cryptographic proof verification.

An unproven period stays pending through its deadline. After the deadline, a complete observation with no accepted proof and an unset proven flag can establish a miss. Inconsistent flags, incomplete logs or an unavailable RPC response cannot establish a miss. A change to the last proven field alone is insufficient because other lifecycle operations can write it.

See the [proof classifier](../pdp/audit.py), [contract reads](../pdp/chain.py), [PDP verifier](https://github.com/FilOzone/pdp/blob/591b8746fe6e678ed1ed1abb7f84c295a9389d73/src/PDPVerifier.sol) and [FWSS proving rules](https://github.com/FilOzone/filecoin-services/blob/c9a022fec30eab123e142cde686cf29ed8d995aa/service_contracts/src/modules/FWSSProvingModule.sol).

## Retrieval

Each provider had its own deterministic 1 MiB payload. The [payload generator](../pdp/content.py) derives the bytes from a fixed label and role, then computes the PieceCID and SHA256 digest. The observer fetched the entire file directly from the provider using the original PieceCID. A valid read requires the expected path, successful response, byte count and digest. The replay regenerates the test vectors and compares them with recorded observations. It does not contact the retired endpoints.

## Payments

The settlement cursor records the last epoch the rail has processed. It can advance through a missed period with zero payment. For an isolated period the verifier matches the two consecutive settlement boundaries to the same rail, then reads the gross amount from `RailSettled`.

* **Zero** means a confirmed settlement covered that period and recorded zero gross payment.
* **Positive** means the receipt recorded a positive amount. A single payment covering several periods cannot establish the individual amounts.
* **Outstanding** means the observed cursor had yet to cover the relevant interval. The amount remains unresolved.

The [ledger](../pdp/ledger.py) checks that gross equals net plus commission and network fee. The [charge records](../results/cleanup/charges.csv) separate streaming settlements from one time charges. All token amounts use integer base units, with 18 decimal places for USDFC. Test FIL gas and cloud costs are separate.

## Reading the three verdicts

The [restart test](../pdp/experiment.py) needs a preexisting healthy pair, a complete missed target window, a finalized overdue decision before restart and a healthy control. A pass also requires a new proof on the same dataset within two full opportunities, a matching file after that proof, positive settlement covering it and a complete journal with no further repair recorded. A detected failure of a recovery criterion can produce `FAIL`. A compromised control or insufficient observation produces `INCONCLUSIVE`.

The [scheduler test](../pdp/scheduler_result.py) asks whether an exact read succeeded inside a missed target window while the control proved. Its pass answers that question only.

The [historical study](../results/mainnet/report.md) can identify accepted proofs and missed deadlines. Recovery remains inconclusive because the sample has no controlled stop, byte comparison or complete intervention history.

## Mainnet sampling

The historical study followed 25 IDs between epochs 6,594,000 and 6,628,000. A rail scan around dataset 851 produced 19 positive mappings. Six additional IDs came from [Dealbot issue 794](https://github.com/FilOzone/dealbot/issues/794) and a [Curio incident report](https://github.com/filecoin-project/curio/issues/1714#issuecomment-7515038223). This deliberate sampling cannot estimate a network failure rate. The study counts a window only when it opened strictly after the retarget. Count distinct dataset and period pairs because one period can span two rails.

Of the 25 datasets, five missed 23 complete windows in total. All 25 subsequently proved. At provider 36, dataset 1493 proved in its first complete window while 1477, 1492 and 1607 each missed four. A timing relationship alone cannot establish why a proof was missed. The recorded incidents predate the [scheduling](https://github.com/filecoin-project/curio/pull/1717) and [worker change](https://github.com/filecoin-project/curio/pull/1718) fixes.

On December 14 a separate [prospective study](../evidence/prospective/rule.md) excluded those 25 IDs. It selected five eligible IDs by upcoming opening time, before their windows began. All five proved. This small sample contains no fault with which to measure detection sensitivity.

## Files and integrity

The [baseline](../evidence/baseline/README.md) preserves the initial field comparison. The [saved RPC calls](../evidence/captures/) support the event checks. The [controlled observations](../evidence/owned/) include both successful and failed attempts. The public setup notes omit unrelated account and desktop details. The raw proof, payment and retrieval records retain their original values.

Each group in [evidence](../evidence/) has a SHA256 manifest. The replay also compares regenerated reports against the [result checksums](../results/CHECKSUMS.sha256). These checks detect file changes. They do not independently verify chain consensus or the time when local evidence was recorded.
