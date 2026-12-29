const $=id=>document.getElementById(id)
const states=['待审核','已入库','已退回']
const choices={kind:['主菜','配菜','汤羹','主食'],taste:['清淡','家常','辣'],equipment:['炒锅','电饭煲','蒸锅']}
const fields=['name','description','time','note',...Object.keys(choices)]
let data={},tab=states[0],page=0,current='',dirty=false,busy=false,image='',remove=false,reading=false
const size=20
const src=p=>p?(p.startsWith('upload-')?'/photos/':'/static/food/')+encodeURIComponent(p)+'.jpg':'/static/icons/bowl-duotone.png'
function node(tag,text='',cls=''){
  const el=document.createElement(tag)
  el.textContent=text
  el.className=cls
  return el
}
function button(text,fn,cls=''){
  const b=node('button',text,cls)
  b.type='button'
  b.onclick=fn
  return b
}
function options(el,values,val){
  values.forEach(v=>el.add(new Option(v,v)))
  el.value=val
  return el
}
for(const [key,values] of Object.entries(choices))options($(key),values,values[0])
for(const meal of ['早餐','午餐','晚餐']){
  const label=node('label'),box=node('input')
  box.type='checkbox'
  box.value=meal
  label.append(box,meal)
  $('meals').append(label)
}
function input(value,placeholder,max=30,type='text',min=0){
  const el=node('input')
  el.type=type
  el.value=value
  el.placeholder=el.title=placeholder
  el.required=true
  if(type==='number'){el.min=min;el.max=max;el.step=min===0?'1':'any'}
  else el.maxLength=max
  return el
}
function row(id,els){
  const box=node('div','','row')
  box.append(...els,button('×',()=>{box.remove();dirty=true}))
  $(''+id).append(box)
}
function food(i={name:'',qty:1,unit:'克',category:'蔬果',scalable:true}){
  const check=node('input'),label=node('label'),category=input(i.category,'食材分类',12)
  category.className='category'
  check.type='checkbox'
  check.checked=i.scalable
  label.append(check,'换算')
  row('ingredients',[input(i.name,'食材名'),input(i.qty,'用量',5000,'number',0.001),
    options(node('select'),['克','毫升','个','瓣','包','份'],i.unit),category,label])
}
function step(s={text:'',seconds:0}){
  const text=node('textarea'),seconds=input(s.seconds,'计时秒数',7200,'number')
  text.required=true;text.maxLength=100;text.value=s.text;seconds.className='seconds'
  row('steps',[text,seconds])
}
function collect(){
  const r=Object.fromEntries(fields.map(k=>[k,$(k).value.trim()]))
  r.time=Number(r.time)
  r.meals=Array.from($('meals').querySelectorAll(':checked'),el=>el.value)
  r.ingredients=Array.from($('ingredients').children,el=>{
    const [name,qty,unit,category,box]=el.children
    return {name:name.value.trim(),qty:+qty.value,unit:unit.value,category:category.value.trim(),scalable:box.firstChild.checked}
  })
  r.steps=Array.from($('steps').children,el=>({text:el.children[0].value.trim(),seconds:+el.children[1].value}))
  return r
}
function filtered(){
  const q=$('search').value.trim()
  return Object.keys(data).filter(k=>{
    const {state,batch,recipe:r}=data[k]
    return state===tab && (!$('missing').checked||!r.photo) &&
      (!q||r.name.includes(q)||batch.includes(q)||r.ingredients.some(i=>i.name.includes(q)))
  })
}
function list(){
  $('tabs').replaceChildren(...states.map(s=>button(s+' '+Object.values(data).filter(x=>x.state===s).length,()=>{
    if(!canLeave())return
    tab=s;page=0;$('search').value='';$('missing').checked=false;select(filtered()[0])
  },tab===s?'active':'')))
  const keys=filtered()
  page=Math.max(0,Math.min(page,Math.ceil(keys.length/size)-1))
  $('list').replaceChildren()
  for(const key of keys.slice(page*size,(page+1)*size)){
    const {recipe:r,batch}=data[key]
    const b=button('',()=>{if(key!==current&&canLeave())select(key)},'entry'+(key===current?' active':''))
    const img=node('img'),text=node('span',r.name)
    img.src=src(r.photo)
    text.append(node('small',[batch||r.kind,r.time+' 分钟',r.photo?'已配图':'缺图'].join(' · ')))
    b.append(img,text);$('list').append(b)
  }
  $('count').textContent=(page+1)+' / '+(Math.ceil(keys.length/size)||1)+' · '+keys.length+' 道'
  $('prev').disabled=page===0;$('next').disabled=(page+1)*size>=keys.length
}
function canLeave(){return !busy&&!reading&&(!dirty||confirm('当前修改尚未保存，放弃修改？'))}
function select(key){
  current=key||'';dirty=false;image='';remove=false
  list()
  $('empty').hidden=!!key;$('editor').hidden=!key
  if(!key){$('empty').textContent='当前没有匹配的菜谱';return}
  const {recipe:r,state,batch,reason}=data[key],live=state==='已入库'
  $('title').textContent=r.name
  $('status').textContent=batch||state
  $('hint').textContent=live?'':'AI 生成草稿，请核对菜名、主料、火候和用量。'+(Object.values(data).some(x=>x.state==='已入库'&&x.recipe.name===r.name)?' 已存在同名菜谱。':'')
  for(const k of fields)$(k).value=r[k]??''
  for(const box of $('meals').querySelectorAll('input'))box.checked=r.meals.includes(box.value)
  $('reason').value=reason;$('reasons').hidden=live
  $('notes').hidden=live&&!r.ai_generated
  $('preview').src=src(r.photo);$('file').value=''
  $('ingredients').replaceChildren();r.ingredients.forEach(food)
  $('steps').replaceChildren();r.steps.forEach(step)
  $('publish').hidden=live;$('reject').hidden=live
  $('reject').textContent=state==='已退回'?'恢复待审':'退回'
  $('save').textContent=live?'保存更新':'保存草稿'
  $('save').className=live?'primary':''
  $('message').textContent=''
  document.querySelector('.scroll').scrollTop=0
}
async function load(prefer){
  const res=await fetch('/items')
  if(!res.ok)throw Error((await res.json()).detail||'读取失败')
  data=await res.json()
  const keys=filtered()
  select(keys.includes(prefer)?prefer:keys[page*size]||keys.at(-1))
}
async function save(action){
  if(!current||busy||reading)return
  const item=data[current],reason=$('reason').value.trim()
  if(action==='reject'&&!reason){$('message').textContent='请填写退回原因';$('reason').focus();return}
  if(['reject','restore'].includes(action)&&dirty&&!confirm('仅变更审核状态和备注，放弃未保存的菜谱修改？'))return
  if(action==='publish'&&!confirm('确认已核对「'+$('name').value+'」的用量和做法，发布到小程序？'))return
  const keys=filtered(),next=keys[keys.indexOf(current)+1]
  busy=true;$('editor').inert=true;$('message').textContent='保存中…'
  try{
    const res=await fetch('/items/'+encodeURIComponent(current),{method:'POST',headers:{'Content-Type':'application/json','X-Recipe-Desk':'1'},
      body:JSON.stringify({action,revision:item.revision,reason,image,remove,recipe:['save','publish'].includes(action)?collect():null})})
    const result=await res.json()
    if(!res.ok)throw Error(typeof result.detail==='string'?result.detail:'请检查餐次、用量、步骤及必填项')
    const msg=item.recipe.name+' · '+({save:'保存成功',publish:'已入库',reject:'已退回',restore:'已恢复'})[action]
    await load(action==='save'?current:next)
    $(current?'message':'empty').textContent=msg
  }catch(e){$('message').textContent=e.message}
  finally{busy=false;$('editor').inert=false}
}
$('editor').onsubmit=e=>{e.preventDefault();save(e.submitter?.value||'save')}
$('editor').oninput=e=>{if(e.target.id!=='reason')dirty=true}
$('reject').onclick=()=>save(tab==='已退回'?'restore':'reject')
$('addFood').onclick=()=>{food();dirty=true}
$('addStep').onclick=()=>{step();dirty=true}
$('file').onchange=()=>{
  const file=$('file').files[0]
  if(!file)return
  if(file.size>10485760){$('message').textContent='图片不能超过 10 MB';return}
  const reader=new FileReader()
  reading=true
  reader.onload=()=>{image=reader.result.split(',')[1];$('preview').src=reader.result;remove=false;dirty=true}
  reader.onloadend=()=>{reading=false}
  reader.readAsDataURL(file)
}
$('remove').onclick=()=>{if(!reading){image='';remove=true;dirty=true;$('preview').src=src('');$('file').value=''}}
$('prev').onclick=()=>{page--;list();$('list').scrollTop=0}
$('next').onclick=()=>{page++;list();$('list').scrollTop=0}
$('search').oninput=$('missing').onchange=()=>{page=0;if(dirty||busy||reading)list();else select(filtered()[0])}
window.onbeforeunload=e=>{if(dirty||busy){e.preventDefault();e.returnValue=true}}
load().catch(e=>$('empty').textContent=e.message)
