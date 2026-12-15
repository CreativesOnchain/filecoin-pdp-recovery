# Filecoin PDP data set 851

At Filecoin mainnet epoch 6,611,647, the verifier returned `true` for `dataSetLive(851)`. Its last-proven field still read 6,565,538. At block 6,614,497 it still held that value. One block later the field advanced to 6,614,498. The two recorded epochs are 48,960 epochs apart, exactly 17 days at 30 seconds per epoch.

[Curio issue 1714](https://github.com/filecoin-project/curio/issues/1714) describes the worker change, repeated scheduling failures and manual intervention. [The operator’s follow-up](https://github.com/filecoin-project/curio/pull/1717#issuecomment-7561064699) identifies the successful proof at 6,614,498. Curio merged [1717](https://github.com/filecoin-project/curio/pull/1717) and [1718](https://github.com/filecoin-project/curio/pull/1718) on December 11, after the recorded recovery.

## Run the checks

Python 3.9 or later suffices. No package installation, wallet or transaction is needed. From this folder run

```sh
python verify.py
```

This checks the saved values and interval arithmetic offline. To compare with independent historical state, set the environment variable `FILECOIN_RPC_URL` to an archive-capable Filecoin mainnet JSON-RPC endpoint, then run

```sh
python verify.py --online
```

The online mode checks chain ID 314 and makes six read-only `eth_call` requests at the exact block numbers. The script exits with an error on missing state or disagreement. Some public nodes prune old state. No fallback to current state is used.

## Scope of evidence

`blockscout.json` contains the decoded data fields from six distinct successful Blockscout contract queries. The calls used the mainnet PDPVerifier address and data set 851. The separate query for epoch 6,565,538 exceeded the provider’s historical range. That earlier value comes from the subsequent successful calls. The online replay uses ordinary JSON-RPC and requires historical access for blocks 6,597,247 through 6,614,498.

In [PDPVerifier](https://github.com/FilOzone/pdp/blob/591b8746fe6e678ed1ed1abb7f84c295a9389d73/src/PDPVerifier.sol#L367-L370), live means the data set exists and is outside cleanup mode. That status alone cannot establish proof freshness. The last-proven field can also change during creation, initialization or emptying. These readings do not establish a lost file, a missed payment, the total number of missed proofs or how much of the interval the retry behavior caused. They do not measure the performance of the December 11 patches.

[Contract addresses](https://github.com/FilOzone/synapse-sdk/blob/562c82f9e1d17deaf33af9ccf7c357d26bdc69ba/packages/synapse-core/src/abis/generated.ts) · [Epoch timing](https://github.com/FilOzone/synapse-sdk/blob/562c82f9e1d17deaf33af9ccf7c357d26bdc69ba/packages/synapse-core/src/chains.ts) · [ABI](https://github.com/filecoin-project/curio/blob/83dd053e58ae0d43408a00c910b31247a9e4eba8/pdp/contract/PDPVerifier.abi) · [Selectors](https://github.com/filecoin-project/curio/blob/83dd053e58ae0d43408a00c910b31247a9e4eba8/pdp/contract/PDPVerifier.go)
