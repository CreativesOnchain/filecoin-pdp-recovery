/* Construct a Calibration-only PDP offering with the dev flag in the first transaction. */
import {readFileSync} from 'node:fs'
import {encodeFunctionData,decodeFunctionData,stringToHex, getAddress} from 'viem'
import {calibration} from '@filoz/synapse-core/chains'
import {registerProviderCall} from '@filoz/synapse-core/sp-registry'

const check = (x) => { if(!x) throw new Error('wrong lab, address, offering or endpoint') }
const registry = '0x839e5c9988e4e9977d40708d0094103c0839ac9d'
const token='0xb3042734b608a1b16e9e86b374a3f3e389b4cdf0'
const roles=['target','control']
export const dev = stringToHex('dev')
export const lab = JSON.parse(readFileSync(new URL('../evidence/preflight/addresses.json',import.meta.url)))
export function offering(role,origin) {
  check(roles.includes(role) && calibration.id===314159 && /^https:\/\/[a-z0-9.-]+$/.test(origin) &&
    new URL(origin).origin===origin)
  const args={chain:calibration,payee:getAddress(lab[role].address),
    name:'Recovery lab '+role, description:'Isolated Calibration test. No public uploads.',
    value:5n*10n**18n,productType:0,
    pdpOffering:{serviceURL:origin,minPieceSizeInBytes:1048576n,maxPieceSizeInBytes:2097152n,
      storagePricePerTibPerDay:83333333333333333n,minProvingPeriodInEpochs:240n,
      location:'C=US;ST=Iowa', paymentTokenAddress:token,ipniIpfs:false,ipniPiece:false},
    capabilities:{serviceStatus:'dev',capacityGiB:'0x64'}}
  const call=registerProviderCall(args)
  const data=encodeFunctionData(call)
  const {args:decoded}=decodeFunctionData({abi:call.abi,data})
  const keys=decoded[4], values=decoded[5]
  check(data.startsWith('0x90d270c2') && call.address.toLowerCase()===registry &&
        decoded[0]===args.payee && values[keys.indexOf('serviceStatus')]===dev &&
        values[keys.indexOf('capacityGiB')]==='0x64' &&
        values[keys.indexOf('serviceURL')]===stringToHex(origin))
  return {call,data}
}
export function owned(provider,role,origin) {
  check(roles.includes(role) && provider?.isActive && provider.pdp?.extraCapabilities?.serviceStatus===dev &&
    provider.pdp.serviceURL.replace(/\/$/,'')===origin &&
    provider.serviceProvider.toLowerCase()===lab[role].address.toLowerCase() &&
    provider.payee.toLowerCase()===lab[role].address.toLowerCase() &&
    provider.pdp.paymentTokenAddress.toLowerCase()===token)
}
