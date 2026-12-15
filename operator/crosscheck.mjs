/* Independent, offline ABI check with the pinned Synapse Core distribution. */
import { readFileSync, readdirSync } from 'node:fs'
import { strict as assert } from 'node:assert'
import { decodeEventLog, decodeFunctionData, decodeFunctionResult } from 'viem'
import { mainnet, calibration } from '@filoz/synapse-core/chains'

const load = path => JSON.parse(readFileSync(new URL('../' + path, import.meta.url)))
const report = load('results/mainnet/report.json')
const { pdp, fwss, filecoinPay } = mainnet.contracts
const abi = new Map([pdp,fwss,filecoinPay].map(c => [c.address.toLowerCase(),c.abi]))
const index = new Map()
for (const s of report.sets) {
  for (const e of [...s.proofs,...s.moves,...s.rails.flatMap(r=>r.settlement_events)]) {
    const key = e.tx + '/' + e.log_index
    assert(!index.has(key))
    index.set(key,e)
  }
}
const counts = {views:0,proofs:0,retargets:0,settlements:0}
for (const [method,params,answer] of load('evidence/captures/direct.json')) {
  if (method!=='eth_call' || params[0].to!==fwss.address.toLowerCase()) continue
  const {functionName,args} = decodeFunctionData({abi:fwss.abi,data:params[0].data})
  if (functionName!=='getDataSet') continue
  const ds = decodeFunctionResult({abi:fwss.abi,functionName,data:answer})
  const row = report.observations.find(x=>x.epoch===Number(params[1]) && x.dataset===Number(args[0]))
  assert(row && ds.dataSetId===args[0] && ds.providerId===BigInt(row.provider))
  assert(ds.pdpRailId===BigInt(row.rail) && ds.payee.toLowerCase()===row.payee)
  assert.equal(ds.serviceProvider.toLowerCase(),row.creation_provider)
  counts.views++
}
for (const [method,,answer] of load('evidence/captures/mainnet.json')) {
  if (method!=='eth_getLogs') continue
  for (const log of answer) {
    const id = log.transactionHash + '/' + Number(log.logIndex)
    const event = index.get(id)
    assert(event && event.block_hash===log.blockHash && event.epoch===Number(log.blockNumber))
    const {eventName,args} = decodeEventLog({abi:abi.get(log.address.toLowerCase()),
      data:log.data,topics:log.topics,strict:true})
    if (eventName==='PossessionProven') {
      assert(event.kind==='proof' && args.setId===BigInt(event.dataset))
      assert.equal(args.challenges.length,event.challenges)
      counts.proofs++
    } else if (eventName==='DataSetPayeeRetargeted') {
      assert(event.kind==='retarget' && args.dataSetId===BigInt(event.dataset))
      assert.equal(args.oldPdpRailId,BigInt(event.previous))
      assert.equal(args.newPdpRailId,BigInt(event.rail))
      assert.equal(args.newPayee.toLowerCase(),event.to_payee)
      assert.equal(args.oldPayee.toLowerCase(),event.from_payee)
      counts.retargets++
    } else {
      assert(eventName==='RailSettled' && event.kind==='settlement')
      assert.equal(args.railId,BigInt(event.rail))
      assert.equal(args.totalSettledAmount,BigInt(event.gross))
      assert.equal(args.totalNetPayeeAmount,BigInt(event.net))
      assert.equal(args.settledUpTo,BigInt(event.through))
      counts.settlements++
    }
    index.delete(id)
  }
}
assert.equal(index.size,0)
assert.equal(report.calibration_settings.token,calibration.contracts.usdfc.address.toLowerCase())
assert.deepEqual(counts,{views:129,proofs:232,retargets:25,settlements:4})
const prospective=load('results/prospective/report.json')
const dir=new URL('../evidence/prospective/observations/',import.meta.url)
const observed=new Map()
for (const name of readdirSync(dir).filter(n=>n.endsWith('.json'))) {
  const shot=load('evidence/prospective/observations/'+name)
  for (const [method,,r] of shot.rpc) {
    if(method!=='eth_getTransactionReceipt' || Number(r.status)!==1) continue
    for(const log of r.logs) {
      if(log.address.toLowerCase()!==pdp.address.toLowerCase()) continue
      const {eventName,args}=decodeEventLog({abi:pdp.abi,topics:log.topics,data:log.data,strict:true})
      if(eventName!=='PossessionProven') continue
      assert(args.challenges.length>=5)
      observed.set(Number(args.setId),[log.transactionHash,Number(log.blockNumber)])
    }
  }
}
for (const x of prospective.rows.filter(r=>r.decision==='PASS')) {
  assert.deepEqual(observed.get(x.dataset),[x.tx,x.accepted])
}
const publicCases=load('results/calibration/report.json').public_examples
const records=load('evidence/preflight/lifecycle.json')
const txs=new Map(records.filter(([m])=>m==='eth_getTransactionByHash').map(([,p,a])=>[p[0],a]))
for (const r of publicCases) {
  const tx=txs.get(r.request_tx)
  const decoded=decodeFunctionData({abi:calibration.contracts.fwss.abi,data:tx.input})
  assert.equal(decoded.functionName,'terminateService')
  assert.equal(decoded.args[0],BigInt(r.dataset))
  assert.equal(decoded.args.length===2 && decoded.args[1]!=='0x',r.consent)
  if (r.cleanup_tx) {
    const cleanup=decodeFunctionData({abi:calibration.contracts.pdp.abi,data:txs.get(r.cleanup_tx).input})
    assert.equal(cleanup.functionName,'cleanupPieces')
    assert.equal(cleanup.args[0],BigInt(r.dataset))
  }
}
console.log(JSON.stringify({...counts,prospective:observed.size,publicTerminations:publicCases.length}))
