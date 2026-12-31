"""Structured development recipes for local review and testing."""
import json
from pathlib import Path

BOOK = Path(__file__).resolve().parents[1] / "data" / "recipes.json"
_stamp = BOOK.stat().st_mtime_ns
RECIPES = json.loads(BOOK.read_text(encoding="utf-8"))
BY_ID = {recipe["id"]: recipe for recipe in RECIPES}
if len(BY_ID) != len(RECIPES):
    raise ValueError("Duplicate recipe ID in the catalog")

def refresh_catalog():
    global _stamp
    stamp = BOOK.stat().st_mtime_ns
    if stamp != _stamp:
        recipes = json.loads(BOOK.read_bytes())
        lookup = {r["id"]: r for r in recipes}
        if len(lookup) != len(recipes) or not BY_ID.keys() <= lookup.keys():
            return
        BY_ID.update(lookup)
        RECIPES[:] = recipes
        _stamp = stamp

ALIASES={"西红柿":"番茄","蕃茄":"番茄","蛋":"鸡蛋","青菜":"小白菜","面":"面条","豆腐干":"豆腐","生姜":"姜"}
SOY = ("豆腐", "生抽", "老抽", "豆瓣酱")
WHEAT = ("面条", "面粉", "燕麦片", "生抽", "老抽", "豆瓣酱", "饺子皮")
EXCLUSION_GROUPS = {
    "大豆": SOY, "豆类": SOY, "豆制品": SOY, "大豆制品": SOY,
    "小麦": WHEAT, "麸质": WHEAT,
    "猪肉": ("猪瘦肉", "五花肉", "猪里脊肉", "猪排骨"), "鱼": ("鲈鱼", "鱼丸"), "虾": ("虾仁","鲜虾"),
    "海鲜": ("鲈鱼", "虾仁", "鱼丸","鲜虾"), "水产": ("鲈鱼", "虾仁", "鱼丸","鲜虾"),
    "奶制品": ("牛奶",), "乳制品": ("牛奶",),
    "鸡肉": ("鸡胸肉", "鸡腿肉", "鸡汤"),
}
def canonical(name):return ALIASES.get(name.strip(),name.strip())
def conflicts(r,excluded):
    # broad categories for known allergens; unknown entry conservatively substring-match
    names=[i["name"] for i in r["ingredients"]]
    return any(any(x in n or n in x for x in (*EXCLUSION_GROUPS.get(e, ()), canonical(e)) for n in names) for e in excluded if e.strip())
def scaled(r,people):
    return [dict(i,qty=round(i["qty"]*people/r["servings"],2) if i["scalable"] else i["qty"]) for i in r["ingredients"]]
