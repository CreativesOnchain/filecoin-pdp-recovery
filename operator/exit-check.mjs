/* Read-only simulation for the two terminated rails. No signer, no writes to chain. */
import {createPublicClient, http} from 'viem'
import {calibration} from '@filoz/synapse-core/chains'
import {settleRailCall, getRail, accounts} from '@filoz/synapse-core/pay'
import {lab} from './dev.mjs'

const client = createPublicClient({chain:calibration,transport:http('https://api.calibration.node.glif.io/rpc/v1')})
async function read() {
  if (await client.getChainId() !== 314159) throw Error('network')
  const height=await client.getBlockNumber({cacheTime:0})
  const rows=[]
  for (const [role,railId] of [['target',71255n],['control',71256n]]) {
    const funds=await accounts(client,{address:lab[role].address})
    let rail
    try {
      rail=await getRail(client,{railId})
    } catch(e) {
      const status=e.cause?.data?.errorName
      if (status!=='RailInactiveOrSettled') throw e
      rows.push({role,railId,funds,status})
      continue
    }
    const entry={role,railId,funds,rail}
    if (rail && rail.endEpoch>0n) {
      if (rail.from.toLowerCase()!==lab.client.address.toLowerCase()) throw Error('payer')
      try {
        const request=settleRailCall({chain:calibration,railId,untilEpoch:height})
        const simulation=await client.simulateContract({...request,account:lab.client.address,blockNumber:height})
        entry.preview=simulation.result ?? null
      } catch(e) {
        entry.error=e.cause?.data?.errorName || e.name
        entry.reason=String(e.shortMessage||'').slice(0,250)
      }
    }
    rows.push(entry)
  }
  console.log(JSON.stringify({height,rows},(_,v)=>typeof v==='bigint'? v.toString():v,2))
}
read().catch(e=>{console.log(e.name,e.message.slice(0,180));process.exitCode=2})
