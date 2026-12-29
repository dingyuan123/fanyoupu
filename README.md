# 饭有谱 Alpha 0.1.0

温暖治愈的家庭厨房助手。微信小程序优先，iOS / Android 后续共享 uni-app x 工程；Python 后端负责真实数据和业务执行。

**这是可初步启动的本地开发版，不是可直接上线的生产版本。** 后端与浏览器联调端的 HTTP 业务闭环已实测；uni-app x 源码尚需 HBuilder 实际编译验证。

## 1. 本地快速启动（不需要申请任何 API Key）

安装 Python 3.11+，解压至英文或中文任意可写目录，在工程根目录打开终端。

Mac / Linux：
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r server/requirements.txt
python run_dev.py --open
```
Mac 也可直接执行 `bash start-mac.command`（首次安装依赖需要网络）。

Windows（PowerShell）：
```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r server\requirements.txt
.\.venv\Scripts\python.exe run_dev.py --open
```
也可双击 start-windows.bat。

- 浏览器开发联调：http://127.0.0.1:8000/
- API 自动接口文档：http://127.0.0.1:8000/docs
- API 健康检查：http://127.0.0.1:8000/api/v1/health
- 退出：终端按 Ctrl+C。
- 数据默认保存至 `server/dev.sqlite3`，重启不会丢失。不要分享数据库，它可能含开发测试的个人偏好。

建议体验路线：首页修改人数/忌口 → 推荐菜单 → 就吃这个 → 核对食材 → 勾选采购 → 开始做饭 → 完成 → 饭计划查看记录。
谱谱页可体验规则会话；我的页可删除本地游客及数据。

## 2. 正式 uni-app x 客户端（待实际构建）

1. 安装支持 uni-app x 的 HBuilder 当前稳定版，以及微信开发者工具。HBuilder 中打开 **client** 目录（不是 web，也不是普通 uni-app 工程）。
2. 确认 IDE 识别为 uni-app x，若需要应用标识由 IDE/平台分配。
3. 启动上述 Python 服务；本地模拟器配置默认不变（`client/services/config.uts`）。
4. HBuilder 配置微信开发者工具安装路径，填写你获得的微信小程序 AppID，运行到微信小程序。开发期域名校验可临时关闭；线上必须启用。
5. 模拟器若不能访问 localhost，或要在真实手机上测试，在自己的可信局域网执行 `python run_dev.py --lan`，将 config.uts 修改为电脑局域网 IP（例如 `http://192.168.1.10:8000/api/v1`，以你的实际 IP 为准），确认防火墙允许并处于同一网络。此开发服务无公网防护，请勿暴露公网。
6. 三端（微信/Android/iOS）分别实际编译和测试，不对未经测试的平台承诺构建成功。

官方参考： https://doc.dcloud.net.cn/uni-app-x/project.html 、 https://doc.dcloud.net.cn/hbuilderv/run/ 。

### 微信账号联调

请使用 Windows PowerShell 5.1 或 PowerShell 7。如果当前窗口是 CMD（提示符形如 `C:\>`），先输入 `powershell -NoProfile` 并回车，等提示符变为 `PS C:\...>` 再继续。

在 PowerShell 中进入本机饭有谱工程根目录，然后逐行执行以下命令。第一行会从 `client/manifest.json` 读取微信小程序 AppID。第二行会提示输入对应的 AppSecret，输入内容会被遮挡。环境变量仅在当前终端及它启动的后端进程中生效。

```powershell
$env:FYP_WECHAT_APP_ID = (Get-Content -LiteralPath '.\client\manifest.json' -Raw -Encoding UTF8 | ConvertFrom-Json).'mp-weixin'.appid
$env:FYP_WECHAT_APP_SECRET = [System.Net.NetworkCredential]::new('', (Read-Host '微信小程序 AppSecret' -AsSecureString)).Password
.\.venv\Scripts\python.exe run_dev.py --lan
```

开发者工具使用该 AppID 和有权限的微信账号打开小程序，进入「我的」并点击「微信登录」。本地联调需确认 `client/services/config.uts` 中的 API 地址可达。AppSecret 只配置在后端进程，正式环境的客户端 API 使用微信后台已登记的 HTTPS 请求域名。

同一微信账号在连接同一个后端时使用同一份饭有谱数据。游客数据保留在原游客会话中，退出微信后可继续使用。当前版本未提供游客数据导入。登录无需读取微信昵称、头像或手机号。

### 切换到本机 PostgreSQL

先创建空数据库 `fanyoupu`，然后停止仍在使用 SQLite 的饭有谱后端。在原 PowerShell 窗口按 `Ctrl+C` 可以保留该窗口已设置的微信登录环境变量。从工程根目录执行：

```powershell
.\.venv\Scripts\python.exe -m pip install -r server\requirements.txt
.\.venv\Scripts\python.exe run_dev.py --lan --postgres --prompt-db-password --migrate-sqlite
```

默认连接 `127.0.0.1:5432/fanyoupu`，用户名为 `postgres`。密码在当前终端隐藏输入。使用其他数据库用户或连接地址时，可预先设置 `FYP_POSTGRES_DSN`，并通过隐藏输入或 PostgreSQL 密码文件提供密码。

迁移保留原 `server/dev.sqlite3`，另生成一份带时间戳的 SQLite 备份。它会核对迁移的全部账号、会话和业务记录。目标数据库已经有不同数据时会退出，避免覆盖。迁移成功后，可访问 `/api/v1/health` 并确认 `storage` 是 `postgresql`。

后续启动可执行 `.\.venv\Scripts\python.exe run_dev.py --lan --postgres --prompt-db-password`。已迁移的 SQLite 文件应作为备份保留。

### 微信小程序体验谱谱 MiMo

停止旧服务，在工程根目录运行：

```powershell
.\.venv\Scripts\python.exe run_dev.py --lan --postgres --prompt-db-password --wechat --mimo
```

启动器从小程序配置读取 AppID，依次提示输入微信 AppSecret、小米普通 API Key（`sk-`）和 PostgreSQL 密码，输入均隐藏。已设置的 `FYP_WECHAT_APP_SECRET` 和 `MIMO_API_KEY` 会自动读取，跳过相应提示。密钥仅供后端使用。健康接口 `/api/v1/health` 中的 `ai=mimo` 表示已启用，成功调用后小程序会显示「MiMo 辅助」。使用常规启动命令去掉 `--mimo` 即可关闭。直接使用 Uvicorn 时需配置 `FYP_MIMO_ENABLED=1` 和 `MIMO_API_KEY`。

在微信开发者工具中更新编译后的项目，再登录微信账号，打开「谱谱」。问「炒土豆丝怎样更脆？」观察逐段回复，问「今晚咱仨吃，只有一刻钟」查看菜单卡片。游客和原有 `/chat` 接口使用本地规则。小程序使用 `/api/v1/chat/stream`，最多发送当前问题和本次会话最近五轮文字给模型。清单在后端本地读取。

每个微信账号每天最多尝试 20 次（北京时间）。每个数据库累计预算 4 元，使用微元记账，按输入每百万 1 元、输出每百万 2 元保守估算。请求前预留，收到用量后结算，缺少用量时保留预估扣款。此限制仅覆盖本应用流式入口，其他程序消耗及赠金到期情况以小米控制台为准。

### 谱谱生成和收录新菜谱

微信登录并启用 MiMo 后，在谱谱页询问「可乐鸡翅怎么做？」。能直接匹配菜名时优先查已有菜谱。第一次生成通常消耗两次模型调用（识别菜名、生成两人份做法），两次均受试用额度限制。结果通过格式、份量、步骤、计时和已保存忌口检查后，以独立 ID 保存到当前数据库的 `generated_recipes` 表。AI 内容仍需人工核对。

打开菜谱可以收藏，或点「用这道菜配餐」预览单菜菜单。确认后才生成饭计划和买菜清单。审核前只有所属账号能在小程序里查看这份菜谱。管理员可在工程根目录运行以下命令列出待审核菜谱，再用实际 ID 查看全文：

```powershell
.\.venv\Scripts\python.exe -m server.review_recipes --postgres
.\.venv\Scripts\python.exe -m server.review_recipes --postgres --publish 菜谱ID
```

确认内容适合公开且无个人信息后输入 `PUBLISH` 收录。审核通过的菜谱沿用原 ID，解除个人账号关联，在公共搜索、推荐和谱谱查询中可用。直接回车取消。审核通过之前删除账号会一并删除私有菜谱。

## 3. 工程目录
```
fanyoupu/
├── client/             uni-app x 正式客户端源码、品牌图标和图像
│   ├── App.uvue
│   ├── main.uts
│   ├── pages.json / manifest.json
│   ├── components/     FYButton、FYEmpty、FYRecipe
│   ├── services/       API、环境配置
│   ├── pages/index/    五主导航、业务视图
│   └── static/
├── server/             FastAPI 服务、菜谱内容、SQLite / PostgreSQL 持久化
│   ├── app/
│   ├── data/recipes.json
│   ├── tests/
│   └── requirements.txt
├── web/                辅助浏览器联调端（静态文件，同源真实 API）
├── docs/               PRD、UIUX、接口契约、测试报告、申请配置步骤
└── run_dev.py
```

菜谱统一维护在 `server/data/recipes.json`。编辑时保留已发布菜谱的 `id`，填写餐次、厨具、基准份数、用量、步骤和计时。新增菜谱可先空着 `photo`，使用现有的缺图显示；带图时使用 `client/static/food/` 中对应的 `.jpg` 文件名。后端启动时加载菜谱文件，改动后重启生效。

谱谱体验可以从「推荐三人份15分钟早餐，不辣」开始，接着发「换一套」；也可以问「番茄豆腐汤怎么做」，或确认计划后说「帮我列买菜清单」。

## 4. 测试复跑
```bash
python -m pip install -r server/requirements-dev.txt
cd server
python -m unittest discover -s tests -v
cd ..
# Node 18+：真实 HTTP + DOM shim 测试
python server/tests/http_smoke.py
```
测试各自创建临时 SQLite 数据库，不会覆盖你已有的开发数据。Web DOM shim 不等同于浏览器真实渲染或 uni-app x 编译。

## 5. 需要申请什么？
先无需申请，直接本地跑。实机编译再注册 DCloud、微信公众平台小程序并分配 AppID；正式部署才申请服务器、域名、数据库及合规；模型、声音授权、TTS API 以及微信 Secret 在真正适配完成后配置。详细顺序见 docs/上线申请与配置清单.md。

所有真实外部服务都未启用。请勿将开发菜谱、规则助手、无完整防护的游客服务公开部署或视为医学/过敏原安全保证。
