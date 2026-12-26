"""Original development seed content; human review before public release."""
def ingredient(name,qty,unit,category,scalable=True):
    return dict(name=name,qty=qty,unit=unit,category=category,scalable=scalable)
def recipe(id,name,time,desc,photo,kind,items,steps,equipment="炒锅",taste="清淡"):
    return dict(id=id,name=name,time=time,description=desc,photo=photo,kind=kind,ingredients=items,steps=[dict(text=t,seconds=s) for t,s in steps],equipment=equipment,taste=taste,servings=2,version=1,status="dev-approved")
I=ingredient
R=recipe
RECIPES=[
R("tomato","番茄炒蛋",10,"酸甜开胃，简单又下饭","tomato","主菜",[I("番茄",2,"个","蔬果"),I("鸡蛋",3,"个","肉蛋"),I("食用油",10,"毫升","调料",False),I("盐",2,"克","调料",False)],[("番茄洗净切块，鸡蛋打散。",0),("热锅加入少量油，倒入蛋液炒至完全凝固，盛出。",0),("炒番茄至软烂出汁，加入鸡蛋翻匀。",120),("少量盐调味，装盘。",0)]),
R("bok","蒜蓉小白菜",8,"鲜嫩清爽，家常搭配","bok","配菜",[I("小白菜",250,"克","蔬果"),I("大蒜",2,"瓣","蔬果"),I("食用油",8,"毫升","调料",False),I("盐",1,"克","调料",False)],[("小白菜洗净沥干，大蒜切末。",0),("热锅加油，蒜末炒香。",0),("放入小白菜，翻炒至菜茎熟软。",120),("少量盐调味后盛出。",0)]),
R("rice","米饭",25,"软糯香甜的主食","rice","主食",[I("大米",150,"克","主食")],[("淘洗大米，按电饭煲说明加水。",0),("使用电饭煲煮饭模式，等待完成提示。",0),("确认米饭熟透，稍焖后盛出。",0)],"电饭煲"),
R("pepper","青椒炒肉",15,"鲜香下饭","pepper","主菜",[I("猪瘦肉",200,"克","肉蛋"),I("青椒",150,"克","蔬果"),I("大蒜",2,"瓣","蔬果"),I("食用油",10,"毫升","调料",False),I("盐",2,"克","调料",False)],[("猪肉切薄片，青椒洗净切块，生熟砧板分开。",0),("热锅加少量油，肉片炒至完全熟透。",0),("加入青椒和蒜末炒熟，调味装盘。",0)],taste="家常"),
R("cucumber","清炒黄瓜",8,"爽口的家常配菜","","配菜",[I("黄瓜",250,"克","蔬果"),I("大蒜",2,"瓣","蔬果"),I("食用油",8,"毫升","调料",False),I("盐",1,"克","调料",False)],[("黄瓜洗净切片，蒜切末。",0),("热锅加油炒香大蒜，放入黄瓜炒熟。",120),("调味装盘。",0)]),
R("potato","土豆丝",12,"脆嫩爽口","","配菜",[I("土豆",300,"克","蔬果"),I("食用油",10,"毫升","调料",False),I("盐",2,"克","调料",False)],[("选无发绿发芽的土豆，去皮洗净切丝，冲洗沥干。",0),("热锅加油，翻炒土豆丝至熟透。",0),("少量盐调味。",0)]),
R("egg","葱花蒸蛋",16,"嫩滑温和","","主菜",[I("鸡蛋",3,"个","肉蛋"),I("小葱",10,"克","蔬果"),I("盐",1,"克","调料",False)],[("鸡蛋打散，加约蛋液1.5倍温水拌匀。",0),("耐热碗放蒸架，蒸至蛋液完全凝固。",600),("确认中心凝固熟透，撒洗净葱花。",0)],"蒸锅"),
R("tofu","家常煎豆腐",15,"外香内嫩","","主菜",[I("豆腐",300,"克","豆制品"),I("大蒜",2,"瓣","蔬果"),I("食用油",10,"毫升","调料",False),I("盐",2,"克","调料",False)],[("豆腐沥干切片，大蒜切末。",0),("热锅加油，豆腐两面煎熟。",0),("加入蒜末翻炒，少量盐调味。",0)],taste="家常"),
R("noodles","青菜汤面",15,"一碗暖乎乎的面","","主食",[I("面条",200,"克","主食"),I("小白菜",150,"克","蔬果"),I("盐",2,"克","调料",False)],[("小白菜洗净，锅中加水煮开。",0),("按面条包装说明煮熟，下青菜煮熟。",0),("调味后盛出。",0)]),
R("pumpkin","蒸南瓜",20,"软糯香甜","","配菜",[I("南瓜",300,"克","蔬果")],[("南瓜洗净去籽，切块。",0),("放蒸架，蒸至中心软熟。",900),("小心热气，取出装盘。",0)],"蒸锅"),
]
BY_ID={r["id"]:r for r in RECIPES}
ALIASES={"西红柿":"番茄","蕃茄":"番茄","蛋":"鸡蛋","青菜":"小白菜","面":"面条","豆腐干":"豆腐"}
def canonical(name):return ALIASES.get(name.strip(),name.strip())
def conflicts(r,excluded):
    # broad categories for known allergens; unknown entry conservatively substring-match
    groups={"蛋":["鸡蛋"],"鸡蛋":["鸡蛋"],"大豆":["豆腐"],"豆类":["豆腐"],"豆制品":["豆腐"],"小麦":["面条"],"麸质":["面条"],"猪肉":["猪瘦肉"]}
    names=[i["name"] for i in r["ingredients"]]
    return any(any(x in n or n in x for x in groups.get(e,[canonical(e)]) for n in names) for e in excluded)
def scaled(r,people):
    return [dict(i,qty=round(i["qty"]*people/r["servings"],2) if i["scalable"] else i["qty"]) for i in r["ingredients"]]
