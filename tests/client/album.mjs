import { readFileSync } from 'node:fs'
import { stripTypeScriptTypes } from 'node:module'
import assert from 'node:assert/strict'

const src=readFileSync(new URL('../../client/packages/recipes/album/poster.uts',import.meta.url),'utf8')
const code=stripTypeScriptTypes(src.replace(/^import .*$/gm,'').replace(/^export /gm,''))
const str=(o,k)=>o[k]??'',num=str,bool=str,arr=str,foodPhoto=k=>k
const labels=[],files=[],photos=[]
const ctx={beginPath(){},moveTo(){},arcTo(){},closePath(){},fill(){},clip(){},save(){},restore(){},
  measureText(text){return {width:text.length*50}},fillText(t){labels.push(t)},fillRect(){},
  drawImage(img,...args){if(args.length===8)photos.push(img.src)}}
const canvas={getContext:()=>ctx,createImage:()=>({width:420,height:400,
  set src(k){this.path=k;queueMicrotask(()=>k.startsWith('broken')?this.onerror():this.onload())},
  get src(){return this.path}})}
const wx={canvasToTempFilePath(o){assert.ok(o.height<=canvas.height);files.push(o.height);o.success({tempFilePath:'test.jpg'})}}
const {drawPoster,photoKeys,menuLines}=eval(code+';({drawPoster,photoKeys,menuLines})')
const rows=Array.from({length:12},(_,i)=>({name:'家宴菜品第'+i+'道',course:i<6?'主菜':'配菜',signature:i===4,photo:'p'+i}))
assert.equal(photoKeys(rows)[0],'p4')
assert.deepEqual(photoKeys(rows.map(r=>({...r,photo:'same'}))),['same'])
assert.deepEqual(menuLines(rows).flatMap(r=>r[1].split(' · ')).sort(),rows.map(r=>r.name).sort())
for(const n of [0,1,2,3,4,12]){
  labels.length=files.length=photos.length=0
  const recipes=rows.map((r,i)=>({...r,photo:i<n?r.photo:''}))
  await drawPoster(canvas,{recipes,region:'湖北',people:12},n===2?'qr':'')
  assert.equal(photos.length,Math.min(n,4))
  assert.equal(files.length,2)
  assert.equal(files[1],864)
  assert.equal(labels.some(t=>t.includes('小程序码')),n===2)
  for(const r of rows)assert.ok(labels.some(t=>t.includes(r.name)))
}
photos.length=0
await drawPoster(canvas,{recipes:rows.map((r,i)=>({...r,photo:i<6?'broken'+i:r.photo})),region:'四川',people:12},'brokenCode')
assert.equal(photos.length,4)
console.log('Album layout, cover, missing images, failed downloads and QR fallback: PASS (mock canvas)')
