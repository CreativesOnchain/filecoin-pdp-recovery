/* Read-only, unfinalized Calibration registry and Filecoin Pay snapshot. */
import {createPublicClient, http} from 'viem'
import {calibration} from '@filoz/synapse-core/chains'
import {getPDPProviderByAddress} from '@filoz/synapse-core/sp-registry'
import {accounts, operatorApprovals, getRailsForPayerAndToken} from '@filoz/synapse-core/pay'
import {lab, owned} from './dev.mjs'

const client = createPublicClient({
  chain: calibration, transport: http('https://api.calibration.node.glif.io/rpc/v1'),
})
async function snapshot() {
  if (await client.getChainId() !== 314159) throw Error('Wrong chain')
  const start = await client.getBlockNumber({cacheTime:0})
  const providers = {}
  for (const role of ['target','control']) {
    const p = await getPDPProviderByAddress(client, {address:lab[role].address})
    if (!p) {
      providers[role] = null
      continue
    }
    owned(p,role,new URL(p.pdp.serviceURL).origin)
    providers[role] = {id:p.id, worker:p.serviceProvider, payee:p.payee,
      min:p.pdp.minPieceSizeInBytes, max:p.pdp.maxPieceSizeInBytes,
      active:p.isActive, dev:p.pdp.extraCapabilities.serviceStatus,
      capacity:p.pdp.extraCapabilities.capacityGiB}
  }
  const {address} = lab.client
  const balance = await accounts(client, {address})
  const approval = await operatorApprovals(client, {address})
  const rails = await getRailsForPayerAndToken(client, {payer:address,offset:0n,limit:10n})
  const end = await client.getBlockNumber({cacheTime:0})
  console.log(JSON.stringify({chain:314159,start,end,providers,balance,approval,rails},
    (_,v)=>typeof v==='bigint'?v.toString():v,2))
}
snapshot().catch(err => { console.error(err.name,err.shortMessage || 'Status unavailable');process.exitCode=2 })
