"""Single-operator recipe desk. Run with python -m server.admin."""
import base64
import hashlib
import io
import json
import os
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from .app.generated import Draft, Ingredient
from .app.catalog import canonical

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "server/data"
BOOK = DATA / "recipes.json"
MEDIA = DATA / "photos"
QUEUE = Path(os.getenv("FYP_REVIEW_DB", Path.home() / "Documents/ChatGPT/今天吃啥呀APP/mimo-review-1000/review.sqlite3"))
URL = "http://127.0.0.1:8010"
lock = threading.Lock()
app = FastAPI(openapi_url=None)


@app.middleware("http")
async def local(request: Request, call_next):
    if (request.headers.get("host") != "127.0.0.1:8010"
            or request.client.host != "127.0.0.1"
            or request.headers.get("origin", URL) != URL
            or request.headers.get("sec-fetch-site", "none") not in ("none", "same-origin")
            or (request.method != "GET" and request.headers.get("x-recipe-desk") != "1")):
        return PlainTextResponse("仅允许本机管理", 403)
    if int(request.headers.get("content-length", "0")) > 15_000_000:
        return PlainTextResponse("图片过大", 413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'"
    return response


class Item(Ingredient):
    scalable: bool


class Recipe(Draft):
    ingredients: list[Item] = Field(min_length=1, max_length=16)
    meals: list[Literal["早餐", "午餐", "晚餐"]] = Field(min_length=1, max_length=3)
    note: str = Field(default="", max_length=140)


class Action(BaseModel):
    revision: str
    action: Literal["save", "publish", "reject", "restore"]
    recipe: Recipe | None = None
    image: str = ""
    remove: bool = False
    reason: str = Field(default="", max_length=300)


def photo(data):
    try:
        raw = base64.b64decode(data, validate=True)
        if len(raw) > 10*1024*1024:
            raise ValueError
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as im:
            if im.width * im.height > 25_000_000 or getattr(im, "is_animated", False):
                raise ValueError
            im.thumbnail((1280, 1280))
            clean = ImageOps.exif_transpose(im).convert("RGB")
            out = io.BytesIO()
            clean.save(out, "JPEG", quality=86, optimize=True)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "请上传有效的 JPG、PNG 或 WebP 静态图片，最多 10 MB、2500 万像素")
    key = "upload-" + hashlib.sha256(out.getvalue()).hexdigest()
    MEDIA.mkdir(exist_ok=True)
    target = MEDIA / (key + ".jpg")
    if not target.exists():
        atomic(target, out.getvalue())
    return key


def atomic(path, data):
    temp = path.with_name(uuid.uuid4().hex + ".tmp")
    temp.write_bytes(data)
    temp.replace(path)


def read_all():
    # Copy only the outstanding model drafts once. Keep the original import intact.
    db = DATA / "desk.sqlite3"
    if not db.exists():
        if not QUEUE.is_file():
            raise HTTPException(503, "找不到审核库，请配置 FYP_REVIEW_DB")
        with closing(sqlite3.connect(QUEUE.resolve().as_uri()+"?mode=ro", uri=True)) as src:
            rows = src.execute("SELECT id,batch,body FROM drafts WHERE review='待复核'").fetchall()
        temp = db.with_suffix(".init-"+uuid.uuid4().hex)
        with closing(sqlite3.connect(temp)) as c, c:
            c.execute("CREATE TABLE queue(id TEXT PRIMARY KEY,batch TEXT,body TEXT,state TEXT DEFAULT '待审核',reason TEXT DEFAULT '')")
            c.executemany("INSERT INTO queue(id,batch,body) VALUES(?,?,?)", rows)
        temp.replace(db)
    raw = BOOK.read_bytes()
    records = {}
    for r in json.loads(raw):
        records[r["id"]] = dict(recipe=r, state="已入库", batch="", reason="")
    with closing(sqlite3.connect(db)) as c:
        for key, batch, body, state, reason in c.execute("SELECT * FROM queue ORDER BY id"):
            # A publication is committed by the atomic catalog replacement.
            if "review-"+key not in records:
                records[key] = dict(recipe=json.loads(body), state=state, batch=batch, reason=reason)
    for item in records.values():
        item["revision"] = hashlib.sha256(json.dumps(item).encode()).hexdigest()
    return raw, records


@app.get("/items")
def items():
    with lock:
        return read_all()[1]


@app.post("/items/{key}")
def update(key: str, change: Action):
    with lock:
        raw, records = read_all()
        entry = records.get(key)
        if not entry or entry["revision"] != change.revision:
            raise HTTPException(409, "记录已变更，请刷新后重试")
        live = entry["state"] == "已入库"
        action = change.action
        if live and action != "save":
            raise HTTPException(409, "已入库菜谱只能更新")
        r = entry["recipe"]
        if action in ("save", "publish"):
            if not change.recipe:
                raise HTTPException(422, "请填写菜谱")
            r.update(change.recipe.model_dump())
            names = [canonical(i["name"]) for i in r["ingredients"]]
            if len(set(names)) != len(names) or sum(s["seconds"] for s in r["steps"]) > 60*r["time"]:
                raise HTTPException(422, "食材重复或步骤计时超过总时间")
            if live or action == "publish":
                if any(k != key and a["state"] == "已入库" and
                       a["recipe"]["name"].strip() == r["name"] for k,a in records.items()):
                    raise HTTPException(409, "已存在同名菜谱，请检查后再入库")
                if any(n in ("熟制主料", "蔬菜", "主料", "适量") for n in names):
                    raise HTTPException(422, "请把占位食材改为实际名称")
            if change.image:
                r["photo"] = photo(change.image)
            elif change.remove:
                r["photo"] = ""
        if not live and action != "publish":
            state = "已退回" if action == "reject" else "待审核"
            with closing(sqlite3.connect(DATA/"desk.sqlite3")) as c, c:
                c.execute("UPDATE queue SET body=?,state=?,reason=? WHERE id=?",
                          (json.dumps(r, ensure_ascii=False), state, change.reason, key))
            return {"id":key}
        book = json.loads(raw)
        if live:
            r["version"] += 1
            book = [r if x["id"] == key else x for x in book]
        else:
            r.update(id="review-"+key, status="dev-approved", ai_generated=True, version=1, servings=2)
            r.pop("source", None)
            r.pop("image", None)
            if not r["note"]:
                r["note"] = "请按实际食材和锅具调整火候。"
            book.append(r)
        backups = DATA/"backups"
        backups.mkdir(exist_ok=True)
        atomic(backups/(hashlib.sha256(raw).hexdigest()+".json"), raw)
        if BOOK.read_bytes() != raw:
            raise HTTPException(409, "菜谱库已更新，请刷新")
        atomic(BOOK, (json.dumps(book, ensure_ascii=False, indent=2)+"\n").encode())
        return {"id":r["id"]}


@app.get("/")
def index():
    return FileResponse(ROOT/"server/desk/index.html")


app.mount("/desk", StaticFiles(directory=ROOT/"server/desk"))
app.mount("/static", StaticFiles(directory=ROOT/"client/static"))

@app.get("/photos/{filename}")
def preview(filename: str):
    if not re.fullmatch(r"upload-[0-9a-f]{64}\.jpg", filename) or not (MEDIA/filename).is_file():
        raise HTTPException(404, "图片不存在")
    return FileResponse(MEDIA/filename)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8010, proxy_headers=False)
