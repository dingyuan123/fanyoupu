#!/usr/bin/env python3
"""Run the local development service. Do not expose this alpha to public networks."""
import argparse, os, sys, subprocess, webbrowser, threading, time, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description="饭有谱 本地联调服务")
p.add_argument("--port",type=int,default=8000)
p.add_argument("--lan",action="store_true",help="仅在可信局域网真机联调")
p.add_argument("--open",action="store_true",help="启动后打开浏览器")
a=p.parse_args()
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
