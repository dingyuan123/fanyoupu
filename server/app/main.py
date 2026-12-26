from __future__ import annotations
import os, sqlite3, json, secrets, hashlib, uuid, itertools, time
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from contextlib import contextmanager
from typing import Literal
from fastapi import FastAPI, HTTPException, Header, Depends, Query
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ConfigDict
from .catalog import RECIPES,BY_ID,canonical,conflicts,scaled

ROOT=Path(__file__).resolve().parents[2]
DB=os.getenv("FYP_DB",str(ROOT/"server"/"dev.sqlite3"))
MEALS=["早餐","午餐","晚餐"]
UNITS=["克","毫升","个","瓣","包","份"]
app=FastAPI(title="饭有谱开发 API",version="0.1.0",description="本地开发环境，非线上发布版本。")
# HBuilderX Web development uses a localhost origin on a different port.
# Override narrowly when testing on a trusted LAN, never use a wildcard in production.
origins=[x.strip() for x in os.getenv("FYP_CORS_ORIGINS","").split(",") if x.strip()]
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",allow_methods=["GET","POST","PUT","DELETE"],allow_headers=["Authorization","Content-Type"])
def date(): return datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
def key():return uuid.uuid4().hex
def digest(t):return hashlib.sha256(t.encode()).hexdigest()
def fail(status,msg):raise HTTPException(status,msg)
def defaults():return {"people":2,"meal":"晚餐","minutes":30,"taste":"不限","excluded":[],"devices":["炒锅","电饭煲","蒸锅"]}
def initial():return {"preferences":defaults(),"pantry":[],"plans":[],"favorites":[],"disliked":[],"feedback":[]}
@contextmanager
def db(write=False):
    c=sqlite3.connect(DB,timeout=10);c.row_factory=sqlite3.Row
    try:
        c.execute("CREATE TABLE IF NOT EXISTS guests(id TEXT PRIMARY KEY, token_hash TEXT UNIQUE NOT NULL, state TEXT NOT NULL, created INTEGER NOT NULL)")
        c.commit()
        if write:c.execute("BEGIN IMMEDIATE")
        yield c
        c.commit()
    except:
        c.rollback();raise
    finally:c.close()
def auth(authorization:str=Header(default="")):
    if not authorization.startswith("Bearer "):fail(401,"请重新开始体验")
    token=authorization[7:]
    if not 20<=len(token)<=128:fail(401,"无效会话")
    with db() as c:
        row=c.execute("SELECT id FROM guests WHERE token_hash=?",(digest(token),)).fetchone()
        if not row:fail(401,"会话失效")
        return row["id"]
@contextmanager
def state(uid,write=False):
    with db(write) as c:
        row=c.execute("SELECT state FROM guests WHERE id=?",(uid,)).fetchone()
        if not row:fail(401,"会话已删除")
        s=json.loads(row["state"])
        yield s
        if write:c.execute("UPDATE guests SET state=? WHERE id=?",(json.dumps(s,ensure_ascii=False),uid))
def plan(s,pid):
    p=next((p for p in s["plans"] if p["id"]==pid),None)
    if not p:fail(404,"未找到该饭计划")
    return p
def item(items,iid):
    i=next((i for i in items if i["id"]==iid),None)
    if not i:fail(404,"未找到该条目")
    return i
def mutable(p):
    if p["status"]=="已完成":fail(409,"已完成计划不可修改，可重新安排")
def public(s):return dict(s,today=date())
class Model(BaseModel):
    model_config=ConfigDict(extra="forbid",str_strip_whitespace=True,allow_inf_nan=False)
class Preferences(Model):
    people:int=Field(default=2,ge=1,le=6)
    meal:Literal["早餐","午餐","晚餐"]="晚餐"
    minutes:int=Field(default=30,ge=5,le=120)
    taste:Literal["不限","清淡","家常","不辣"]="不限"
    excluded:list[str]=Field(default_factory=list,max_length=30)
    devices:list[Literal["炒锅","电饭煲","蒸锅"]]=Field(default_factory=lambda:["炒锅","电饭煲","蒸锅"],max_length=3)
class RecRequest(Preferences):
    avoid:list[str]=Field(default_factory=list,max_length=20)
class Confirm(Preferences):
    recipe_ids:list[str]=Field(min_length=1,max_length=4)
    replace:bool=False
class Food(Model):
    name:str=Field(min_length=1,max_length=50)
    qty:float|None=Field(default=None,gt=0,le=100000)
    unit:Literal["克","毫升","个","瓣","包","份"]="克"
class ManualFood(Food):
    qty:float=Field(gt=0,le=100000)
class ShoppingChange(Model):
    checked:bool
class Allocation(Model):
    have:float=Field(ge=0,le=100000)
class Cook(Model):
    recipe_index:int=Field(ge=0,le=4)
    step:int=Field(ge=0,le=100)
class Feedback(Model):
    recipe_id:str
    liked:bool
class Chat(Model):
    message:str=Field(min_length=1,max_length=300)
class Favorite(Model):
    recipe_id:str
    saved:bool
@app.get("/api/v1/health")
def health():return {"ok":True,"mode":"local-development","ai":"rules","voice":False}
@app.post("/api/v1/session",status_code=201)
def session():
    token=secrets.token_urlsafe(32);uid=key()
    with db(True) as c:c.execute("INSERT INTO guests VALUES (?,?,?,?)",(uid,digest(token),json.dumps(initial(),ensure_ascii=False),int(time.time())))
    return {"token":token}
@app.get("/api/v1/state")
def get_state(uid=Depends(auth)):
    with state(uid) as s:return public(s)
@app.delete("/api/v1/session")
def delete_self(uid=Depends(auth)):
    with db(True) as c:c.execute("DELETE FROM guests WHERE id=?",(uid,))
    return {"ok":True}
@app.put("/api/v1/preferences")
def prefs(b:Preferences,uid=Depends(auth)):
    with state(uid,True) as s:
        s["preferences"]=b.model_dump()
        return public(s)
@app.get("/api/v1/recipes")
def recipes(q:str=Query("",max_length=60)):
    q=canonical(q)
    return [r for r in RECIPES if not q or q in r["name"] or any(q in i["name"] for i in r["ingredients"])]
@app.get("/api/v1/recipes/{rid}")
def recipe(rid:str,people:int=Query(2,ge=1,le=6)):
    if rid not in BY_ID:fail(404,"菜谱不存在")
    r=BY_ID[rid]
    return dict(r,ingredients=scaled(r,people),servings=people)
def allowed(r,b):
    return (not conflicts(r,[e.strip() for e in b.excluded if e.strip()]) and r["equipment"] in b.devices and r["time"]<=b.minutes and (b.taste!="清淡" or r["taste"]=="清淡"))
def duration(rs):return sum(r["time"] for r in rs) # conservative serial cooking
def recommend(b,s):
    options=[r for r in RECIPES if allowed(r,b)]
    pantry={(i["name"],i["unit"]):i["qty"] for i in s["pantry"] if i["qty"] is not None}
    def score(rs):
        n=len(rs)
        target=1 if b.meal=="早餐" else (2 if b.people<=2 else 3)
        required={}
        for r in rs:
            for i in scaled(r,b.people):
                k=(i["name"],i["unit"]);required[k]=required.get(k,0)+i["qty"]
        matched=sum(min(pantry.get(k,0)/q,1) for k,q in required.items())
        kinds=len(set(r["kind"] for r in rs))
        return 4*kinds + 4*min(n,target)-5*max(0,n-target) + matched*3 - sum(10 for r in rs if r["id"] in b.avoid) - sum(5 for r in rs if r["id"] in s["disliked"]) - duration(rs)*.025
    candidates=[rs for n in range(1,4) for rs in itertools.combinations(options,n) if duration(rs)<=b.minutes]
    if not candidates:return {"recipes":[],"minutes":0,"reason":"当前时间、设备、口味或忌口条件下没有合适菜谱。请核对条件；不会自动放宽忌口。","source":"rules"}
    rs=max(candidates,key=score)
    return {"recipes":[dict(r,ingredients=scaled(r,b.people),servings=b.people) for r in rs],"minutes":duration(rs),"reason":"按可用时间、设备、口味、忌口及已有食材筛选；实际用时因人而异。","source":"rules"}
@app.post("/api/v1/recommendations")
def rec(b:RecRequest,uid=Depends(auth)):
    with state(uid) as s:
        # saved exclusions cannot be accidentally bypassed by a stale client
        b.excluded=list(set(b.excluded+s["preferences"]["excluded"]))
        return recommend(b,s)
def aggregate(rs,people,pantry,old=None):
    a={}
    for r in rs:
        for i in scaled(r,people):
            k=(i["name"],i["unit"])
            if k not in a:a[k]={"id":key(),"name":i["name"],"unit":i["unit"],"category":i["category"],"required":0,"have":0,"qty":0,"checked":False,"manual":False,"sources":[]}
            a[k]["required"]+=i["qty"];a[k]["sources"].append(r["name"])
    for k,i in a.items():
        i["required"]=round(i["required"],2); i["qty"]=i["required"]
        stock=next((x for x in pantry if (x["name"],x["unit"])==k),None)
        i["suggested_have"]=stock["qty"] if stock else 0
        prior=next((x for x in old or [] if not x["manual"] and (x["name"],x["unit"])==k and x["required"]==i["required"]),None)
        if prior:i.update({k:prior[k] for k in ["id","have","qty","checked"]})
    return list(a.values())+[i for i in old or [] if i["manual"]]
@app.post("/api/v1/plans")
def confirm(b:Confirm,uid=Depends(auth)):
    with state(uid,True) as s:
        if len(set(b.recipe_ids))!=len(b.recipe_ids):fail(422,"不可重复选择菜品")
        if any(r not in BY_ID for r in b.recipe_ids):fail(422,"菜谱不存在")
        rs=[BY_ID[r] for r in b.recipe_ids]
        b.excluded=list(set(b.excluded+s["preferences"]["excluded"]))
        if any(not allowed(r,b) for r in rs) or duration(rs)>b.minutes:fail(422,"菜单与时间、忌口或设备条件冲突，请重新选择")
        p=next((p for p in s["plans"] if p["date"]==date() and p["meal"]==b.meal),None)
        same=p and p["recipe_ids"]==b.recipe_ids and p["people"]==b.people
        if same:return p
        if p and not b.replace:fail(409,"这一餐已有计划，请确认是否替换")
        if p:mutable(p)
        shopping=aggregate(rs,b.people,s["pantry"],p["shopping"] if p else [])
        new={"id":p["id"] if p else key(),"date":date(),"meal":b.meal,"people":b.people,"recipe_ids":b.recipe_ids,"recipes":[dict(r,ingredients=scaled(r,b.people),servings=b.people) for r in rs],"minutes":duration(rs),"status":"已确认","shopping":shopping,"recipe_index":0,"step":0}
        if p:s["plans"][s["plans"].index(p)]=new
        else:s["plans"].insert(0,new)
        return new
@app.post("/api/v1/pantry")
def add_pantry(b:Food,uid=Depends(auth)):
    with state(uid,True) as s:
        name=canonical(b.name)
        existing=next((x for x in s["pantry"] if x["name"]==name and x["unit"]==b.unit),None)
        if existing:existing["qty"]=b.qty
        else:s["pantry"].append(dict(b.model_dump(),name=name,id=key()))
        return public(s)
@app.put("/api/v1/pantry/{iid}")
def edit_pantry(iid:str,b:Food,uid=Depends(auth)):
    with state(uid,True) as s:
        i=item(s["pantry"],iid);name=canonical(b.name)
        if any(x["id"]!=iid and x["name"]==name and x["unit"]==b.unit for x in s["pantry"]):fail(409,"已有同名同单位食材")
        i.update(b.model_dump(),name=name)
        return public(s)
@app.delete("/api/v1/pantry/{iid}")
def delete_pantry(iid:str,uid=Depends(auth)):
    with state(uid,True) as s:s["pantry"].remove(item(s["pantry"],iid));return public(s)
@app.put("/api/v1/plans/{pid}/shopping/{iid}/allocation")
def allocate(pid:str,iid:str,b:Allocation,uid=Depends(auth)):
    with state(uid,True) as s:
        p=plan(s,pid);mutable(p);i=item(p["shopping"],iid)
        if i["manual"] or b.have>i["required"]:fail(422,"已有量不能超过需求量")
        i.update(have=b.have,qty=round(i["required"]-b.have,2),checked=False)
        return p
@app.put("/api/v1/plans/{pid}/shopping/{iid}")
def check(pid:str,iid:str,b:ShoppingChange,uid=Depends(auth)):
    with state(uid,True) as s:
        p=plan(s,pid);mutable(p);item(p["shopping"],iid)["checked"]=b.checked;return p
@app.post("/api/v1/plans/{pid}/shopping")
def add_shopping(pid:str,b:ManualFood,uid=Depends(auth)):
    with state(uid,True) as s:
        p=plan(s,pid);mutable(p)
        p["shopping"].append(dict(b.model_dump(),id=key(),name=canonical(b.name),checked=False,manual=True,category="手动添加",have=0,required=b.qty,suggested_have=0,sources=[]));return p
@app.delete("/api/v1/plans/{pid}/shopping/{iid}")
def del_shopping(pid:str,iid:str,uid=Depends(auth)):
    with state(uid,True) as s:
        p=plan(s,pid);mutable(p);i=item(p["shopping"],iid)
        if not i["manual"]:fail(422,"自动条目请核对已有食材")
        p["shopping"].remove(i);return p
@app.put("/api/v1/plans/{pid}/cook")
def cook(pid:str,b:Cook,uid=Depends(auth)):
    with state(uid,True) as s:
        p=plan(s,pid);mutable(p)
        if b.recipe_index>=len(p["recipes"]) or b.step>=len(p["recipes"][b.recipe_index]["steps"]):fail(422,"步骤不存在")
        if any(conflicts(r,s["preferences"]["excluded"]) for r in p["recipes"]):fail(409,"当前计划与最新忌口冲突，请重新确认菜单")
        p.update(status="烹饪中",recipe_index=b.recipe_index,step=b.step);return p
@app.post("/api/v1/plans/{pid}/complete")
def complete(pid:str,uid=Depends(auth)):
    with state(uid,True) as s:
        p=plan(s,pid)
        if p["status"] not in ["烹饪中","已完成"]:fail(409,"请先进入跟做")
        if p["status"]!="已完成" and (p["recipe_index"]!=len(p["recipes"])-1 or p["step"]!=len(p["recipes"][-1]["steps"])-1):fail(409,"请先到达最后一道菜的最后一步")
        p["status"]="已完成";return p
@app.put("/api/v1/favorites")
def favorite(b:Favorite,uid=Depends(auth)):
    if b.recipe_id not in BY_ID:fail(404,"菜谱不存在")
    with state(uid,True) as s:
        s["favorites"]=[i for i in s["favorites"] if i!=b.recipe_id]+([b.recipe_id] if b.saved else []);return public(s)
@app.post("/api/v1/feedback")
def feedback(b:Feedback,uid=Depends(auth)):
    if b.recipe_id not in BY_ID:fail(404,"菜谱不存在")
    with state(uid,True) as s:
        s["disliked"]=[i for i in s["disliked"] if i!=b.recipe_id]+([] if b.liked else [b.recipe_id]);s["feedback"].append(dict(b.model_dump(),date=date()));return {"ok":True}
@app.post("/api/v1/chat")
def chat(b:Chat,uid=Depends(auth)):
    with state(uid) as s:
        if any(w in b.message for w in ["减肥","治疗","糖尿病","疾病","过敏"]):
            return {"message":"谱谱可以帮你找一般家常菜，但不能替代医生的饮食建议。过敏或忌口请先在偏好中明确保存，并核对商品标签和交叉接触。","recommendation":None,"source":"rules"}
        if "清单" in b.message:return {"message":"先确认一顿饭，然后到买菜页面核对已有量，谱谱会合并食材需求。","recommendation":None,"source":"rules"}
        if any(w in b.message for w in ["推荐","吃什么","换","分钟","晚饭","午饭","早餐","菜"]):
            p=RecRequest(**s["preferences"])
            if "15分钟" in b.message:p.minutes=15
            if "早餐" in b.message:p.meal="早餐"
            elif "午饭" in b.message or "午餐" in b.message:p.meal="午餐"
            elif "晚饭" in b.message or "晚餐" in b.message or "今晚" in b.message:p.meal="晚餐"
            if "不辣" in b.message:p.taste="不辣"
            r=recommend(p,s)
            return {"message":"谱谱按你保存的条件找了这些菜～请先核对再确认。" if r["recipes"] else r["reason"],"recommendation":r,"preferences":p.model_dump(exclude={"avoid"}),"source":"rules"}
        return {"message":"谱谱能帮你推荐家常菜、列买菜清单。试试说「今晚吃什么」或「15分钟快手菜」吧！","recommendation":None,"source":"rules"}
app.mount("/static",StaticFiles(directory=ROOT/"client"/"static"),name="static")
app.mount("/",StaticFiles(directory=ROOT/"web",html=True),name="web")
