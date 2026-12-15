/* Explicit, one-at-a-time actions after both test datasets have been cleaned up. */
import {readFileSync, writeFileSync, existsSync} from 'node:fs'
import {createWalletClient,http} from 'viem'
import {getChainId,waitForTransactionReceipt} from 'viem/actions'
import {privateKeyToAccount} from 'viem/accounts'
import {calibration} from '@filoz/synapse-core/chains'
import {getPDPProviderByAddress, removeProvider} from '@filoz/synapse-core/sp-registry'
import {accounts, operatorApprovals, getRailsForPayerAndToken, setOperatorApproval, withdraw} from '@filoz/synapse-core/pay'
import {lab,owned} from './dev.mjs'

const [mode,role] = process.argv.slice(2)
const ensure = ok => { if (!ok) throw new Error('Failed retirement precondition') }
const load = path => JSON.parse(readFileSync(path,'utf8'))
const save = (path,item) => writeFileSync(path,JSON.stringify(item)+'\n',{flag:'wx'})
async function run() {
  const roles=['target','control']
  ensure(process.env.OWN_CALIBRATION_LAB==='approved' && calibration.id===314159)
  ensure((mode==='remove' && roles.includes(role)) ||
    (mode==='revoke' && role==='client') ||
    (mode==='withdraw' && [...roles,'client'].includes(role)))
  const account=privateKeyToAccount(process.env.LAB_SIGNER)
  ensure(account.address===lab[role].address)
  const client=createWalletClient({account,chain:calibration,transport:http('https://api.calibration.node.glif.io/rpc/v1')})
  ensure(await getChainId(client)===314159)
  const cleaned=load('cleaned.json')
  ensure(cleaned.length===2)
  for (const r of roles) {
    const original=load(r+'.json')
    const termination=load(r+'.termination.json')
    ensure(original.chain===314159 && original.role===r && original.payer===lab.client.address.toLowerCase())
    ensure(cleaned.some(s=>s.dataset===original.dataset && s.provider===original.provider &&
      s.request_tx===termination.termination && s.consent && s.status==='CLEANED' &&
      s.settled_through===s.end && s.cleanup_tx))
  }
  const rails=await getRailsForPayerAndToken(client,{payer:lab.client.address,offset:0n,limit:10n})
  ensure(rails.total===2n && !rails.items.length)
  const approval=await operatorApprovals(client,{address:lab.client.address})
  ensure(approval.lockupUsage===0n && approval.rateUsage===0n)
  const stem=role+'.'+mode
  ensure(!existsSync(stem+'.sent.json'))
  let hash
  if (mode==='remove') {
    const r=load(role+'.json')
    const provider=await getPDPProviderByAddress(client,{address:account.address})
    owned(provider,role,r.origin)
    ensure(provider.id===BigInt(r.provider))
    hash=await removeProvider(client,{})
  } else if (mode==='revoke') {
    ensure(approval.isApproved)
    hash=await setOperatorApproval(client,{approve:false})
  } else {
    const state=await accounts(client,{address:account.address})
    ensure(!approval.isApproved && state.lockupCurrent===0n && state.lockupRate===0n)
    if (state.availableFunds===0n) {console.log('No balance');return}
    hash=await withdraw(client,{amount:state.availableFunds})
  }
  save(stem+'.sent.json',{hash})
  console.log('Submitted',hash)
  const receipt=await waitForTransactionReceipt(client,{hash})
  ensure(receipt.status==='success')
  save(stem+'.confirmed.json',{hash,epoch:String(receipt.blockNumber)})
}
run().catch(()=>{console.error('Retirement interrupted. Verify the receipts before retrying.');process.exitCode=1})
