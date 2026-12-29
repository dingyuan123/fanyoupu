import unittest
import json
import tempfile
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import main, wechat, mimo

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


def test_expanded_catalog_and_pupu_tasks(client):
    c=client;h=guest(c)
    catalog=ok(c.get("/api/v1/recipes"))
    assert len(catalog)>=101 and len({r["id"] for r in catalog})==len(catalog)
    from app.catalog import conflicts
    dishes = {r["name"]: r for r in catalog}
    assert len(dishes)==len(catalog)
    assert {i["name"] for i in dishes["南瓜粥"]["ingredients"]}=={"大米","南瓜","水"}
    assert all(r.get("note") for r in catalog if r.get("ai_generated"))
    for dish, exclusion in [("红烧肉","猪肉"), ("水煮肉片","猪肉"), ("咖喱鱼蛋","海鲜"),
                            ("鸡蛋布丁","奶制品"), ("三杯鸡","鸡肉")]:
        assert conflicts(dishes[dish], [exclusion])
    pork = ok(c.get("/api/v1/recipes/wikibooks-12260", params={"people":4}))
    assert pork["name"] == "红烧肉" and pork["ingredients"][0]["qty"] == 700
    assert {"汤羹","主食","主菜","配菜"} == {r["kind"] for r in catalog}
    assert all(r["ingredients"] and r["steps"] and r["meals"] for r in catalog)
    assert any(r["id"]=="tomato-tofu-soup" for r in ok(c.get("/api/v1/recipes",params={"q":"豆腐"})))
    scaled=ok(c.get("/api/v1/recipes/tomato-tofu-soup",params={"people":4}))
    assert next(i for i in scaled["ingredients"] if i["name"]=="嫩豆腐")["qty"]==480

    def ask(message, **kwargs):
        return ok(c.post("/api/v1/chat",headers=h,json={"message":message,**kwargs}))

    assert ask("青椒炒牛肉怎么做")["recipe_id"] == dishes["青椒炒牛肉"]["id"]
    assert ask("胡萝卜鸡蛋饼怎么做")["recipe_id"] == dishes["胡萝卜鸡蛋饼"]["id"]
    breakfast=ask("推荐三人份 15 分钟早餐，不辣")
    menu=breakfast["recommendation"]["recipes"]
    assert menu and all(r["servings"]==3 and "早餐" in r["meals"] for r in menu)
    assert breakfast["preferences"]["taste"]=="不辣"
    assert breakfast["recommendation"]["minutes"]<=15
    replaced=ask("换一套",previous_recipe_ids=[r["id"] for r in menu],previous_preferences=breakfast["preferences"])
    assert replaced["preferences"]==breakfast["preferences"]
    assert replaced["recommendation"]["recipes"]
    assert {r["id"] for r in menu}.isdisjoint(r["id"] for r in replaced["recommendation"]["recipes"])
    assert ask("番茄豆腐汤怎么做")["recipe_id"]=="tomato-tofu-soup"
    assert ask("8人份推荐")["recommendation"] is None
    assert ask("不吃虾，推荐晚饭")["recommendation"] is None
    assert ask("帮我列买菜清单").get("shopping_plan_id") is None
    assert ok(c.get("/api/v1/state",headers=h))["plans"]==[]

    plan=ok(confirm(c,h,ids=("tomato-tofu-soup",)))
    assert "水" not in {item["name"] for item in plan["shopping"]}
    shopping=ask("帮我列买菜清单")
    assert shopping["shopping_plan_id"]==plan["id"] and "嫩豆腐" in shopping["message"]
    spicy=confirm(c,h,ids=("pepper",),taste="不辣")
    assert spicy.status_code==422
def test_validation_and_cors(client):
    c=client;h=guest(c)
    assert c.post("/api/v1/pantry",headers=h,json={"name":"盐","unit":"克","qty":-1}).status_code==422
    assert c.put("/api/v1/preferences",headers=h,json=pref(c,h,people=0)).status_code==422
    r=c.options("/api/v1/state",headers={"Origin":"http://localhost:5173","Access-Control-Request-Method":"GET","Access-Control-Request-Headers":"Authorization"})
    assert r.status_code==200 and r.headers["access-control-allow-origin"]=="http://localhost:5173"
    assert "access-control-allow-origin" not in c.get("/api/v1/health",headers={"Origin":"https://not-your-app.example"}).headers

def test_wechat_login_and_account_isolation(client):
    c = client
    guest_headers = guest(c)
    ok(c.put("/api/v1/favorites", headers=guest_headers, json={"recipe_id": "bok", "saved": True}))

    def login(open_id):
        with patch.object(main, "verify_code", return_value=("test-app", open_id)) as verify:
            result = ok(c.post("/api/v1/session/wechat", json={"code": "test-code"}), 201)
        verify.assert_called_once_with("test-code")
        assert set(result) == {"token", "state"}
        return {"Authorization": "Bearer " + result["token"]}, result["state"]

    first, empty = login("first-user")
    assert empty["favorites"] == []
    ok(c.put("/api/v1/favorites", headers=first, json={"recipe_id": "tomato", "saved": True}))
    concurrent, resumed = login("first-user")
    assert concurrent != first and resumed["favorites"] == ["tomato"]
    second, separated = login("second-user")
    assert separated["favorites"] == []
    ok(c.post("/api/v1/session/logout", headers=first))
    assert c.get("/api/v1/state", headers=first).status_code == 401
    assert ok(c.get("/api/v1/state", headers=concurrent))["favorites"] == ["tomato"]
    with patch.object(main, "WECHAT_SESSION_SECONDS", 0):
        expired, _ = login("first-user")
    assert c.get("/api/v1/state", headers=expired).status_code == 401
    ok(c.delete("/api/v1/session", headers=concurrent))
    assert c.get("/api/v1/state", headers=concurrent).status_code == 401
    assert login("first-user")[1]["favorites"] == []
    assert ok(c.get("/api/v1/state", headers=second))["favorites"] == []
    assert ok(c.get("/api/v1/state", headers=guest_headers))["favorites"] == ["bok"]


def test_wechat_exchange_validates_provider_response(client):
    c = client
    with patch.dict("os.environ", {"FYP_WECHAT_APP_ID": "test-app", "FYP_WECHAT_APP_SECRET": "test-secret"}):
        with patch.object(wechat, "build_opener") as opener:
            exchange = opener.return_value.open
            exchange.return_value = BytesIO(b'{"openid":"real-user","session_key":"server-only"}')
            result = c.post("/api/v1/session/wechat", json={"code": "abc123"})
            assert result.status_code == 201
            assert "server-only" not in result.text and "real-user" not in result.text
            url = exchange.call_args.args[0]
            assert url.startswith("https://api.weixin.qq.com/sns/jscode2session?")
            assert "js_code=abc123" in url and "grant_type=authorization_code" in url
            for response, status in [(b'{"errcode":40029}', 401), (b'{"errcode":45011}', 429), (b'{}', 502), (b'invalid', 502)]:
                exchange.return_value = BytesIO(response)
                assert c.post("/api/v1/session/wechat", json={"code": "bad"}).status_code == status
    with patch.dict("os.environ", {"FYP_WECHAT_APP_ID": "", "FYP_WECHAT_APP_SECRET": ""}):
        assert c.post("/api/v1/session/wechat", json={"code": "abc"}).status_code == 503


def test_mimo_stream(client):
    def ask(headers, message):
        response = client.post("/api/v1/chat/stream", headers=headers, json={"message":message})
        assert response.status_code == 200
        return [json.loads(line) for line in response.text.splitlines()]

    with patch.object(main, "verify_code", return_value=("test", "private-identity")):
        session = ok(client.post("/api/v1/session/wechat", json={"code":"test"}), 201)
    headers = {"Authorization":"Bearer "+session["token"]}
    with patch.dict("os.environ", {"MIMO_API_KEY":"sk-test", "FYP_MIMO_ENABLED":"1"}), patch.object(mimo, "HTTPSConnection") as transport:
        assert ask(guest(client), "今晚吃什么")[0]["done"]["fallback"] == "guest"
        assert ask(headers, "帮我写代码")[0]["done"]["source"] == "rules"
        assert ask(headers, "鸡蛋过敏")[0]["done"]["recommendation"] is None
        transport.assert_not_called()
        response = transport.return_value.getresponse.return_value
        response.status = 200

        def events(*parts):
            for part in parts:
                yield b"data: " + json.dumps({"choices":[{"delta":{"content":part}}]}).encode()
            yield b'data: {"usage":{"prompt_tokens":100,"completion_tokens":30},"choices":[]}'
            yield b"data: [DONE]"

        response.__iter__.return_value = events('{"intent":','"tip"}\n先洗净', '再切片。')
        replies = ask(headers,"黄瓜怎么切？")
        assert [item["delta"] for item in replies[:-1]] == ["先洗净","再切片。"]
        assert replies[-1]["done"]["message"] == "先洗净再切片。"
        body = transport.return_value.request.call_args.args[2]
        assert b"private-identity" not in body and session["token"].encode() not in body
        with main.db() as conn:
            assert conn.execute("SELECT micro_yuan FROM mimo_usage").fetchone()["micro_yuan"] == 160
        response.__iter__.return_value = events('{"intent":"menu","people":3,"minutes":15,"ingredient":"鸡蛋"}')
        card = ask(headers,"咱仨想吃鸡蛋，只有一刻钟")[0]["done"]
        assert card["preferences"]["people"] == 3 and card["recommendation"]["minutes"] <= 15
        assert any(i["name"]=="鸡蛋" for r in card["recommendation"]["recipes"] for i in r["ingredients"])
        assert ok(client.get("/api/v1/state",headers=headers))["plans"] == []
        response.status = 429
        assert ask(headers,"今晚吃什么")[0]["done"]["fallback"] == "unavailable"
        with patch.object(mimo, "DAILY_CALLS", 3):
            assert ask(headers,"今晚吃什么")[0]["done"]["fallback"] == "limit"
        with patch.object(mimo, "MAX_COST", 1):
            assert ask(headers,"今晚吃什么")[0]["done"]["fallback"] == "limit"
        assert transport.call_count == 3


def test_generated_recipe_lifecycle(client):
    with patch.object(main, "verify_code", return_value=("app", "cook")):
        login = ok(client.post("/api/v1/session/wechat", json={"code":"test"}), 201)
    headers = {"Authorization":"Bearer " + login["token"]}
    other = guest(client)
    dish = "可乐鸡翅"
    draft = dict(name=dish, description="家常做法", time=25, kind="主菜", equipment="炒锅",
                 taste="家常", note="确认完全熟透", ingredients=[
                     dict(name="鸡翅", qty=400, unit="克", category="肉蛋"),
                     dict(name="可乐", qty=200, unit="毫升", category="调料")],
                 steps=[dict(text="煎鸡翅", seconds=0),dict(text="加可乐煮熟", seconds=900)])

    def ask():
        reply = client.post("/api/v1/chat/stream", headers=headers, json={"message":dish+"怎么做？"})
        return json.loads(reply.text.splitlines()[-1])["done"]

    classification = [json.dumps({"intent":"recipe", "dish":dish})]
    with patch.dict("os.environ", {"FYP_MIMO_ENABLED":"1","MIMO_API_KEY":"sk-test"}), patch.object(mimo,"stream") as stream:
        stream.side_effect = [classification, ["{}"], classification, [json.dumps(draft)]]
        assert "recipe_id" not in ask()
        answer = ask()
        rid = answer["recipe_id"]
        path = "/api/v1/recipes/"+rid
        assert "AI 生成" in answer["message"] and ask()["recipe_id"] == rid
        assert stream.call_count == 4
    assert client.get(path).status_code == client.get(path,headers=other).status_code == 404
    assert ok(client.get("/api/v1/recipes",headers=other,params={"q":dish})) == []
    assert ok(client.get(path,headers=headers,params={"people":4}))["ingredients"][0]["qty"] == 800
    assert confirm(client,other,ids=(rid,)).status_code == 422
    saved = ok(client.put("/api/v1/favorites",headers=headers,json={"recipe_id":rid,"saved":True}))
    assert rid in saved["favorites"] and not saved["plans"]
    plan = ok(confirm(client,headers,ids=(rid,)))
    assert plan["shopping"][0]["required"] == 400
    base = "/api/v1/plans/"+plan["id"]
    ok(client.put(base+"/cook",headers=headers,json={"recipe_index":0,"step":1}))
    ok(client.post(base+"/complete",headers=headers))
    with main.db(True) as conn:
        main.generated.publish(conn, rid)
    assert ok(client.get(path,headers=other))["status"] == "published"
    assert ask()["recipe_id"] == rid


def test_recipe_shares(client):
    def login(identity):
        with patch.object(main, "verify_code", return_value=("app", identity)):
            session = ok(client.post("/api/v1/session/wechat", json={"code":"test"}),201)
        return {"Authorization":"Bearer "+session["token"]}

    owner, other = login("writer"), login("friend")
    root = "/api/v1/my-recipes"
    def read(token):
        return client.post("/api/v1/shared-recipes/read", json={"token":token})

    draft = dict(name="葱油拌面", people=2, minutes=15, ingredients="面条 200克\n葱油 10毫升", steps="煮面\n拌匀")
    assert client.post(root, headers=guest(client), json=draft).status_code == 403
    saved = ok(client.post(root, headers=owner, json=draft))
    assert not saved["token"]
    assert ok(client.post(root, headers=owner, json=draft))["id"] == saved["id"]
    assert not ok(client.get(root,headers=other))
    path = root+"/"+saved["id"]
    assert client.get(path,headers=other).status_code == 404
    assert client.put(path+"/share", headers=other).status_code == 404
    token = ok(client.put(path+"/share",headers=owner))["token"]
    assert ok(client.put(path+"/share",headers=owner))["token"] == token
    assert ok(read(token)) == dict(draft, origin="manual")
    ok(client.delete(path+"/share",headers=other))
    assert read(token).status_code == 200
    ok(client.delete(path+"/share",headers=owner))
    assert read(token).status_code == 404
    new_token = ok(client.put(path+"/share",headers=owner))["token"]
    assert new_token != token
    ok(client.delete(path,headers=owner))
    assert read(new_token).status_code == 404
    copy = ok(client.post(root+"/from/tomato?people=4",headers=owner))
    assert copy["people"] == 4 and "鸡蛋  6个" in copy["ingredients"]
    token = ok(client.put(root+"/"+copy["id"]+"/share",headers=owner))["token"]
    ok(client.delete("/api/v1/session",headers=owner))
    assert read(token).status_code == 404


class ApiTests(unittest.TestCase):
    pass

# Each test owns a temporary isolated SQLite database.
def wrap(fn):
    def run(self):
        with tempfile.TemporaryDirectory() as td, patch.object(main,"DB",str(Path(td)/"test.sqlite3")), patch.object(main,"POSTGRES_DSN",""), TestClient(main.app) as c:
            fn(c)
    return run
for name, fn in list(globals().items()):
    if name.startswith("test_") and callable(fn):
        setattr(ApiTests,name,wrap(fn))
if __name__=="__main__":unittest.main(verbosity=2)
