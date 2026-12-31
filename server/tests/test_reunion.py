import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import main, reunion, wechat


class ReunionTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(main, "DB", str(Path(directory)/"test.sqlite3")))
        self.enterContext(patch.object(main, "POSTGRES_DSN", ""))
        self.enterContext(patch.object(main, "date", return_value="2026-12-31"))
        self.c = self.enterContext(TestClient(main.app, base_url="http://testserver/api/v1/"))
        self.h = self.guest()

    def guest(self):
        return {"Authorization": "Bearer " + self.c.post("session").json()["token"]}

    def menu(self, status=200, **data):
        response = self.c.post("reunion", headers=self.h, json=data)
        self.assertEqual(response.status_code, status, response.text[:300])
        return response.json()

    def test_region_and_size(self):
        for region in reunion.PROFILES:
            for people, size in [(2,4),(4,6),(6,8),(8,10),(10,12),(12,12)]:
                with self.subTest(region=region, people=people):
                    r=self.menu(region=region,people=people)
                    self.assertEqual(r["date"],"2027-02-05")
                    self.assertEqual(len(set(r["recipe_ids"])),size)
                    self.assertTrue(any(x["signature"] for x in r["recipes"]))
                    if region == "四川":
                        self.assertTrue(any(x["signature"] and x["course"]=="主菜" for x in r["recipes"]))
                    self.assertEqual(r["estimate"]["unknown"],0)
                    self.assertEqual({x["course"] for x in r["recipes"]} & {"汤羹","主食"},{"汤羹","主食"})
        self.assertEqual(self.c.get("state",headers=self.h).json()["plans"],[])
        self.assertIn("eve-lotus-soup",self.menu()["recipe_ids"])

    def test_public_album(self):
        for area in reunion.PROFILES:
            menu = self.menu(region=area,people=12)
            body = dict(region=area, people=12, ids=menu["recipe_ids"])
            post = lambda data: self.c.post("reunion-shares",headers=self.h,json=data)
            token = post(body).json()["token"]
            self.assertEqual(post(body).json()["token"], token)
            url = "reunion-shares/"+token
            public = self.c.get(url).json()
            self.assertEqual(set(public), {"region","people","recipes"})
            self.assertEqual([x["id"] for x in public["recipes"]],body["ids"])
            self.assertEqual(set(public["recipes"][0]),{"id","name","course","time","signature","photo","servings"})
        self.assertEqual(self.c.post("reunion-shares",json=body).status_code,401)
        self.assertEqual(self.c.get(url+"/code").status_code,401)
        self.assertEqual(self.c.get("reunion-shares/missing").status_code,404)
        for extra in (dict(ids=["private"]),dict(ids=body["ids"][:1]*2),dict(ids=[]),
                      dict(people=1),dict(photo="https://example.org")):
            self.assertEqual(post({**body,**extra}).status_code,422)
        self.assertEqual(self.c.get("state",headers=self.h).json()["plans"],[])

    def test_code_disabled_and_trial(self):
        import os
        with patch.dict(os.environ, {"FYP_REUNION_CODE_VERSION": ""}):
            self.assertEqual(wechat.reunion_code("0"*24), "")
        env = {"FYP_REUNION_CODE_VERSION":"trial", "FYP_WECHAT_APP_ID":"test-album",
               "FYP_WECHAT_APP_SECRET":"unit-test"}
        self.addCleanup(wechat._menu_code.cache_clear)
        with patch.dict(os.environ, env), patch.object(wechat, "_access", ("","",0)), \
             patch.object(wechat, "_post", side_effect=[b'{"access_token":"example","expires_in":7200}',
                                                        b'\xff\xd8sample', b'{"errcode":40013}']) as api:
            result = wechat.reunion_code("1"*24)
            self.assertTrue(result.startswith("data:image/jpeg;base64,"))
            self.assertEqual(api.call_args.args[1]["scene"],"1"*24)
            self.assertEqual(api.call_args.args[1]["page"],"packages/recipes/album/index")
            self.assertEqual(wechat.reunion_code("1"*24),result)
            self.assertEqual(wechat.reunion_code("2"*24),"")
            self.assertEqual(api.call_count,3)

    def test_restrictions_and_stale_menu(self):
        ids = self.menu()["recipe_ids"]
        self.assertEqual(self.c.post("reunion",json={}).status_code,401)
        for data in (dict(day="2026-12-30"),dict(day="2028-01-01"),dict(day="bad"),dict(people=13),
                     dict(people=0),dict(region="other"),dict(action="confirm",ids=ids+ids[:1]),
                     dict(action="confirm",ids=["missing"]),dict(action="confirm",ids=[])):
            self.menu(422,**data)
        prefs=dict(taste="不辣",excluded=["猪肉","海鲜"],devices=["炒锅"])
        self.c.put("preferences",headers=self.h,json=prefs).raise_for_status()
        self.menu(422,action="confirm",ids=ids)
        for r in self.menu(region="四川")["recipes"]:
            self.assertFalse(main.conflicts(r,prefs["excluded"]))
            self.assertEqual(r["equipment"],"炒锅")
            self.assertNotEqual(r["taste"],"辣")

    def test_change_and_replace(self):
        r=self.menu()
        ids=r["recipe_ids"]
        self.assertNotEqual(set(ids),set(self.menu(action="refresh",ids=ids)["recipe_ids"]))
        new=self.menu(action="swap",ids=ids,swap_id=ids[0])
        self.assertNotEqual(ids[0],new["recipe_ids"][0])
        self.assertEqual(ids[1:],new["recipe_ids"][1:])
        p=self.menu(action="confirm",ids=ids)
        self.assertEqual(self.menu(action="confirm",ids=ids)["id"],p["id"])
        self.c.post("plans/"+p["id"]+"/shopping",headers=self.h,json=dict(name="茶叶",unit="包",qty=1)).raise_for_status()
        self.menu(409,action="confirm",ids=new["recipe_ids"])
        changed=self.menu(action="confirm",ids=new["recipe_ids"],replace=True)
        self.assertEqual(p["id"],changed["id"])
        self.assertEqual(changed["shopping"][-1]["name"],"茶叶")
        self.assertEqual(len(self.c.get("state",headers=self.h).json()["plans"]),1)

    def test_full_table_and_daily_are_separate(self):
        self.c.post("plans",headers=self.h,json=dict(meal="晚餐",recipe_ids=["tomato"])).raise_for_status()
        day=main.date()
        r=self.menu(people=12,day=day)
        data=dict(people=12,day=day,action="confirm",ids=r["recipe_ids"])
        p=self.menu(**data)
        self.assertEqual(p["estimate"]["cost"],r["estimate"]["cost"])
        self.assertEqual(p["recipes"],r["recipes"])
        self.assertTrue(all(x["servings"]<=6 for x in p["recipes"]))
        for i in p["shopping"]:
            expected=sum(j["qty"] for x in p["recipes"] for j in x["ingredients"] if (j["name"],j["unit"])==(i["name"],i["unit"]))
            self.assertAlmostEqual(i["required"],expected,places=2)
        state=self.c.get("state",headers=self.h).json()
        self.assertEqual({x["meal"] for x in state["plans"]},{"晚餐","年夜饭"})
        self.assertEqual(state["preferences"]["people"],2)
        path="plans/"+p["id"]
        pos=dict(recipe_index=11,step=len(p["recipes"][-1]["steps"])-1)
        self.assertEqual(self.c.put(path+"/cook",headers=self.guest(),json=pos).status_code,404)
        self.c.put(path+"/cook",headers=self.h,json=pos).raise_for_status()
        self.assertEqual(self.c.post(path+"/complete",headers=self.h).json()["status"],"已完成")
        self.menu(409,action="confirm",ids=self.menu()["recipe_ids"],replace=True,day=day)

    def test_specials(self):
        self.assertEqual(main.find_dish(None, "莲藕排骨汤")["id"], "eve-lotus-soup")
        for r in reunion.SPECIALS:
            result=self.c.get("recipes/"+r["id"],params={"people":4}).json()
            self.assertGreater(len(result["steps"]),1)
            self.assertEqual(main.estimate(main.aggregate([r],4,[]))["unknown"],0)
            self.c.put("favorites",headers=self.h,json=dict(saved=True,recipe_id=r["id"])).raise_for_status()
        self.assertEqual(len(self.c.get("state",headers=self.h).json()["favorites"]),len(reunion.SPECIALS))
