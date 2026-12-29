import base64
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from server import admin


class DeskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        book = root/"recipes.json"
        sample = json.loads(admin.BOOK.read_bytes())[0]
        book.write_text(json.dumps([sample]), encoding="utf8")
        self.sample = sample
        queue = root/"source.sqlite3"
        with closing(sqlite3.connect(queue)) as c, c:
            c.execute("CREATE TABLE drafts(id,batch,body,review)")
            c.execute("INSERT INTO drafts VALUES('model-test','batch',?,'待复核')",
                      (json.dumps(dict(sample, name="测试小炒", id="model-test")),))
        patched = patch.multiple(admin, BOOK=book, DATA=root, MEDIA=root/"photos", QUEUE=queue)
        patched.start()
        self.addCleanup(patched.stop)
        self.client = TestClient(admin.app, base_url=admin.URL, client=("127.0.0.1", 1234))
        self.headers = {"X-Recipe-Desk":"1"}

    def test_access(self):
        self.assertEqual(self.client.get("/items",headers={"Host":"example.com"}).status_code,403)
        self.assertEqual(self.client.post("/items/model-test").status_code,403)
        self.assertEqual(self.client.get("/items",headers={"Origin":"https://example.com"}).status_code,403)

    def test_review(self):
        def item():
            return self.client.get("/items").json()["model-test"]
        def post(payload):
            return self.client.post("/items/model-test", json=payload, headers=self.headers)
        change = dict(revision=item()["revision"], action="reject", reason="调整用量")
        self.assertEqual(post(change).status_code,200)
        self.assertEqual(item()["state"],"已退回")
        self.assertEqual(post(change).status_code,409)
        self.assertEqual(post(dict(revision=item()["revision"],action="restore")).status_code,200)
        recipe = {k:v for k,v in self.sample.items() if k in admin.Recipe.model_fields}
        payload = dict(revision=item()["revision"], action="publish", recipe=recipe)
        self.assertEqual(post(payload).status_code,409)
        recipe["name"]="新的小炒"
        self.assertEqual(post(dict(payload,image="b29wcw==")).status_code,422)
        buf = io.BytesIO()
        Image.new("RGB",(1600,1000)).save(buf,format="JPEG")
        payload.update(image=base64.b64encode(buf.getvalue()).decode(),action="save")
        self.assertEqual(post(payload).status_code,200)
        self.assertEqual(len(json.loads(admin.BOOK.read_bytes())),1)
        result=post(dict(revision=item()["revision"],action="publish",recipe=recipe))
        self.assertEqual(result.status_code,200)
        self.assertEqual(post(payload).status_code,409)
        items = self.client.get("/items").json()
        self.assertNotIn("model-test",items)
        added = items[result.json()["id"]]
        self.assertEqual(added["state"],"已入库")
        with Image.open(admin.MEDIA/(added["recipe"]["photo"]+".jpg")) as im:
            self.assertEqual(im.size,(1280,800))
        recipe["name"]="改名小炒"
        update=dict(revision=added["revision"],action="save",recipe=recipe,remove=True)
        self.assertEqual(self.client.post("/items/review-model-test",json=update,headers=self.headers).status_code,200)
        saved=json.loads(admin.BOOK.read_bytes())[-1]
        self.assertEqual((saved["name"],saved["version"],saved["photo"]),("改名小炒",2,""))
        self.assertEqual(len(list((admin.DATA/"backups").glob("*.json"))),2)
