import json
import os
import base64
import time
from functools import lru_cache
from threading import Lock
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, build_opener

from fastapi import HTTPException


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_lock = Lock()
_access = ("", "", 0)


def _post(endpoint, data):
    from urllib.request import Request
    request = Request("https://api.weixin.qq.com/" + endpoint,
                      json.dumps(data).encode(), {"Content-Type": "application/json"})
    with build_opener(NoRedirects()).open(request, timeout=4) as response:
        return response.read(262144)


def _stable_token(app_id):
    global _access
    with _lock:
        cached_app, token, deadline = _access
        if app_id == cached_app and time.monotonic() < deadline:
            return token
        result = json.loads(_post("cgi-bin/stable_token", {
            "grant_type": "client_credential", "appid": app_id,
            "secret": os.environ["FYP_WECHAT_APP_SECRET"], "force_refresh": False,
        }))
        token = result["access_token"]
        _access = (app_id, token, time.monotonic() + int(result["expires_in"]) - 180)
        return token


@lru_cache(maxsize=128)
def _menu_code(app_id, version, scene):
    query = urlencode({"access_token": _stable_token(app_id)})
    data = _post("wxa/getwxacodeunlimit?" + query, {
        "page": "packages/recipes/album/index", "scene": scene, "width": 320,
        "env_version": version, "check_path": version == "release",
    })
    mime = "jpeg" if data.startswith(b"\xff\xd8") else "png" if data.startswith(b"\x89PNG") else ""
    if not mime:
        raise ValueError("no code")
    return f"data:image/{mime};base64," + base64.b64encode(data).decode("ascii")


def reunion_code(scene):
    # Enable only after the corresponding client version has been uploaded.
    version = os.getenv("FYP_REUNION_CODE_VERSION", "")
    app_id = os.getenv("FYP_WECHAT_APP_ID", "")
    if version not in ("trial", "release") or not app_id or not os.getenv("FYP_WECHAT_APP_SECRET"):
        return ""
    try:
        return _menu_code(app_id, version, scene)
    except (OSError, ValueError, KeyError, TypeError, URLError):
        return ""


def verify_code(code: str) -> tuple[str, str]:
    app_id = os.getenv("FYP_WECHAT_APP_ID", "").strip()
    secret = os.getenv("FYP_WECHAT_APP_SECRET", "").strip()
    if not app_id or not secret:
        raise HTTPException(503, "后端尚未配置微信登录")

    params = urlencode({
        "appid": app_id, "secret": secret, "js_code": code,
        "grant_type": "authorization_code",
    })
    try:
        with build_opener(NoRedirects()).open(
            "https://api.weixin.qq.com/sns/jscode2session?" + params, timeout=5
        ) as response:
            result = json.loads(response.read(8192))
    except (URLError, OSError, ValueError):
        raise HTTPException(502, "暂时无法连接微信，请稍后重试") from None

    if not isinstance(result, dict):
        raise HTTPException(502, "微信登录响应异常")
    error = result.get("errcode", 0)
    if error in (40029, 40163):
        raise HTTPException(401, "微信登录凭证已失效，请重新登录")
    if error == 45011:
        raise HTTPException(429, "微信登录过于频繁，请稍后重试")
    open_id = result.get("openid")
    if error != 0 or not isinstance(open_id, str) or not open_id or len(open_id) > 128:
        raise HTTPException(502, "微信身份验证失败，请检查服务配置或稍后重试")
    return app_id, open_id
