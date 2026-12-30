"""Per-account daily menus. Keep the last five suggestions, never relax exclusions."""
from datetime import datetime, timedelta, date
from random import SystemRandom
from zoneinfo import ZoneInfo

from .catalog import canonical, conflicts, scaled
from .kitchen import quote

RNG = SystemRandom()
DEFAULTS = dict(limit=0, dishes=0, soup="偶尔", staple=False, budget=0, skill="新手")
PROTEINS = ("牛肉","牛腩","猪","五花肉","鸡腿","鸡胸","鸡柳","鱼","虾","鸡蛋","豆腐","排骨","鸭")

def slot(now=None):
    now=now or datetime.now(ZoneInfo("Asia/Shanghai"))
    minute=now.hour*60+now.minute
    day=now.date()
    if minute>=1230:
        day+=timedelta(days=1)
    meal="早餐" if minute<570 or minute>=1230 else "午餐" if minute<870 else "晚餐"
    return day.isoformat(),meal

def group(r):
    names=" ".join(i["name"] for i in r["ingredients"][:3])
    for p in PROTEINS:
        if p in names:
            return {"五花肉":"猪","鸡腿":"鸡","鸡胸":"鸡","鸡柳":"鸡","牛腩":"牛肉"}.get(p,p)
    return r["ingredients"][0]["name"]

def similar(r):
    return (group(r),r["kind"],r["equipment"])

def role(r):
    if r["kind"] in ["主食","汤羹"]:
        return r["kind"]
    return "荤" if any(i["category"] in ["肉蛋","水产"] for i in r["ingredients"]) else "素"

def allowed(r,b):
    return (not (b.taste=="不辣" and r["taste"]=="辣")
            and (b.taste!="清淡" or r["taste"]=="清淡")
            and r["equipment"] in b.devices and r["time"]<=b.minutes
            and not conflicts(r,b.excluded+(["辣椒","青椒","剁椒","泡椒","红油"] if b.taste=="不辣" else [])))

def targets(b,f,day):
    if b.meal=="早餐":
        return ["主食"] if b.people<=2 else ["主食","素"]
    count=f["dishes"] or [1,2,3,3,4,4][b.people-1]
    roles=["荤","素","荤","素"][:count]
    if f["soup"]=="需要" or (f["soup"]=="偶尔" and b.people>1 and (date.fromisoformat(day).toordinal()+int(b.meal=="午餐"))%3==0):
        roles.append("汤羹")
    if f["staple"]:
        roles.append("主食")
    return roles

def choose(catalog,b,s,day,*,locked=(),avoid=(),history=(),single=None,ingredient=None,excluded=()):
    f={**DEFAULTS,**s.get("family",{})}
    options={r["id"]:r for r in catalog if b.meal in r["meals"] and r["id"] not in excluded and allowed(r,b)}
    if not ingredient:
        options={k:r for k,r in options.items() if k in locked or not r["name"].endswith(("布丁","糖水","奶茶","冰淇淋","蛋糕"))}
    if any(k not in options for k in locked):
        return []
    kept=[options[k] for k in locked]
    want=targets(b,f,day)
    for r in kept:
        if role(r) in want:
            want.remove(role(r))
        elif want:
            want.pop(0)
    if single:
        want=[role(single)]
    pantry={(i["name"],i["unit"]):i["qty"] or 0 for i in s["pantry"]}
    hot,related={},{}
    for plan in s["plans"]:
        if plan["status"]!="已完成":
            continue
        age=(date.fromisoformat(day)-date.fromisoformat(plan.get("completed_on",plan["date"]))).days
        if not 0<=age<=7:
            continue
        for r in plan["recipes"]:
            if r["name"]=="米饭":
                continue
            hot[r["id"]]=max(hot.get(r["id"],0),1000 if age<3 else 32 if age==3 else 6)
            related[similar(r)]=max(related.get(similar(r),0),18 if age<3 else 2)
    recent={k:30+8*j for j,ids in enumerate(history) for k in ids}
    costs,scores,roles,groups,contains={},{},{},{},set()
    main_foods={}
    for k,r in options.items():
        items=scaled(r,b.people)
        main_foods[k]={canonical(i["name"]) for i in items if i["category"]!="调料" and i["name"] not in ("水","姜","葱","蒜","小葱","大蒜")}
        prices=[quote(i["name"],i["unit"],i["qty"]) for i in items]
        costs[k]=sum(x or 0 for x in prices)
        if ingredient and any(canonical(ingredient) in i["name"] for i in items):
            contains.add(k)
        stock=sum(min(1,pantry.get((i["name"],i["unit"]),0)/i["qty"]) for i in items if i["qty"] and i["category"]!="调料")
        roles[k],groups[k]=role(r),group(r)
        scores[k]=(RNG.uniform(0,10)+min(stock,3)*3+3*(k in s["favorites"])
                   -50*(k in s["disliked"])-hot.get(k,0)-related.get(similar(r),0)
                   -recent.get(k,0)-160*(k in avoid)-15*(f["skill"]=="新手" and len(r["steps"])>5)
                   -35*(bool(f["budget"]) and None in prices))
    # Keep a bounded set of alternatives so a long first dish cannot crowd out a full meal.
    base=tuple(locked)
    beam=[(0,base,sum(options[k]["time"] for k in base),sum(costs[k] for k in base))]
    has_sides=any(v in ("荤","素") for v in roles.values())
    for idx,target in enumerate(want):
        candidates={}
        for score,ids,minutes,cost in beam:
            for k,r in options.items():
                if k in ids or minutes+r["time"]>b.minutes or (single and k==single["id"]):
                    continue
                if ingredient and idx==0 and k not in contains:
                    continue
                if roles[k]=="汤羹" and (f["soup"]=="不要" or target!="汤羹" and has_sides) and not ingredient:
                    continue
                if r["name"]=="米饭" and target!="主食" and not ingredient:
                    continue
                if target!="主食" and roles[k]=="主食" and has_sides and len(want)>1 and not ingredient:
                    continue
                extra=0 if not f["budget"] else max(0,cost+costs[k]-f["budget"])
                penalty=22*sum(groups[k]==groups[x] for x in ids)+14*sum(roles[k]==roles[x] and target!=roles[k] for x in ids)
                penalty+=16*sum(bool(main_foods[k]&main_foods[x]) for x in ids)
                bonus=350 if target in ("汤羹","主食") else 25
                points=score+scores[k]+bonus*(roles[k]==target)-penalty-min(90,extra*6)-50*(extra>0)
                new=ids+(k,)
                signature=frozenset(new)
                if signature not in candidates or points>candidates[signature][0]:
                    candidates[signature]=(points,new,minutes+r["time"],cost+costs[k])
        if not candidates:
            break
        ranked=sorted(candidates.values(),reverse=True)
        beam=ranked[:32]+sorted(ranked,key=lambda x:x[2])[:4]
    ids=max(beam)[1]
    if ingredient and not contains.intersection(ids):
        return []
    if single and len(ids)==len(locked):
        return []
    return [options[k] for k in ids]
