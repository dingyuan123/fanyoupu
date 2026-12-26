import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main

def guest(c):
    res=c.post("/api/v1/session"); assert res.status_code==201
    return {"Authorization":"Bearer "+res.json()["token"]}
def ok(res,status=200):
    assert res.status_code==status,res.text
    return res.json()
def pref(c,h,**update):
    p=ok(c.get("/api/v1/state",headers=h))["preferences"]
    return dict(p,**update)
def confirm(c,h,ids=("tomato","bok"),**upd):
    p=pref(c,h,**upd)
    return c.post("/api/v1/plans",headers=h,json=dict(p,recipe_ids=list(ids),replace=False))
def test_health_and_web(client):
    assert ok(client.get("/api/v1/health"))["ok"]
    assert "饭有谱" in client.get("/").text
    assert client.get("/static/pupu/pupu-happy.png").status_code==200
def test_private_guest_and_delete(client):
    c=client;a,b=guest(c),guest(c)
    assert c.get("/api/v1/state").status_code==401
    p=ok(confirm(c,a))
    assert ok(c.get("/api/v1/state",headers=b))["plans"]==[]
    assert c.put(f"/api/v1/plans/{p['id']}/cook",headers=b,json={"recipe_index":0,"step":0}).status_code==404
    assert ok(c.delete("/api/v1/session",headers=a))["ok"]
    assert c.get("/api/v1/state",headers=a).status_code==401
def test_recommendation_constraints(client):
    c=client;h=guest(c)
    p=pref(c,h,minutes=15,excluded=["鸡蛋","豆制品"],devices=["炒锅"])
    ok(c.put("/api/v1/preferences",headers=h,json=p))
    r=ok(c.post("/api/v1/recommendations",headers=h,json=p))
    assert r["recipes"] and r["minutes"]<=15
    assert not any(i["name"] in ["鸡蛋","豆腐"] for r in r["recipes"] for i in r["ingredients"])
    # stale client cannot bypass saved exclusions
    assert not any(r["id"] in ["tomato","egg"] for r in ok(c.post("/api/v1/recommendations",headers=h,json=dict(p,excluded=[])))["recipes"])
    assert confirm(c,h,ids=("tomato",),excluded=[]).status_code==422
    r=ok(c.post("/api/v1/recommendations",headers=h,json=dict(p,devices=[])))
    assert r["recipes"]==[] and r["reason"]
def test_portions_and_search(client):
    c=client
    r=ok(c.get("/api/v1/recipes/tomato?people=4"))
    assert next(i for i in r["ingredients"] if i["name"]=="鸡蛋")["qty"]==6
    assert next(i for i in r["ingredients"] if i["name"]=="盐")["qty"]==2
    assert "tomato" in [r["id"] for r in ok(c.get("/api/v1/recipes",params={"q":"西红柿"}))]
    assert ok(c.get("/api/v1/recipes",params={"q":"不存在的菜"}))==[]
def test_plan_idempotent_and_aggregation(client):
    c=client;h=guest(c)
    s=ok(c.post("/api/v1/pantry",headers=h,json={"name":"西红柿","qty":1,"unit":"个"}))
    assert s["pantry"][0]["name"]=="番茄"
    q=ok(confirm(c,h));p=ok(confirm(c,h))
    assert p["id"]==q["id"] and p["shopping"]==q["shopping"]
    assert len(ok(c.get("/api/v1/state",headers=h))["plans"])==1
    oil=next(i for i in p["shopping"] if i["name"]=="食用油")
    assert oil["required"]==18
    i=next(i for i in p["shopping"] if i["name"]=="番茄")
    assert i["required"]==2 and i["suggested_have"]==1 and i["have"]==0
    path=f"/api/v1/plans/{p['id']}/shopping/{i['id']}"
    p=ok(c.put(path+"/allocation",headers=h,json={"have":1}))
    assert next(x for x in p["shopping"] if x["id"]==i["id"])["qty"]==1
    assert c.put(path+"/allocation",headers=h,json={"have":3}).status_code==422
    p=ok(c.put(path,headers=h,json={"checked":True}))
    assert next(x for x in p["shopping"] if x["id"]==i["id"])["checked"]
    assert len(ok(c.get("/api/v1/state",headers=h))["pantry"])==1
def test_plan_replace_preserves_manual(client):
    c=client;h=guest(c);p=ok(confirm(c,h))
    path=f"/api/v1/plans/{p['id']}/shopping"
    p=ok(c.post(path,headers=h,json={"name":"纸巾","qty":1,"unit":"包"}))
    manual=next(i for i in p["shopping"] if i["manual"])
    assert confirm(c,h,ids=("pepper","bok")).status_code==409
    p2=ok(c.post("/api/v1/plans",headers=h,json=dict(pref(c,h),recipe_ids=["pepper","bok"],replace=True)))
    assert p2["id"]==p["id"] and manual in p2["shopping"]
    assert not any(i["name"]=="番茄" for i in p2["shopping"])
    assert not any(i["manual"] for i in ok(c.delete(path+"/"+manual["id"],headers=h))["shopping"])
def test_pantry_unknown_and_edit(client):
    c=client;h=guest(c)
    s=ok(c.post("/api/v1/pantry",headers=h,json={"name":"鸡蛋","qty":None,"unit":"个"}))
    i=s["pantry"][0];p=ok(confirm(c,h))
    e=next(i for i in p["shopping"] if i["name"]=="鸡蛋")
    assert e["suggested_have"] is None and e["qty"]==3
    s=ok(c.put("/api/v1/pantry/"+i["id"],headers=h,json={"name":"鸡蛋","qty":2,"unit":"个"}))
    assert s["pantry"][0]["qty"]==2
    s=ok(c.delete("/api/v1/pantry/"+i["id"],headers=h));assert s["pantry"]==[]
def test_cooking_resume_complete(client):
    c=client;h=guest(c);p=ok(confirm(c,h));path="/api/v1/plans/"+p["id"]
    assert c.post(path+"/complete",headers=h).status_code==409
    ok(c.put(path+"/cook",headers=h,json={"recipe_index":0,"step":1}))
    s=ok(c.get("/api/v1/state",headers=h));assert s["plans"][0]["step"]==1 and s["plans"][0]["status"]=="烹饪中"
    assert c.put(path+"/cook",headers=h,json={"recipe_index":9,"step":4}).status_code==422
    assert c.post(path+"/complete",headers=h).status_code==409
    last=len(p["recipes"][-1]["steps"])-1
    ok(c.put(path+"/cook",headers=h,json={"recipe_index":len(p["recipes"])-1,"step":last}))
    assert ok(c.post(path+"/complete",headers=h))["status"]=="已完成"
    assert ok(c.post(path+"/complete",headers=h))["status"]=="已完成"
    i=p["shopping"][0]
    assert c.put(path+"/shopping/"+i["id"],headers=h,json={"checked":True}).status_code==409
def test_new_allergy_blocks_existing_cooking(client):
    c=client;h=guest(c);p=ok(confirm(c,h))
    ok(c.put("/api/v1/preferences",headers=h,json=pref(c,h,excluded=["蛋"])))
    assert c.put(f"/api/v1/plans/{p['id']}/cook",headers=h,json={"recipe_index":0,"step":0}).status_code==409
def test_favorite_feedback_and_chat(client):
    c=client;h=guest(c)
    assert ok(c.put("/api/v1/favorites",headers=h,json={"recipe_id":"bok","saved":True}))["favorites"]==["bok"]
    assert ok(c.put("/api/v1/favorites",headers=h,json={"recipe_id":"bok","saved":True}))["favorites"]==["bok"]
    assert ok(c.put("/api/v1/favorites",headers=h,json={"recipe_id":"bok","saved":False}))["favorites"]==[]
    ok(c.post("/api/v1/feedback",headers=h,json={"recipe_id":"bok","liked":False}))
    assert ok(c.get("/api/v1/state",headers=h))["disliked"]==["bok"]
    r=ok(c.post("/api/v1/chat",headers=h,json={"message":"15分钟快手菜"}))
    assert r["source"]=="rules" and r["recommendation"]["minutes"]<=15
    assert ok(c.get("/api/v1/state",headers=h))["preferences"]["minutes"]==30
    assert ok(c.get("/api/v1/state",headers=h))["plans"]==[]
    assert ok(c.post("/api/v1/chat",headers=h,json={"message":"糖尿病治疗"}))["recommendation"] is None
def test_validation_and_cors(client):
    c=client;h=guest(c)
    assert c.post("/api/v1/pantry",headers=h,json={"name":"盐","unit":"克","qty":-1}).status_code==422
    assert c.put("/api/v1/preferences",headers=h,json=pref(c,h,people=0)).status_code==422
    r=c.options("/api/v1/state",headers={"Origin":"http://localhost:5173","Access-Control-Request-Method":"GET","Access-Control-Request-Headers":"Authorization"})
    assert r.status_code==200 and r.headers["access-control-allow-origin"]=="http://localhost:5173"
    assert "access-control-allow-origin" not in c.get("/api/v1/health",headers={"Origin":"https://not-your-app.example"}).headers

class ApiTests(unittest.TestCase):
    pass

# Each test owns a temporary isolated SQLite database.
def wrap(fn):
    def run(self):
        with tempfile.TemporaryDirectory() as td, patch.object(main,"DB",str(Path(td)/"test.sqlite3")), TestClient(main.app) as c:
            fn(c)
    return run
for name, fn in list(globals().items()):
    if name.startswith("test_") and callable(fn):
        setattr(ApiTests,name,wrap(fn))
if __name__=="__main__":unittest.main(verbosity=2)
