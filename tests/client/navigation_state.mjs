// Node >= 24: JS-compatible UTS logic smoke test with mock uni and API.
// This does not replace an actual HBuilderX / WeChat compilation.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'

const source = readFileSync(new URL('../../client/services/app-state.uts', import.meta.url), 'utf8')
const code = stripTypeScriptTypes(source.replace(/^import .*\n/gm, ''), { mode: 'strip' })
for (const [name, fn] of Object.entries({
  getString(k){ return typeof this[k] === 'string' ? this[k] : null },
  getNumber(k){ return typeof this[k] === 'number' ? this[k] : null },
  getBoolean(k){ return typeof this[k] === 'boolean' ? this[k] : null },
  getArray(k){ return Array.isArray(this[k]) ? this[k] : null },
  getJSON(k){ return this[k] && typeof this[k] === 'object' ? this[k] : null },
})) Object.defineProperty(Object.prototype, name, { value: fn, configurable: true })
const fixtures = {
  preferences: {people:2,meal:'晚餐',minutes:30,taste:'不限',excluded:[],devices:['炒锅']},
  plans: [], pantry: [], favorites: [],
}
const recipe={id:'tomato',name:'番茄炒蛋',time:10,ingredients:[],steps:[{text:'准备',seconds:60}]}
const plan={id:'p1',status:'已确认',recipe_index:0,step:0,recipes:[recipe],shopping:[{id:'i1',name:'鸡蛋',required:3,have:0,qty:3}]}
fixtures.plans=[plan]
globalThis.mock = { fixtures, recipe, plan, loads:0, calls:[], stack:['/pages/index/index'], storage:new Map() }
const prelude = `
const M=globalThis.mock
function streamChat(body,onText){
  return new Promise((resolve,reject)=>{M.request={body,onText,resolve,reject}})
}
const ref=value=>({value})
const computed=fn=>({get value(){return fn()}})
let token='guest'
let isWechatSession=false
const isUnauthorized=error=>error.message.startsWith('401 ')
function useWechatToken(value){token=value;isWechatSession=true}
function clearCurrentSession(){token='guest';isWechatSession=false}
async function exchangeWechatLogin(){
  return {token:'wechat',state:{...M.fixtures,pantry:[],plans:[],favorites:['tomato']}}
}
const getCurrentPages=()=>M.stack
const uni={
  navigateTo({url,success,complete}){M.calls.push(['push',url]);M.stack.push(url);success?.({});complete?.({})},
  switchTab({url}){M.calls.push(['tab',url]);M.stack=[url]},
  navigateBack({delta}){M.calls.push(['back',delta]);M.stack.splice(-delta)},
  showToast({title}){M.calls.push(['toast',title])},
  showModal(){},
  getStorageSync(key){return M.storage.get(key)??null},
  setStorageSync(key,value){M.storage.set(key,value)},
  removeStorageSync(key){M.storage.delete(key)}
}
async function ensureSession(){M.loads++;return M.fixtures}
async function requestList(path){M.calls.push(['api',path]);return [M.recipe]}
async function requestObject(path,method='GET',data=null){
  M.calls.push(['api',path,method,data])
  if(path==='/daily')return {recipes:[M.recipe],minutes:10,reason:'测试',meal:'午餐',slot:'2026-12-29午餐',people:M.fixtures.preferences.people,limit:0,locks:data.action==='lock'?[data.recipe_id]:[],estimate:{summary:'食材约 ¥5'}}
  if(path==='/family'){M.fixtures.preferences=data;return M.fixtures}
  if(path==='/session/logout')return {ok:true}
  if(path==='/recommendations')return {recipes:[M.recipe],minutes:10,reason:'测试'}
  if(path.startsWith('/recipes/'))return M.recipe
  if(path==='/plans/p1/cook')return {...M.plan,status:'烹饪中',...data}
  if(path==='/preferences'){M.fixtures.preferences=data;return M.fixtures}
  if(path==='/pantry'&&method==='POST'){M.fixtures.pantry.push({id:'food1',...data});return M.fixtures}
  if(path==='/plans/p1/shopping/i1/allocation')return {...M.plan,shopping:[{...M.plan.shopping[0],have:data.have,qty:3-data.have}]}
  if(path==='/plans/p1/shopping'&&method==='POST')return {...M.plan,shopping:[...M.plan.shopping,{id:'manual1',...data,manual:true}]}
  throw Error('Unexpected API '+path)
}
`
const s=await import('data:text/javascript;base64,'+Buffer.from(prelude+'\n'+code).toString('base64'))
const M=globalThis.mock
const settled=()=>new Promise(resolve=>setImmediate(resolve))
await Promise.all([s.ensureLoaded(),s.ensureLoaded()])
assert.equal(M.loads,1,'initial session only loaded once')
assert.equal(s.menu.value[0].id,'tomato')
assert.equal(s.pMinutes.value,720)
assert.equal(s.menuCost.value,'食材约 ¥5')
assert.equal(s.menuSummary.value,'1菜')
for(const [kinds,summary] of [
  [[], ''],
  [['主食'], '1份主食'],
  [['主菜','配菜','主菜','汤羹'], '3菜1汤'],
  [['主菜','配菜','配菜','主菜','汤羹','主食'], '4菜1汤 + 1份主食'],
]){
  s.menu.value=kinds.map(kind=>({kind}))
  assert.equal(s.menuSummary.value,summary)
}
const originalMenu=s.rec.value
s.applyRec({family:{budget:100},estimate:{cost:162.8,purchase:136.2,unknown:2,summary:'食材约 ¥162.8 · 预计采购 ¥136.2（2 项未计价）'}})
assert.equal(s.menuNotice.value,'超过 ¥100 预算 · 2 项未计价')
assert.equal(s.priceText.value,'食材约 ¥162.8 · 预计采购 ¥136.2')
s.applyRec({reason:'与当前忌口冲突，请调整菜单。'})
assert.match(s.menuNotice.value,/忌口冲突/)
s.applyRec(originalMenu)
assert.equal(s.menuNotice.value,'')
s.toggleLock('tomato');await settled()
assert.deepEqual(s.locks.value,['tomato'])
s.recommend(true);await settled()
assert.equal(M.calls.at(-1)[3].action,'refresh')
s.openReunionRecipe({id:'eve-lotus-soup',servings:5},10)
assert.equal(M.stack.at(-1),'/packages/recipes/detail/index?id=eve-lotus-soup&people=5&guests=10')
s.back()
s.openSearch()
assert.equal(M.stack.at(-1),'/packages/recipes/search/index')
await s.initSearch()
s.keyword.value='鸡蛋'
s.search(); await settled()
assert.equal(M.stack.length,2,'search does not navigate to duplicate search page')
s.openRecipe('tomato')
assert.match(M.stack.at(-1),/detail\/index\?id=tomato$/)
await s.initRecipe('tomato')
s.back()
assert.equal(s.keyword.value,'鸡蛋')
assert.equal(M.stack.at(-1),'/packages/recipes/search/index')
s.back()
s.openPrefs(); s.initPrefs(); s.editPeople.value=3; s.savePrefs(); await settled()
assert.equal(M.stack.at(-1),'/pages/index/index')
assert.equal(s.pPeople.value,3)
s.openPantry()
s.openFood('pantry',null)
assert.match(M.stack.at(-1),/food\/index\?kind=pantry/)
s.initFood('pantry','','');s.foodName.value='番茄';s.foodQty.value='2';s.foodUnit.value='个'
s.saveFood();await settled()
assert.equal(M.stack.at(-1),'/packages/kitchen/pantry/index')
assert.equal(s.pantry.value[0].name,'番茄')
s.back()
s.openShop('p1')
assert.equal(M.stack.at(-1),'/pages/shop/index')
s.shoppingAction(s.shopping.value[0])
assert.match(M.stack.at(-1),/allocation\/index\?planId=p1&id=i1/)
s.initAllocation('p1','i1');s.haveQty.value='1';s.saveAllocation();await settled()
assert.equal(M.stack.at(-1),'/pages/shop/index')
assert.equal(s.shopping.value[0].have,1)
s.openCook('p1')
assert.match(M.stack.at(-1),/cook\/index\?id=p1/)
await s.initCook('p1')
s.toggleTimer()
const end=s.timerEnd.value
assert.ok(end>Date.now())
s.back()
assert.equal(M.stack.at(-1),'/pages/shop/index')
s.openCook('p1');await s.initCook('p1')
assert.equal(s.timerEnd.value,end,'timer deadline restored after reentry')
s.back();s.selectTab('plan')
assert.equal(M.stack.at(-1),'/pages/plan/index')
await assert.rejects(()=>s.initCook('invalid'),/未找到/)
assert.equal(s.menu.value[0].id,'tomato')
s.chatInput.value='guest draft'
await s.signInWithWechat()
assert.equal(s.wechatSignedIn.value,true)
assert.deepEqual(s.favoriteIds.value,['tomato'])
assert.deepEqual(s.pantry.value,[])
assert.equal(s.chatInput.value,'')
assert.equal(s.activeId.value,'')
s.chatInput.value='private draft'
await s.signOutWechat()
assert.ok(M.calls.some(call=>call[1]==='/session/logout'&&call[2]==='POST'))
assert.equal(s.wechatSignedIn.value,false)
assert.deepEqual(s.favoriteIds.value,[])
assert.equal(s.pantry.value[0].name,'番茄')
assert.equal(s.chatInput.value,'')
s.sendChat('番茄炒蛋怎么做')
assert.equal(s.chatting.value,true)
assert.equal(s.draftReply.value,'')
assert.equal(s.messages.value.at(-1).role,'user')
const pending=M.request
s.sendChat('重复发送')
assert.equal(M.request,pending)
pending.resolve({source:'catalog',message:'番茄炒蛋',recipe_id:'tomato'})
await settled()
assert.equal(s.chatting.value,false)
assert.equal(s.messages.value.at(-1).recipe_id,'tomato')
s.sendChat('怎么切番茄')
M.request.onText('先洗净')
assert.equal(s.chatting.value,true)
assert.equal(s.draftReply.value,'先洗净')
M.request.resolve({source:'mimo',message:'先洗净再切块'})
await settled()
assert.equal(s.chatting.value,false)
assert.equal(s.draftReply.value,'')
const count=s.messages.value.length
s.sendChat('再来一道')
M.request.reject(new Error('网络中断'))
await settled()
assert.equal(s.chatting.value,false)
assert.equal(s.chatInput.value,'再来一道')
assert.equal(s.messages.value.length,count)
console.log('Native routing, account switching and chat state smoke: PASS (mock runtime)')
