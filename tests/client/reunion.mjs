// Run the UTS page logic without a live account or database.
import {readFileSync} from 'node:fs'
import {stripTypeScriptTypes} from 'node:module'
import assert from 'node:assert/strict'

const src=readFileSync(new URL('../../client/packages/recipes/reunion/index.uvue',import.meta.url),'utf8')
const code=stripTypeScriptTypes(src.split('<script setup lang="uts">')[1].split('</script>')[0].replace(/^import .*\n/gm,''))
const ref=value=>({value}), computed=fn=>({get value(){return fn()}})
const blank=()=>({}),str=(o,k)=>o[k]??'',num=(o,k)=>o[k]??0,bool=(o,k)=>!!o[k],arr=(o,k)=>o[k]??[],strings=arr
const ready=ref(true),preference=ref({people:2}),ensureLoaded=async()=>{},nextTick=fn=>fn()
const requests=[],opened=[],messages=[]
let onStart,show,dialog,plan
const onLoad=fn=>{onStart=fn},onShow=fn=>{show=fn}
const toast=s=>messages.push(s), applyPlan=p=>{plan=p},openShop=id=>opened.push(id)
const uni={showModal(opts){dialog=opts}}
async function requestObject(url,method,data){
  assert.equal(url,'/reunion')
  assert.equal(method,'POST')
  requests.push(data)
  if(data.action==='confirm'&&!data.replace)throw Error('409 这一天已有年夜饭计划')
  if(data.action==='swap'&&data.swap_id==='rice')throw Error('409 没有合适的主食')
  const name=data.region==='湖北'?'珍珠圆子':'回锅肉'
  return {id:'p1',region:data.region,people:data.people,date:data.day||'2027-02-05',minutes:125,
    recipe_ids:['main','rice'],recipes:[{name,signature:true},{name:'米饭'}]}
}
const page=eval(code+'\n;({load,pickDay,people,day,region,signatures,duration,pending,initialize,save,swapOne,adjust,chooseRegion})')
const settle=()=>new Promise(resolve=>setImmediate(resolve))
onStart();await settle()
assert.equal(page.signatures.value,'珍珠圆子')
assert.equal(page.duration.value,'2小时5分钟')
assert.equal(page.people.value,6)
page.pickDay({detail:{value:'2027-02-04'}})
page.chooseRegion('四川');await settle()
assert.equal(page.signatures.value,'回锅肉')
assert.equal(page.day.value,'2027-02-04')
for(let i=0;i<7;i++){page.adjust(1);await settle()}
assert.equal(page.people.value,12)
assert.equal(preference.value.people,2)
page.swapOne('rice');await settle()
assert.match(messages.at(-1),/没有合适/)
assert.equal(page.pending.value,false)
page.save(false);await settle()
assert.equal(plan,undefined)
dialog.success({confirm:false});await settle()
assert.equal(opened.length,0)
page.save(false);await settle()
dialog.success({confirm:true});await settle()
assert.deepEqual(requests.at(-1).ids,['main','rice'])
assert.equal(requests.at(-1).day,'2027-02-04')
assert.equal(plan.id,'p1')
assert.deepEqual(opened,['p1'])
console.log('Reunion menu, date, guest count, replacement and shopping: PASS (mock runtime)')
