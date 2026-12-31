// Exercise the page's UTS handlers with a mock WeChat session, without saving personal data.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'

const source = readFileSync(new URL('../../client/packages/recipes/write/index.uvue', import.meta.url), 'utf8')
const script = source.split('<script setup lang="uts">')[1].split('</script>')[0]
const code = stripTypeScriptTypes(script.replace(/^import .*\n/gm, ''), {mode:'strip'})
const ref = value => ({value})
const computed = fn => ({get value(){return fn()}})
const nextTick = fn => fn()
const str = (o,k) => o[k]
const busy = ref(false)
const wechatSignedIn = ref(false)
const messages = [], saves = [], redirects = []
const toast = value => messages.push(value)
let load, saving, confirm=false, offline=false
const onLoad = fn => { load=fn }
const ensureLoaded = async()=>{}
const task = fn => { saving=fn() }
const uni = {
  showModal(opts){ opts.success({confirm}) },
  redirectTo(opts){ redirects.push(opts.url) },
}
async function requestObject(path, method, data) {
  assert.equal(path,'/my-recipes')
  assert.equal(method,'POST')
  if(offline)throw Error('offline')
  saves.push(data)
  return {id:'a'.repeat(32)}
}
const page = eval(code+'\n;({canWrite, dish, people, minutes, ingredients, steps, anchor, stepText, addStep, removeStep, save})')
await load()
assert.equal(page.canWrite.value,false)
wechatSignedIn.value=true
await load()
assert.equal(page.canWrite.value,true)
assert.equal(page.steps.value.length,1)
assert.equal(page.stepText.value,'')
page.addStep()
assert.equal(page.steps.value.length,1)
page.save()
assert.equal(page.anchor.value,'basics')
page.dish.value=' 葱油拌面 '
page.people.value='7'
page.save()
assert.match(messages.at(-1),/人数/)
page.people.value='3'
page.minutes.value='601'
page.save()
assert.match(messages.at(-1),/用时/)
page.minutes.value='20'
page.save()
assert.equal(page.anchor.value,'materials')
page.ingredients.value='面条 300 克\n小葱 1 把'
page.steps.value[0].text='切'.repeat(1795)
page.addStep()
assert.equal(page.steps.value.length,1,'new step must have room for a number and text')
page.steps.value[0].text=' 切葱 '
page.addStep()
assert.equal(page.anchor.value,'step-2')
page.steps.value[1].text='烧水'
page.addStep()
page.steps.value[2].text='下面'
page.removeStep(1)
assert.equal(page.steps.value.length,3,'cancel should keep text')
confirm=true
page.removeStep(1)
assert.equal(page.stepText.value,'1. 切葱\n2. 下面')
page.addStep()
assert.equal(page.anchor.value,'step-4')
page.save()
assert.equal(saving,undefined)
page.removeStep(2)
page.steps.value[1].text='拌'.repeat(1800)
page.save()
assert.equal(saving,undefined,'include numbering in the server length limit')
page.steps.value[1].text='煮面，拌入葱油'
offline=true
page.save()
await assert.rejects(saving,/offline/)
assert.equal(redirects.length,0)
assert.equal(page.steps.value[1].text,'煮面，拌入葱油')
offline=false
page.save()
await saving
assert.deepEqual(saves,[{name:'葱油拌面',people:3,minutes:20,ingredients:page.ingredients.value,steps:'1. 切葱\n2. 煮面，拌入葱油'}])
assert.deepEqual(redirects,['/packages/recipes/shared/index?id='+'a'.repeat(32)])
const methods = readFileSync(new URL('../../client/packages/recipes/shared/steps.uts', import.meta.url), 'utf8')
const {sharedSteps} = await import('data:text/javascript;base64,' + Buffer.from(stripTypeScriptTypes(methods)).toString('base64'))
const texts = input => sharedSteps(input).map(step=>step.text)
assert.deepEqual(texts(saves[0].steps),['切葱','煮面，拌入葱油'])
assert.deepEqual(texts('1. 小火慢炸\n注意别炸焦\n2. 拌面'),['小火慢炸\n注意别炸焦','拌面'])
assert.deepEqual(texts('1.5 勺生抽\r\n\r\n倒入面条'),['1.5 勺生抽','倒入面条'])
assert.deepEqual(texts('1、备菜\n2、煮面'),['备菜','煮面'])
assert.equal(texts(Array.from({length:12},(_,i)=>(i+1)+'. 做法').join('\n'))[11],'做法')
console.log('Recipe form, step editing, validation, retry and preview: PASS (mock runtime)')
