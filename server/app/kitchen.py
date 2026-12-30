"""Reference prices in yuan. Never treat a missing price as a free ingredient."""
import json
import math
import re
from pathlib import Path

PRICES = json.loads((Path(__file__).resolve().parents[1]/"data/prices.json").read_text(encoding="utf8"))
SPOON = {"盐":6, "白糖":4, "糖":4, "淀粉":3, "咖喱粉":2, "花椒粉":2,
         "芝麻酱":5, "郫县豆瓣酱":6, "蚝油":6}
ALIASES = {"食用油":"油", "大蒜":"蒜", "小葱":"葱", "郫县豆瓣酱":"豆瓣酱", "白糖":"糖"}
DRY = {"大米","小米","面条","面粉","燕麦片","快熟燕麦片","即食拉皮","水发木耳","牛奶","椰浆","无盐鸡汤"}
FRESH = ("肉","鸡","鱼","虾","鸭","牛腩","排骨","羊","蟹","蚝肉")
FREE = {"水","凉开水","温水"}

def amount(i):
    n,q,u=i["name"],i["qty"],i["unit"]
    exact=f"{q:g}{u}"
    grams = SPOON.get(n) if u=="克" else None
    if u=="毫升" and n not in FREE and q<=60:
        grams=5
    if grams:
        x=q/grams
        if x<0.125:
            return "少许（"+exact+"）"
        unit="小勺"
        if x>=3 and abs(x/3-round(x/3*2)/2)<0.01:
            x/=3
            unit="汤勺"
        choices=[(0,""),(1/6,"1/6"),(.25,"1/4"),(1/3,"1/3"),(.5,"半"),(2/3,"2/3"),(.75,"3/4"),(1,"1")]
        whole=int(x)
        frac,label=min(choices,key=lambda pair:abs(x-whole-pair[0]))
        if frac==1:
            whole+=1
            label=""
        value=(str(whole) if whole else "")+("又" if whole and label and label!="半" else "")+label
        if whole and label=="半":
            value=f"{whole}.5"
        return f"约{value}{unit}（{exact}）"
    if n in ("姜","蒜","大蒜","葱","小葱") and u=="克":
        size,unit=(2,"片") if n=="姜" else (4,"瓣") if "蒜" in n else (10,"根")
        if q>=size/2:
            return f"约{max(.5,round(q/size*2)/2):g}{unit}（{exact}）"
    return exact

def portion(r, people):
    from .catalog import scaled
    ingredients=scaled(r, people)
    steps=[dict(s) for s in r["steps"]]
    hints=[[] for s in steps]
    for i in ingredients:
        i["amount"]=amount(i)
        n=i["name"]
        if n in FREE or (i["category"]!="调料" and n not in ("姜","蒜","葱","小葱","大蒜")):
            continue
        alias=ALIASES.get(n,n)
        if n=="无盐鸡汤":
            alias="鸡汤"
        targets=[j for j,s in enumerate(steps) if alias in s["text"]]
        if n=="食用油":
            targets=[j for j,s in enumerate(steps) if "油" in re.sub("酱油|蚝油|香油|芝麻油|油菜|油麦菜|红油|猪油","",s["text"])]
        if r["name"]=="蒜香西兰花" and n=="食用油" and len(steps)==3:
            targets=[2]
        if n=="盐" and not targets:
            targets=[j for j,s in enumerate(steps) if "调味" in s["text"]]
        if not targets:
            targets=[0 if n=="盐" and r["name"]=="葱花蒸蛋" else min(1,len(steps)-1) if n=="食用油" else len(steps)-1]
        split=len(targets)==2 and (n=="食用油" and "余油" in steps[targets[1]]["text"] or "一半" in steps[targets[0]]["text"] and "剩余" in steps[targets[1]]["text"])
        if split:
            for j in targets:
                hints[j].append(n+" "+amount(dict(i,qty=i["qty"]/2)))
        else:
            hints[targets[0]].append(n+" "+i["amount"])
    for j,s in enumerate(steps):
        s["seasoning"]=" · ".join(hints[j])
        if "加50毫升水" in s["text"]:
            water=next((i for i in ingredients if i["name"]=="水"),None)
            if water:
                s["text"]=s["text"].replace("加50毫升水",f"加{water['qty']:g}毫升水")
        if hints[j] and "盐 " in s["seasoning"]:
            s["text"]=s["text"].replace("少量盐","盐").replace("加部分油","加一半油")
            if "调味" in s["text"] and "盐" not in s["text"]:
                s["text"]=s["text"].replace("调味","加盐调味")
    return dict(r,ingredients=ingredients,steps=steps,servings=people)

def quote(name,unit,qty):
    if name in FREE or qty==0:
        return 0
    p=PRICES.get(name,{}).get(unit)
    if p is None or qty is None:
        return None
    return round(qty*p[1]/p[0],2)

def channel(i):
    n=i["name"]
    if n in DRY or i.get("category")=="调料":
        return "超市干货调味区"
    if i.get("category") in ("肉蛋","水产") or any(k in n for k in FRESH):
        return "生鲜肉蛋水产区"
    return "菜市场蔬果区" if i.get("category")=="蔬果" else "综合超市"

def estimate(items,preview=False):
    total=buy=missing=0
    for i in items:
        n,u=i["name"],i["unit"]
        qty=i["qty"]
        if preview and not i.get("manual"):
            qty=max(0,i["required"]-(i.get("suggested_have") or 0))
        cost=quote(n,u,i.get("required"))
        spend=quote(n,u,math.ceil(qty) if qty and u in ("个","包","份") else qty)
        total+=cost or 0
        buy+=spend or 0
        missing+=int(cost is None or spend is None)
        i["guide"]=channel(i)+(" · 暂无参考价" if spend is None else f" · 约 ¥{spend:.2f}")
    suffix=f"（{missing} 项未计价）" if missing else ""
    return dict(cost=round(total,2),purchase=round(buy,2),unknown=missing,
                summary=f"食材约 ¥{total:.1f} · 预计采购 ¥{buy:.1f}"+suffix)

def priced_plan(p):
    p["estimate"]=estimate(p["shopping"])
    return p
