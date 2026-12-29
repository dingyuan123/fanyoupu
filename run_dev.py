#!/usr/bin/env python3
"""Run the local development service. Do not expose this alpha to public networks."""
import argparse, os, sys, subprocess, webbrowser, threading, time, urllib.request
from getpass import getpass
import json
from pathlib import Path
from server.app.storage import LOCAL_POSTGRES
ROOT=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description="饭有谱 本地联调服务")
p.add_argument("--port",type=int,default=8000)
p.add_argument("--lan",action="store_true",help="仅在可信局域网真机联调")
p.add_argument("--open",action="store_true",help="启动后打开浏览器")
p.add_argument("--postgres",action="store_true",help="使用本机 fanyoupu PostgreSQL 数据库")
p.add_argument("--mimo", action="store_true", help="启用谱谱 MiMo 测试，未配置环境变量时隐藏输入密钥")
p.add_argument("--wechat", action="store_true", help="从小程序配置读取 AppID，缺少 AppSecret 时隐藏输入")
p.add_argument("--prompt-db-password",action="store_true",help="在当前终端隐藏输入 PostgreSQL 密码")
p.add_argument("--migrate-sqlite",action="store_true",help="启动前迁移并核对现有 SQLite 数据")
a=p.parse_args()
if a.wechat:
    manifest = json.loads((ROOT / "client" / "manifest.json").read_text(encoding="utf-8-sig"))
    app_id = manifest.get("mp-weixin", {}).get("appid", "").strip()
    if not app_id:
        p.error("请先在 client/manifest.json 中配置 mp-weixin.appid")
    configured_id = os.getenv("FYP_WECHAT_APP_ID", "").strip()
    if configured_id and configured_id != app_id:
        p.error("FYP_WECHAT_APP_ID 与小程序 AppID 不一致，请核对微信配置")
    app_secret = os.getenv("FYP_WECHAT_APP_SECRET", "").strip() or getpass("WeChat AppSecret: ").strip()
    if not app_secret:
        p.error("微信 AppSecret 不能为空")
    os.environ["FYP_WECHAT_APP_ID"] = app_id
    os.environ["FYP_WECHAT_APP_SECRET"] = app_secret
    print("微信登录配置已加载")
elif a.mimo and not all(os.getenv(name, "").strip() for name in ("FYP_WECHAT_APP_ID", "FYP_WECHAT_APP_SECRET")):
    print("微信登录配置不完整，请加 --wechat 启动以使用微信登录和谱谱 MiMo。")
if a.mimo:
    secret = os.environ.get("MIMO_API_KEY", "").strip() or getpass("MiMo API Key (sk-): ").strip()
    if not secret.startswith("sk-") or len(secret) <= 3 or not secret.isascii() or not secret.isprintable() or " " in secret:
        p.error("请使用 MiMo 普通 API Key（sk-）")
    os.environ["MIMO_API_KEY"] = secret
    os.environ["FYP_MIMO_ENABLED"] = "1"
    print("谱谱 MiMo 测试已启用，微信登录后可用")
if a.postgres and not os.getenv("FYP_POSTGRES_DSN"):
    os.environ["FYP_POSTGRES_DSN"] = LOCAL_POSTGRES
if a.prompt_db_password:
    if not os.getenv("FYP_POSTGRES_DSN"):
        p.error("--prompt-db-password 需要 --postgres 或 FYP_POSTGRES_DSN")
    os.environ["PGPASSWORD"] = getpass("PostgreSQL password: ")
if a.migrate_sqlite:
    if not os.getenv("FYP_POSTGRES_DSN"):
        p.error("--migrate-sqlite 需要 --postgres 或 FYP_POSTGRES_DSN")
    from server.migrate_postgres import migrate, print_summary

    source = Path(os.getenv("FYP_DB") or ROOT / "server" / "dev.sqlite3")
    print_summary(*migrate(source, os.environ["FYP_POSTGRES_DSN"]))
try:
    import fastapi,uvicorn
except ImportError:
    sys.exit("请先安装依赖：python -m pip install -r server/requirements.txt")
host="0.0.0.0" if a.lan else "127.0.0.1"
url=f"http://127.0.0.1:{a.port}"
print("饭有谱开发服务:",url,flush=True)
print("接口调试:",url+"/docs",flush=True)
if a.lan:print("警告：局域网监听仅供可信网络调试，不可公网部署。",flush=True)
if a.open:
    def launch():
        for _ in range(50):
            try:
                with urllib.request.urlopen(url+"/api/v1/health",timeout=1) as r:
                    if r.status==200:webbrowser.open(url);return
            except OSError:time.sleep(.2)
    threading.Thread(target=launch,daemon=True).start()
os.chdir(ROOT/"server")
sys.path.insert(0,str(ROOT/"server"))
uvicorn.run("app.main:app",host=host,port=a.port)
