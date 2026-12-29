// Lightweight DOM shim + real HTTP server. Not a browser rendering test.
import vm from 'node:vm';
import fs from 'node:fs';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
const base=process.env.FYP_TEST_URL||'http://127.0.0.1:8765';
const dir=path.dirname(fileURLToPath(import.meta.url));
const listeners={},store=new Map();
const element=()=>({innerHTML:'',textContent:'',classList:{add(){},remove(){},contains(){return false}},querySelector(){return null}});
const main=element(),modal=element(),toast=element();
const ctx=vm.createContext({
  console,fetch:(p,o)=>fetch(base+p,o),
  document:{querySelector:s=>s==='#app'?main:s==='#modal'?modal:toast,getElementById:()=>null,addEventListener:(e,f)=>listeners[e]=f},
  localStorage:{getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)},
  window:{scrollTo(){}},setInterval:()=>1,setTimeout:()=>1,clearTimeout:()=>{},FormData:class{constructor(f){this.values=f.values}get(k){return this.values[k]??null}getAll(k){return this.values[k]??[]}},
});
vm.runInContext(fs.readFileSync(path.join(dir,'../app.js'),'utf8'),ctx);
const js=s=>vm.runInContext(s,ctx);
async function ready(){for(let i=0;i<150;i++){if(!js('S.busy'))return;await new Promise(r=>setTimeout(r,25))}throw Error('timeout')}
async function click(action,id=''){const b={dataset:{action,id},classList:{contains:()=>false}};listeners.click({target:{closest:()=>b},preventDefault(){}});await ready()}
async function form(id,values,dataset={}){listeners.submit({target:{id,values,dataset},preventDefault(){}});await ready()}
function has(s,where=main){assert.ok(where.innerHTML.includes(s),s+' not found')}
function verifyImages(){for(const m of main.innerHTML.matchAll(/src="(\/static\/[^"]+)"/g)){const f=path.join(dir,'../../client',m[1]);assert.ok(fs.existsSync(f),'missing '+f)}}
await ready();assert.ok(js('S.state'));has('就吃这个');verifyImages();
await click('go','pantry');has('冰箱还没有记录');verifyImages();await click('pantry-add');has('食材名称',modal);await form('foodform',{name:'鸡蛋',qty:'2',unit:'个'},{kind:'pantry',id:''});has('鸡蛋');assert.equal(js('S.state.pantry[0].qty'),2);
await click('nav','home');await click('go','prefs');has('保存并重新推荐');
await form('prefsform',{meal:'晚餐',people:'2',minutes:'30',taste:'不限',excluded:'',device:['炒锅','电饭煲','蒸锅']});has('就吃这个');
await click('confirm');has('买菜清单');assert.equal(js('S.state.plans.length'),1);verifyImages();
await click('nav','chat');await click('chat-send','帮我列买菜清单');has('打开买菜清单');
await click('open-shop',js('S.active'));has('买菜清单');
const idx=js('current().shopping[0].id');await click('allocate',idx);has('实际已有量',modal);await form('allocationform',{have:'0'},{id:idx});
await click('check',idx);assert.ok(js('current().shopping[0].checked'));
await click('manual');await form('foodform',{name:'纸巾',qty:'1',unit:'包'},{kind:'manual',id:''});has('纸巾');verifyImages();
await click('open-cook',js('S.active'));has('跟着谱谱做');verifyImages();
await click('cook-next');assert.equal(js('current().step'),1);
const snapshot=js('current().step');
await js('init()');assert.equal(js('current().step'),snapshot);has('跟着谱谱做');
for(let i=0;i<30&&js("current().status!=='已完成'");i++){await click('cook-next')}
assert.equal(js('current().status'),'已完成');has('今天又有谱啦');has('这顿饭怎么样');verifyImages();
await click('like',js('current().recipes[0].id'));
await click('nav','chat');await click('chat-send','番茄豆腐汤怎么做');has('查看完整菜谱');
await click('chat-send','15分钟快手菜');has('使用这套菜单');await click('use-chat',String(js('S.chat.length-1')));assert.equal(js('S.state.preferences.minutes'),15);has('就吃这个');
await click('go','search');await form('searchform',{q:'无菜谱123'});has('没有找到匹配的菜');verifyImages();
await click('clear-search');await click('detail','tomato');has('番茄炒蛋');await click('favorite','tomato');assert.ok(js("S.state.favorites.includes('tomato')"));
await click('nav','me');await click('go','favorites');has('番茄炒蛋');verifyImages();
await click('nav','me');await click('delete-session');has('确认删除',modal);await click('delete-confirm');assert.equal(js('S.state.plans.length'),0);
console.log('Web DOM-shim + real HTTP flow passed: 21 checkpoints; assets checked.');
