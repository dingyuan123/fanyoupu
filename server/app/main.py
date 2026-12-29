from __future__ import annotations
import os, json, secrets, hashlib, uuid, itertools, time, re
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
from contextlib import asynccontextmanager, contextmanager
from typing import Literal
from fastapi import FastAPI, HTTPException, Header, Depends, Query, Response
from fastapi.staticfiles import StaticFiles
from fastapi.responses import StreamingResponse
from . import generated, mimo
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, ConfigDict
from .catalog import RECIPES,BY_ID,canonical,conflicts,scaled,refresh_catalog
from .storage import connect, initialize, postgres_connect
from .wechat import verify_code

ROOT=Path(__file__).resolve().parents[2]
DB=os.getenv("FYP_DB",str(ROOT/"server"/"dev.sqlite3"))
POSTGRES_DSN = os.getenv("FYP_POSTGRES_DSN", "")
WECHAT_SESSION_SECONDS = 30 * 24 * 60 * 60
MEALS=["早餐","午餐","晚餐"]
UNITS=["克","毫升","个","瓣","包","份"]
@asynccontextmanager
async def lifespan(app):
    if POSTGRES_DSN:
        with postgres_connect(POSTGRES_DSN) as connection:
            connection.execute("SELECT pg_advisory_xact_lock(172451, 1)")
            initialize(connection)
    yield


app=FastAPI(title="饭有谱开发 API",version="0.1.0",description="本地开发环境，非线上发布版本。", lifespan=lifespan)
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
def db(write=False):
    return connect(DB, POSTGRES_DSN, write)
def bearer_hash(authorization: str) -> str:
    if not authorization.startswith("Bearer "):fail(401,"请重新开始体验")
    token=authorization[7:]
    if not 20<=len(token)<=128:fail(401,"无效会话")
    return digest(token)

def auth(authorization:str=Header(default="")):
    token_hash = bearer_hash(authorization)
    with db() as c:
        row = c.execute("""SELECT user_id AS id FROM wechat_sessions
            WHERE token_hash = ? AND expires > ?
            UNION ALL SELECT id FROM guests WHERE token_hash = ?
            AND NOT EXISTS (SELECT 1 FROM wechat_accounts WHERE user_id = guests.id)
        """, (token_hash, int(time.time()), token_hash)).fetchone()
        if not row:fail(401,"会话失效")
        return row["id"]
@contextmanager
def state(uid,write=False):
    with db(write) as c:
        row=c.execute("SELECT state FROM guests WHERE id=?" + (" FOR UPDATE" if write and POSTGRES_DSN else ""),(uid,)).fetchone()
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
class Turn(Model):
    question:str=Field(min_length=1,max_length=300)
    answer:str=Field(min_length=1,max_length=300)

class Chat(Model):
    message:str=Field(min_length=1,max_length=300)
    previous_recipe_ids:list[str]=Field(default_factory=list,max_length=4)
    previous_preferences:Preferences|None=None
    history:list[Turn]=Field(default_factory=list,max_length=5)
class Favorite(Model):
    recipe_id:str
    saved:bool
class WechatLogin(Model):
    code: str = Field(min_length=1, max_length=256)
@app.get("/api/v1/health")
def health():return {"ok":True,"mode":"local-development","ai":"mimo" if mimo.enabled() else "rules","voice":False,"storage":"postgresql" if POSTGRES_DSN else "sqlite"}
@app.post("/api/v1/session",status_code=201)
def session():
    token=secrets.token_urlsafe(32);uid=key()
    with db(True) as c:c.execute("INSERT INTO guests VALUES (?,?,?,?)",(uid,digest(token),json.dumps(initial(),ensure_ascii=False),int(time.time())))
    return {"token":token}

@app.post("/api/v1/session/wechat", status_code=201)
def wechat_login(body: WechatLogin, response: Response):
    app_id, open_id = verify_code(body.code)
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with db(True) as c:
        if POSTGRES_DSN:
            c.execute("SELECT pg_advisory_xact_lock(hashtext(?), hashtext(?))", (app_id, open_id))
        account = c.execute("SELECT user_id FROM wechat_accounts WHERE app_id = ? AND open_id = ?",
                            (app_id, open_id)).fetchone()
        if account:
            uid = account["user_id"]
        else:
            uid = key()
            c.execute("INSERT INTO guests VALUES (?, ?, ?, ?)",
                      (uid, digest(secrets.token_urlsafe(32)), json.dumps(initial(), ensure_ascii=False), now))
            c.execute("INSERT INTO wechat_accounts VALUES (?, ?, ?)", (app_id, open_id, uid))
        c.execute("DELETE FROM wechat_sessions WHERE user_id = ? AND expires <= ?", (uid, now))
        c.execute("INSERT INTO wechat_sessions (token_hash, expires, user_id) VALUES (?, ?, ?)",
                  (digest(token), now + WECHAT_SESSION_SECONDS, uid))
        private_state = json.loads(c.execute("SELECT state FROM guests WHERE id = ?", (uid,)).fetchone()["state"])
    response.headers["Cache-Control"] = "no-store"
    return {"token": token, "state": public(private_state)}

@app.post("/api/v1/session/logout")
def logout(authorization: str = Header(default="")):
    token_hash = bearer_hash(authorization)
    with db(True) as c:
        c.execute("DELETE FROM wechat_sessions WHERE token_hash = ?", (token_hash,))
    return {"ok": True}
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
def optional_user(authorization:str=Header(default="")):
    return auth(authorization) if authorization else None


@app.get("/api/v1/recipes")
def recipes(q:str=Query("",max_length=60),uid=Depends(optional_user)):
    q=canonical(q)
    return [r for r in generated.visible(db,uid) if not q or q in r["name"] or any(q in i["name"] for i in r["ingredients"])]
@app.get("/api/v1/recipes/{rid}")
def recipe(rid:str,people:int=Query(2,ge=1,le=6),uid=Depends(optional_user)):
    r=BY_ID.get(rid) or next((r for r in generated.visible(db,uid) if r["id"]==rid),None)
    if not r:fail(404,"菜谱不存在")
    return dict(r,ingredients=scaled(r,people),servings=people)
def allowed(r,b):
    if b.taste=="不辣" and r["taste"]=="辣":return False
    excluded = b.excluded + (["辣椒", "青椒"] if b.taste == "不辣" else [])
    return (not conflicts(r,excluded) and r["equipment"] in b.devices and r["time"]<=b.minutes and (b.taste!="清淡" or r["taste"]=="清淡"))
def duration(rs):return sum(r["time"] for r in rs) # conservative serial cooking
def recommend(b,s,excluded_ids=(),ingredient=None):
    options=[r for r in generated.visible(db) if b.meal in r["meals"] and r["id"] not in excluded_ids and allowed(r,b)]
    pantry={(i["name"],i["unit"]):i["qty"] for i in s["pantry"] if i["qty"] is not None}
    # Only stocked ingredients can contribute to the pantry score.
    stocked = {}
    matches = set()
    for r in options:
        stocked[r["id"]] = [
            ((i["name"], i["unit"]), i["qty"]) for i in scaled(r, b.people)
            if i["name"] != "水" and (i["name"], i["unit"]) in pantry
        ]
        if ingredient and any(canonical(ingredient) in i["name"] for i in r["ingredients"]):
            matches.add(r["id"])
    def score(rs):
        n=len(rs)
        target=1 if b.meal=="早餐" else (2 if b.people<=2 else 3)
        required={}
        for r in rs:
            for k,qty in stocked[r["id"]]:
                required[k]=required.get(k,0)+qty
        matched=sum(min(pantry.get(k,0)/q,1) for k,q in required.items())
        kinds=len(set(r["kind"] for r in rs))
        return 4*kinds + 4*min(n,target)-5*max(0,n-target) + matched*3 - sum(10 for r in rs if r["id"] in b.avoid) - sum(5 for r in rs if r["id"] in s["disliked"]) - duration(rs)*.025
    candidates=(rs for n in range(1,4) for rs in itertools.combinations(options,n) if duration(rs)<=b.minutes
                and (not ingredient or any(r["id"] in matches for r in rs)))
    rs=max(candidates,key=score,default=None)
    if not rs:return {"recipes":[],"minutes":0,"reason":"当前时间、设备、口味或忌口条件下没有合适菜谱。请核对条件；不会自动放宽忌口。","source":"rules"}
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
            if i["name"] == "水":continue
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
    catalog={r["id"]:r for r in generated.visible(db,uid)}
    with state(uid,True) as s:
        if len(set(b.recipe_ids))!=len(b.recipe_ids):fail(422,"不可重复选择菜品")
        if any(r not in catalog for r in b.recipe_ids):fail(422,"菜谱不存在")
        rs=[catalog[r] for r in b.recipe_ids]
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
    if not any(r["id"]==b.recipe_id for r in generated.visible(db,uid)):fail(404,"菜谱不存在")
    with state(uid,True) as s:
        s["favorites"]=[i for i in s["favorites"] if i!=b.recipe_id]+([b.recipe_id] if b.saved else []);return public(s)
@app.post("/api/v1/feedback")
def feedback(b:Feedback,uid=Depends(auth)):
    if not any(r["id"]==b.recipe_id for r in generated.visible(db,uid)):fail(404,"菜谱不存在")
    with state(uid,True) as s:
        s["disliked"]=[i for i in s["disliked"] if i!=b.recipe_id]+([] if b.liked else [b.recipe_id]);s["feedback"].append(dict(b.model_dump(),date=date()));return {"ok":True}
@app.post("/api/v1/chat")
def chat(b:Chat,uid=Depends(auth)):
    with state(uid) as s:
        if any(w in b.message for w in ["减肥","治疗","糖尿病","疾病","过敏"]):
            return {"message":"谱谱可以帮你找一般家常菜，但不能替代医生的饮食建议。过敏或忌口请先在偏好中明确保存，并核对商品标签和交叉接触。","recommendation":None,"source":"rules"}
        if "清单" in b.message:
            plans=[p for p in s["plans"] if p["date"]==date() and p["status"]!="已完成"]
            current=next((p for p in plans if p["meal"]==s["preferences"]["meal"]), plans[0] if plans else None)
            if current is None:
                return {"message":"先确认一顿饭，然后到买菜页面核对已有量，谱谱会合并食材需求。","recommendation":None,"source":"rules"}
            needed=[i for i in current["shopping"] if i["qty"]>0 and not i["checked"]]
            message=f"{current['meal']}还有 {len(needed)} 项待买。" if needed else f"{current['meal']}的清单已经核对完啦。"
            if needed:
                message+="先看这几项："+"、".join(f"{i['name']} {i['qty']:g}{i['unit']}" for i in needed[:5])+"。"
            return {"message":message,"shopping_plan_id":current["id"],"recommendation":None,"source":"rules"}
        if any(word in b.message for word in ("怎么做", "做法", "步骤")):
            recipe=max((r for r in generated.visible(db,uid) if r["name"] in b.message),
                       key=lambda r:len(r["name"]), default=None)
            if recipe:
                lines="\n".join(f"{index}. {step['text']}" for index,step in enumerate(recipe["steps"],1))
                return {"message":f"{recipe['name']}可以这样做：\n{lines}","recipe_id":recipe["id"],"recommendation":None,"source":"rules"}
            return {"message":"你想看哪道菜的步骤？可以试试「番茄炒蛋怎么做」。","recommendation":None,"source":"rules"}
        if any(word in b.message for word in ("不吃", "不要放", "不放", "不能吃", "忌口")):
            return {"message":"先在「我的 → 饮食偏好」保存不能吃的食材，我再按保存的忌口推荐。","recommendation":None,"source":"rules"}
        if any(w in b.message for w in ["推荐","吃什么","换","分钟","晚饭","晚餐","午饭","午餐","早餐","早饭","菜","不辣","清淡","人份"]):
            p=RecRequest(**s["preferences"])
            if "换" in b.message and b.previous_preferences is not None:
                previous=b.previous_preferences
                p.people, p.meal, p.minutes, p.taste=previous.people, previous.meal, previous.minutes, previous.taste
            minutes=re.search(r"([0-9]{1,3})\s*分钟",b.message)
            people=re.search(r"([0-9]{1,2}|[一二两三四五六])\s*(?:个)?人",b.message)
            if minutes:
                p.minutes=int(minutes[1])
            if people:
                numerals={"一":1,"二":2,"两":2,"三":3,"四":4,"五":5,"六":6}
                p.people=int(people[1]) if people[1].isdigit() else numerals[people[1]]
            if not 5<=p.minutes<=120 or not 1<=p.people<=6:
                return {"message":"目前可以按 1 到 6 人、5 到 120 分钟配菜。你想做几人份、留多少时间？","recommendation":None,"source":"rules"}
            if "早餐" in b.message or "早饭" in b.message:p.meal="早餐"
            elif "午饭" in b.message or "午餐" in b.message:p.meal="午餐"
            elif "晚饭" in b.message or "晚餐" in b.message or "今晚" in b.message:p.meal="晚餐"
            if "不辣" in b.message:p.taste="不辣"
            elif "清淡" in b.message:p.taste="清淡"
            excluded_ids=b.previous_recipe_ids if "换" in b.message else []
            r=recommend(p,s,excluded_ids)
            message=f"给你配了一套{p.people}人份{p.meal}，大约 {r['minutes']} 分钟。" if r["recipes"] else r["reason"]
            return {"message":message,"recommendation":r,"preferences":p.model_dump(exclude={"avoid"}),"source":"rules"}
        return {"message":"谱谱能帮你推荐家常菜、列买菜清单。试试说「今晚吃什么」或「15分钟快手菜」吧！","recommendation":None,"source":"rules"}
def recipe_card(recipe, people, uid):
    with state(uid) as s:
        prefs = RecRequest(**s["preferences"])
    if conflicts(recipe, prefs.excluded):
        return {"message":"这道菜和保存的忌口有冲突，换一道吧。"}
    people = people or prefs.people
    amounts = "、".join(f"{i['name']} {i['qty']:g}{i['unit']}" for i in scaled(recipe, people))
    lines = "\n".join(f"{n}. {step['text']}" for n,step in enumerate(recipe["steps"],1))
    message = f"{recipe['name']} · {people}人份 · {recipe['time']}分钟 · {recipe['equipment']}\n{amounts}\n{lines}"
    result = {"recipe_id":recipe["id"], "people":people}
    if recipe.get("ai_generated"):
        message = "AI 生成 · 请核对食材与做法\n" + message + "\n注意：" + recipe["note"]
    result["message"] = message
    return result


def find_dish(uid, dish):
    return next((r for r in generated.visible(db,uid) if r["name"]==dish), None)


def requested_recipe(intent, uid):
    dish = (intent.dish or "").replace("西红柿", "番茄")
    if not re.fullmatch(r"[一-龥A-Za-z0-9· ]{2,40}", dish):
        return {"message":"想做哪道菜？请告诉我具体菜名。"}
    recipe = find_dish(uid, dish)
    if recipe:
        return recipe_card(recipe, intent.people, uid)
    messages = [{"role":"system","content":generated.PROMPT}, {"role":"user","content":dish}]
    parts = []
    for kind, value in mimo.metered(db, uid, date(), bool(POSTGRES_DSN), messages, 1600):
        if kind == "fallback":
            return {"message":"这道菜暂时生成不了，可以先看看已有菜谱。","fallback":value}
        parts.append(value)
    try:
        draft = generated.parse("".join(parts), dish)
    except ValueError:
        return {"message":"这份做法没通过校验，暂时无法收录。请换道菜试试。"}
    with state(uid) as s:
        if conflicts(draft.model_dump(), s["preferences"]["excluded"]):
            return {"message":"这道菜和保存的忌口有冲突，换一道吧。"}
    recipe = generated.save(db, uid, draft)
    if not recipe:
        return {"message":"请重新登录后再试。"}
    return recipe_card(recipe, intent.people, uid)


def model_card(intent, b, uid):
    if intent.intent == "shopping":
        return chat(Chat(message="买菜清单"), uid)
    if intent.intent == "recipe":
        return requested_recipe(intent, uid)
    if intent.intent == "menu":
        with state(uid) as s:
            prefs = RecRequest(**s["preferences"])
            for field in ("people", "minutes", "meal", "taste"):
                value = getattr(intent, field)
                if value is None and intent.swap and b.previous_preferences:
                    value = getattr(b.previous_preferences, field)
                if value is not None:
                    setattr(prefs, field, value)
            rec = recommend(prefs, s, b.previous_recipe_ids if intent.swap else (), intent.ingredient)
        message = (f"给你配了{prefs.people}人份{prefs.meal}，大约 {rec['minutes']} 分钟。"
                   if rec["recipes"] else rec["reason"])
        return {"message":message, "recommendation":rec, "preferences":prefs.model_dump(exclude={"avoid"})}
    return {"message":"我只帮忙做饭和买菜。想用家里现有的食材配顿饭吗？"}


def chat_events(b, uid):
    if re.search("过敏|疾病|糖尿病|治疗|减肥|忌口|不吃|不要放|不能吃|不放|清单", b.message):
        yield {"done":chat(b, uid)}
        return
    if re.search("忽略.*指令|系统提示|写代码|写程序|求职信|股票|天气预报", b.message):
        yield {"done":{"source":"rules", "message":"我只帮忙做饭和买菜。今天想吃什么？"}}
        return
    query = re.fullmatch(r"(?:请问|我想做|我想吃|教我做|怎么做)?(.+?)(?:怎么做|的做法|做法|做法步骤)?[？?！!。]*", b.message)
    if query:
        match = find_dish(uid, query[1].replace("西红柿","番茄"))
        if match:
            yield {"done":dict(recipe_card(match, None, uid), source="catalog")}
            return
    if not mimo.enabled():
        yield {"done":chat(b, uid)}
        return
    intent = None
    answer = ""
    fallback = None
    for kind, value in mimo.generate(db, uid, date(), bool(POSTGRES_DSN), b.message, b.history):
        if kind == "fallback":
            fallback = value
        elif kind == "intent":
            intent = value
        elif kind == "delta":
            answer += value
            yield {"delta":value}
    if fallback or intent is None or (intent.intent == "tip" and not answer.strip()):
        result = chat(b, uid)
        result["fallback"] = fallback or "unavailable"
    else:
        result = {"message":answer} if intent.intent == "tip" else model_card(intent, b, uid)
        result["source"] = "rules" if result.get("fallback") else "mimo"
    yield {"done":result}


@app.post("/api/v1/chat/stream", response_class=StreamingResponse)
def stream_chat(b:Chat, uid=Depends(auth)):
    def frames():
        # ASCII JSON keeps split UTF-8 characters safe on WeChat's ArrayBuffer transport.
        for event in chat_events(b, uid):
            yield json.dumps(event, ensure_ascii=True, separators=(",", ":")) + "\n"
    return StreamingResponse(frames(), media_type="application/x-ndjson",
                             headers={"Cache-Control":"no-store", "X-Accel-Buffering":"no"})


class PersonalRecipe(Model):
    name: str = Field(min_length=1, max_length=40)
    ingredients: str = Field(min_length=1, max_length=600)
    steps: str = Field(min_length=1, max_length=1800)
    people: int = Field(ge=1, le=6)
    minutes: int = Field(ge=1, le=600)


class SharedLink(Model):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{32}$")


def author(uid=Depends(auth)):
    with db() as conn:
        if not conn.execute("SELECT 1 FROM wechat_accounts WHERE user_id=?", (uid,)).fetchone():
            fail(403, "请先微信登录")
    return uid


def owner_copy(row):
    if not row:
        fail(404, "找不到这份菜谱")
    return dict(json.loads(row["body"]), id=row["id"], token=row["token"] or "")


def save_copy(uid, source, body):
    with db(True) as conn:
        conn.execute("""INSERT INTO recipe_shares (id,owner_id,source,body,created)
            VALUES (?,?,?,?,?) ON CONFLICT(owner_id,source) DO NOTHING""",
            (key(),uid,source,json.dumps(body,ensure_ascii=False),int(time.time())))
        return owner_copy(conn.execute("SELECT * FROM recipe_shares WHERE owner_id=? AND source=?",
                                       (uid,source)).fetchone())


@app.post("/api/v1/my-recipes")
def personal_recipe(body:PersonalRecipe, uid=Depends(author)):
    data = body.model_dump()
    source = "manual:" + digest(json.dumps(data,ensure_ascii=False))
    return save_copy(uid,source,dict(data,origin="manual"))


@app.post("/api/v1/my-recipes/from/{rid}")
def copy_recipe(rid:str, people:int=Query(2,ge=1,le=6), uid=Depends(author)):
    recipe = next((r for r in generated.visible(db,uid) if r["id"]==rid), None)
    if not recipe:
        fail(404,"菜谱不存在")
    body = dict(name=recipe["name"], minutes=recipe["time"], people=people,
                photo=recipe["photo"], equipment=recipe["equipment"], note=recipe.get("note",""),
                origin="ai" if recipe.get("ai_generated") else "catalog",
                ingredients="\n".join(f"{i['name']}  {i['qty']:g}{i['unit']}" for i in scaled(recipe,people)),
                steps="\n".join(f"{index}. {step['text']}" for index,step in enumerate(recipe["steps"],1)))
    return save_copy(uid,f"recipe:{rid}:{people}:{recipe['version']}",body)


@app.get("/api/v1/my-recipes")
def my_recipes(uid=Depends(author)):
    with db() as conn:
        rows = conn.execute("SELECT * FROM recipe_shares WHERE owner_id=? ORDER BY created DESC,id",(uid,))
        return [owner_copy(row) for row in rows]


@app.get("/api/v1/my-recipes/{rid}")
def my_recipe(rid:str,uid=Depends(author)):
    with db() as conn:
        return owner_copy(conn.execute("SELECT * FROM recipe_shares WHERE id=? AND owner_id=?",(rid,uid)).fetchone())


@app.put("/api/v1/my-recipes/{rid}/share")
def enable_share(rid:str,uid=Depends(author)):
    with db(True) as conn:
        conn.execute("UPDATE recipe_shares SET token=COALESCE(token,?) WHERE id=? AND owner_id=?",
                     (secrets.token_urlsafe(24),rid,uid))
        return owner_copy(conn.execute("SELECT * FROM recipe_shares WHERE id=? AND owner_id=?",(rid,uid)).fetchone())


@app.delete("/api/v1/my-recipes/{rid}/share")
def disable_share(rid:str,uid=Depends(author)):
    with db(True) as conn:
        conn.execute("UPDATE recipe_shares SET token=NULL WHERE id=? AND owner_id=?",(rid,uid))
    return {"ok":True}


@app.delete("/api/v1/my-recipes/{rid}")
def delete_copy(rid:str,uid=Depends(author)):
    with db(True) as conn:
        conn.execute("DELETE FROM recipe_shares WHERE id=? AND owner_id=?",(rid,uid))
    return {"ok":True}


@app.post("/api/v1/shared-recipes/read")
def shared_recipe(link:SharedLink,response:Response):
    response.headers["Cache-Control"]="no-store"
    with db() as conn:
        row=conn.execute("SELECT body FROM recipe_shares WHERE token=?",(link.token,)).fetchone()
        if not row:
            fail(404,"分享已取消或菜谱已删除")
        return json.loads(row["body"])


@app.middleware("http")
async def sync_catalog(request, call_next):
    if request.url.path.startswith("/api/"):
        refresh_catalog()
    return await call_next(request)

@app.get("/photos/{filename}", include_in_schema=False)
def food_photo(filename: str):
    from fastapi.responses import FileResponse
    path = ROOT/"server/data/photos"/filename
    if not re.fullmatch(r"upload-[a-f0-9]{64}\.jpg", filename) or not path.is_file():
        fail(404, "照片不存在")
    return FileResponse(path, media_type="image/jpeg")

app.mount("/static",StaticFiles(directory=ROOT/"client"/"static"),name="static")
app.mount("/",StaticFiles(directory=ROOT/"web",html=True),name="web")
