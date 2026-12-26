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
├── server/             FastAPI 服务、菜谱种子、SQLite 持久化
│   ├── app/
│   ├── tests/
│   └── requirements.txt
├── web/                辅助浏览器联调端（静态文件，同源真实 API）
├── docs/               PRD、UIUX、接口契约、测试报告、申请配置步骤
└── run_dev.py
```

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
