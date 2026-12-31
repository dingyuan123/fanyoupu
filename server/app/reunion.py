"""Seasonal menus are built from a separate set of regional dishes and the public catalog."""
import json
from datetime import date, timedelta
from pathlib import Path
from random import SystemRandom
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .catalog import BY_ID
from .daily import allowed, group
from .kitchen import portion

EVE = date(2027, 2, 5)
SPECIALS = json.loads((Path(__file__).resolve().parents[1] / "data/reunion.json").read_text(encoding="utf8"))
# Signature dishes lead the menu. Ordinary family sides can fill the remaining places.
PROFILES = {
    "湖北": ("莲藕排骨汤", "珍珠圆子", "粉蒸鱼块"),
    "四川": ("蒜泥白肉", "藤椒鸡片", "回锅肉", "麻婆豆腐", "鱼香肉丝", "水煮肉片"),
    "粤式": ("白灼鲜虾", "豉油鸡腿", "姜葱清蒸鲈鱼", "香菇滑鸡"),
    "江南": ("油爆虾", "桂花糯米藕", "红烧肉", "虾仁炒黄瓜"),
    "北方": ("白菜猪肉水饺", "四喜丸子", "东北大拉皮", "土豆炒牛肉"),
}
RNG = SystemRandom()
MAX_DISHES = 12


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["preview", "refresh", "swap", "confirm"] = "preview"
    region: str = "湖北"
    people: int = Field(default=6, ge=1, le=12)
    day: str = ""
    ids: list[str] = Field(default_factory=list, max_length=MAX_DISHES)
    swap_id: str = ""
    replace: bool = False


class Share(BaseModel):
    model_config = ConfigDict(extra="forbid")
    people: int = Field(ge=1, le=12)
    region: str = Field(max_length=8)
    ids: list[str] = Field(min_length=1, max_length=MAX_DISHES)

    def public_menu(self):
        # Resolve only catalog IDs, never owner-scoped recipes or arbitrary image URLs.
        if self.region not in PROFILES or len(set(self.ids)) != len(self.ids):
            raise HTTPException(422, "请重新选择年夜饭菜单")
        local = {r["id"]: r for r in SPECIALS if r["region"] == self.region}
        slots = place_settings(self.people)
        dishes = []
        for key in self.ids:
            r = local.get(key) or BY_ID.get(key)
            if not r or (key not in local and "晚餐" not in r["meals"]) or course(r) not in slots:
                raise HTTPException(422, "这桌菜单已变化，请重新配餐")
            slots.remove(course(r))
            item = plate(r, self.people, self.region)
            dishes.append({k: item[k] for k in ("id", "name", "course", "signature", "servings", "time", "photo")})
        return dict(region=self.region, people=self.people, recipes=dishes)


def last_date(today):
    return date.fromisoformat(today) + timedelta(days=365)


def dinner_date(value, today):
    start = date.fromisoformat(today)
    try:
        day = date.fromisoformat(value) if value else max(start, EVE)
    except ValueError:
        raise HTTPException(422, "聚餐日期格式有误")
    if not start <= day <= last_date(today):
        raise HTTPException(422, "请选择今天起一年内的聚餐日期")
    return day.isoformat()


def course(recipe):
    name = recipe["name"]
    if name.startswith("凉拌") or name in ("东北大拉皮", "蒜泥白肉", "藤椒鸡片", "桂花糯米藕"):
        return "凉菜"
    return recipe["kind"]


def place_settings(people):
    # Two more dishes for each pair of diners, capped at twelve including soup and staple.
    pairs = min(5, (people + 1) // 2)
    cold = 0 if pairs == 1 else 1 if pairs < 4 else 2
    return ["凉菜"] * cold + ["主菜"] * pairs + ["配菜"] * (pairs-cold) + ["汤羹", "主食"]


def candidates(region, prefs):
    if region not in PROFILES:
        raise HTTPException(422, "请选择年夜饭风味")
    prefs.minutes = 720  # a banquet has its own schedule, independent of a weekday time limit
    skip = {"清甜番薯糖水", "鸡蛋布丁", "咖喱鱼蛋", "青菜汤面"}
    if region != "北方":
        skip.add("东北大拉皮")
    if region != "四川":
        skip.update(("回锅肉", "麻婆豆腐", "水煮肉片", "鱼香肉丝"))
    common = [r for r in BY_ID.values() if "晚餐" in r["meals"] and r["name"] not in skip]
    own = [r for r in SPECIALS if r["region"] == region]
    return {r["id"]: r for r in own + common if allowed(r, prefs)}


def choose(b, prefs, disliked):
    pool = candidates(b.region, prefs)
    signature = PROFILES[b.region]
    selected = []
    slots = place_settings(b.people)
    if b.action in ("confirm", "swap"):
        if not b.ids or len(set(b.ids)) != len(b.ids) or any(k not in pool for k in b.ids):
            raise HTTPException(422, "请重新配餐，菜谱、口味、厨具或忌口已变化")
        selected = [pool[k] for k in b.ids]
        if any(sum(course(r) == kind for r in selected) > slots.count(kind) for kind in set(map(course, selected))):
            raise HTTPException(422, "菜品数量与用餐人数不符，请重新配餐")
        if b.action == "swap" and b.swap_id not in b.ids:
            raise HTTPException(422, "请选择要更换的菜")
    def pick(kind):
        used = {r["id"] for r in selected}
        groups = {group(r) for r in selected}
        ingredients = {i["name"] for dish in selected for i in dish["ingredients"] if i["category"]!="调料"}
        spicy = sum(dish["taste"]=="辣" for dish in selected)
        def score(r):
            name = r["name"]
            local = name in signature
            priority = 90 - 5 * signature.index(name) if local else 0
            # Leave room for a Sichuan hot dish after the first spicy starter.
            if kind == "凉菜" and spicy and r["taste"] == "辣":
                priority -= 120
            if kind == "主菜" and local and not any(
                course(dish) == "主菜" and dish["name"] in signature for dish in selected
            ):
                priority += 35
            if name == "米饭":
                priority += 18
            if name == "姜葱清蒸鲈鱼" and not any("鱼" in x["name"] for x in selected):
                priority += 32
            shared = any(i["name"] in ingredients for i in r["ingredients"])
            if "豆腐" in name and any("豆腐" in dish["name"] for dish in selected):
                priority -= 50
            repeated = r["id"] in b.ids
            return (priority + RNG.uniform(0, 14) - 38 * (group(r) in groups) - 18 * shared
                    - 85 * (spicy >= 2 and r["taste"] == "辣")
                    - 120 * (r["id"] in disliked) - (60 if local else 105) * repeated)
        return max((r for k, r in pool.items() if k not in used and course(r) == kind),
                   key=score, default=None)

    if b.action == "swap":
        index = b.ids.index(b.swap_id)
        replacement = pick(course(selected[index]))
        if not replacement:
            raise HTTPException(409, "这类菜暂时没有合适的替换，已保留原菜")
        selected[index] = replacement
    elif b.action in ("preview", "refresh"):
        for kind in slots:
            dish = pick(kind)
            if dish:
                selected.append(dish)
        if b.action == "refresh" and {r["id"] for r in selected} == set(b.ids):
            raise HTTPException(409, "没有其他合适的搭配，已保留原菜单")
    return selected


def plate(r, people, region):
    # Each plate is shared. Soup and staples allow roughly half a standard serving per guest.
    portions = (people+1)//2 if r["kind"] in ("主食", "汤羹") else 2 if people <= 8 else 4
    if people == 1:
        portions = 1
    return dict(portion(r, portions), course=course(r), signature=r["name"] in PROFILES[region])


def describe(recipes, region, people):
    missing = len(place_settings(people)) - len(recipes)
    notes = []
    if not any(r["signature"] for r in recipes):
        notes.append("本桌暂未搭配到所选风味的招牌菜。")
    if missing:
        notes.append(f"受口味、忌口或厨具限制，少配了 {missing} 道。")
    return "".join(notes)
