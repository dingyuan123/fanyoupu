import json
import os
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, build_opener

from fastapi import HTTPException


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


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
