"""Launch actual localhost Uvicorn with a temporary DB; run Node smoke."""
import os, subprocess, sys, tempfile, time, urllib.request, socket
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
with tempfile.TemporaryDirectory() as td:
    sock=socket.socket();sock.bind(("127.0.0.1",0));port=sock.getsockname()[1];sock.close()
    url=f"http://127.0.0.1:{port}"
    env=dict(os.environ,FYP_DB=str(Path(td)/"smoke.sqlite3"),FYP_TEST_URL=url)
    env.pop("FYP_POSTGRES_DSN", None)
    p=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port",str(port),"--log-level","warning"],cwd=ROOT/"server",env=env)
    try:
        for i in range(100):
            try:
                with urllib.request.urlopen(url+"/api/v1/health",timeout=1) as r:
                    assert r.status==200
                    break
            except OSError:time.sleep(.1)
        else:raise RuntimeError("local server startup failed")
        subprocess.run(["node",str(ROOT/"web"/"tests"/"smoke.mjs")],env=env,check=True)
    finally:
        p.terminate()
        try:p.wait(timeout=10)
        except subprocess.TimeoutExpired:p.kill()
