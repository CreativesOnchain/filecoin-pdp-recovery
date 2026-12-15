/* Calibration only. No funding, uploads or transactions in the default mode. */
import { createHash } from 'node:crypto'
import { writeFileSync, readFileSync, existsSync } from 'node:fs'
import { createWalletClient, http } from 'viem'
import { privateKeyToAccount } from 'viem/accounts'
import { getBalance, getChainId, simulateContract, writeContract, waitForTransactionReceipt } from 'viem/actions'
import { offering, lab, owned } from './dev.mjs'
import { calibration } from '@filoz/synapse-core/chains'
import { calculate } from '@filoz/synapse-core/piece'
import { getPDPProvider } from '@filoz/synapse-core/sp-registry'
import { getDataSet } from '@filoz/synapse-core/warm-storage'
import { settleRail, depositAndApprove, getRail } from '@filoz/synapse-core/pay'
import { terminateService, waitForTerminateService, uploadPiece, findPiece, createDataSetAndAddPieces, waitForCreateDataSetAddPieces } from '@filoz/synapse-core/sp'

const [mode='vectors', role, number, origin] = process.argv.slice(2)
const roles = ['target','control']
function ensure(ok) { if (!ok) throw new Error('precondition failed') }
const encode = obj => JSON.stringify(obj, (_,v) => typeof v === 'bigint' ? v.toString() : v, 2)
const save = (path,obj) => writeFileSync(path,encode(obj)+'\n',{ flag:'wx' })

async function file(r) {
  ensure(roles.includes(r))
  const data = createHash('shake256',{outputLength:1048576}).update('Filecoin recovery checks v1/'+r).digest()
  const pieceCid = await calculate(data)
  const vector = {role:r,size:data.length,sha256:createHash('sha256').update(data).digest('hex'),cid:String(pieceCid)}
  return {data,pieceCid,vector}
}

async function run() {
  if (mode==='vectors') {
    console.log(encode(await Promise.all(roles.map(async r=>(await file(r)).vector))))
    return
  }
  if(mode==='dev-check'){
    for(const r of roles) {
      const {data}=offering(r,'https://'+r+'.example.org')
      const origin='https://'+r+'.example.org'
      const example={isActive:true,serviceProvider:lab[r].address,payee:lab[r].address,
        pdp:{serviceURL:origin,paymentTokenAddress:calibration.contracts.usdfc.address,
          extraCapabilities:{serviceStatus:'0x646576'}}}
      owned(example,r,origin)
      for(const tag of ['0x70726f64','0x74657374696e67',undefined]){
        let rejected=false
        try {owned({...example,pdp:{...example.pdp,extraCapabilities:{serviceStatus:tag}}},r,origin)}
        catch {rejected=true}
        ensure(rejected)
      }
      console.log(r, 'registration selector', data.slice(0,10),'dev capability and rejection checks passed offline')
    }
    return
  }
  ensure(process.env.OWN_CALIBRATION_LAB==='approved' && calibration.id===314159)
  const account = privateKeyToAccount(process.env.LAB_SIGNER)
  const sender=mode==='register' ? role : 'client'
  ensure((mode!=='register' || roles.includes(role)) && account.address===lab[sender].address)
  const client = createWalletClient({account,chain:calibration,transport:http('https://api.calibration.node.glif.io/rpc/v1')})
  ensure(await getChainId(client)===314159)
  const confirm = async hash => {
    console.log('Submitted', hash)
    const receipt = await waitForTransactionReceipt(client,{hash})
    ensure(receipt.status==='success')
    console.log('Included at', String(receipt.blockNumber))
  }
  if (mode==='register') {
    ensure(number==='dev' && !existsSync(role+'.registration.json') && !origin.endsWith('.example.org'))
    const {call}=offering(role,origin)
    ensure(await getBalance(client,{address:account.address})>=12n*10n**18n)
    const {request}=await simulateContract(client,call)
    save(role+'.registration.json',{role,worker:account.address,origin,serviceStatus:'dev'})
    const hash=await writeContract(client,request)
    save(role+'.register-tx.json',{hash})
    return confirm(hash)
  }
  if (mode==='fund') {
    ensure(!existsSync('funding.json'))
    save('funding.json',{payer:account.address,chain:314159})
    const hash = await depositAndApprove(client,{amount:5n*10n**18n,lockupAllowance:5n*10n**18n,
      rateAllowance:10n**13n,maxLockupPeriod:86400n})
    save('funding-tx.json',{hash})
    return confirm(hash)
  }
  const {data,pieceCid,vector} = await file(role)
  const path = role+'.json'
  if (mode==='enroll') {
    ensure(!existsSync(path) && !existsSync(role+'.started.json'))
    const providerId=BigInt(number)
    const provider=await getPDPProvider(client,{providerId})
    ensure(provider && provider.id===providerId && provider.isActive)
    owned(provider,role,origin)
    ensure(/^https:\/\/[a-z0-9.-]+$/.test(origin) && provider.pdp.serviceURL.replace(/\/$/,'')===origin)
    ensure(provider.pdp.minPieceSizeInBytes<=data.length && data.length<=provider.pdp.maxPieceSizeInBytes)
    const identity={...vector,chain:314159,provider:Number(providerId),origin,payer:account.address.toLowerCase()}
    save(role+'.started.json',identity)
    await uploadPiece({data,pieceCid,serviceURL:origin})
    await findPiece({pieceCid,serviceURL:origin,poll:true})
    const pending=await createDataSetAndAddPieces(client,{serviceURL:origin,payee:provider.payee,
      cdn:false,pieces:[{pieceCid}],retryCount:0})
    save(role+'.submitted.json',{tx:pending.txHash})
    const added=await waitForCreateDataSetAddPieces({client,...pending})
    ensure(added.pieceIds.length===1 && Number.isSafeInteger(Number(added.dataSetId)))
    const record={...identity,dataset:Number(added.dataSetId),piece:Number(added.pieceIds[0]),creation:added.confirmedTxHash ?? pending.txHash}
    save(path,record)
    console.log(encode(record))
    return
  }
  ensure(['settle','final-settle','close-with-consent'].includes(mode))
  const r=JSON.parse(readFileSync(path,'utf8'))
  ensure(r.chain===314159 && r.role===role && r.cid===vector.cid && account.address.toLowerCase()===r.payer)
  const d=await getDataSet(client,{dataSetId:BigInt(r.dataset)})
  ensure(d && d.dataSetId===BigInt(r.dataset) && d.providerId===BigInt(r.provider) &&
    d.payer.toLowerCase()===r.payer && d.pdpRailId===BigInt(number))
  const current=await getPDPProvider(client,{providerId:d.providerId})
  owned(current,role,r.origin)
  ensure(mode==='final-settle' ? d.pdpEndEpoch>0n : d.pdpEndEpoch===0n)
  if (mode==='close-with-consent') {
    const provider=await getPDPProvider(client,{providerId:d.providerId})
    ensure(origin===r.origin && provider?.pdp.serviceURL.replace(/\/$/,'')===origin)
    const {statusUrl}=await terminateService(client,{dataSetId:d.dataSetId,serviceURL:origin})
    const status=await waitForTerminateService({statusUrl})
    const termination=status.confirmedTxHash ?? status.terminationTxHash
    const receipt=await waitForTransactionReceipt(client,{hash:termination})
    const ended=await getDataSet(client,{dataSetId:d.dataSetId})
    save(role+'.termination.json',{dataset:r.dataset,termination,end:status.serviceTerminationEpoch,block:receipt.blockNumber})
    ensure(receipt.status==='success' && status.serviceTerminationEpoch===receipt.blockNumber &&
      ended?.pdpEndEpoch===receipt.blockNumber)
    console.log(encode({dataset:r.dataset,termination,end:status.serviceTerminationEpoch}))
    return
  }
  const settlement={railId:d.pdpRailId}
  if (mode==='settle' && origin!==undefined) {
    // An explicit inclusive cutoff isolates the amount paid for each closed period.
    ensure(/^[1-9][0-9]+$/.test(origin))
    const rail=await getRail(client,settlement)
    settlement.untilEpoch=BigInt(origin)
    ensure(rail && rail.settledUpTo < settlement.untilEpoch)
  }
  return confirm(await settleRail(client,settlement))
}
run().catch(()=>{ console.error('Stopped. Check chain, identity, transaction status and funding before retrying.');process.exitCode=1 })
