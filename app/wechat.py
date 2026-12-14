"""
@filename: wechat.py
微信公众号服务端 API 封装（多账户版）：每个账户按 AppID 单独缓存 access_token。

- token 用 stable_token + 文件缓存 + 文件锁，多账户、多进程互不影响
- 只用 Python 标准库发 HTTP，服务端只依赖 fastapi + uvicorn
"""

import fcntl
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_BASE = "https://api.weixin.qq.com/cgi-bin"

# 错误码速查：只列本工具会碰到的
ERRCODE_TEXT = {
    40001: "AppSecret 错误或 token 无效",
    40007: "media_id 不合法（封面须为永久素材 ID）",
    40164: "调用方 IP 不在白名单：去微信开发者平台把出口 IP 加进白名单",
    45009: "接口调用频率超限",
    48001: "接口未授权：该账号无此接口权限（个人主体/未认证号的发表接口即如此）",
}


def explain(errcode, errmsg=""):
    text = ERRCODE_TEXT.get(errcode, "")
    if text and errmsg:
        return f"[{errcode}] {text}（{errmsg}）"
    if text:
        return f"[{errcode}] {text}"
    return f"[{errcode}] {errmsg}" if errcode else errmsg


class WechatError(Exception):
    def __init__(self, errcode, errmsg=""):
        self.errcode = errcode
        self.errmsg = errmsg
        super().__init__(explain(errcode, errmsg))


def _http_json(url, payload, timeout=30):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        raise WechatError(-1, f"HTTP {e.code}: {detail[:300]}") from e
    except urllib.error.URLError as e:
        raise WechatError(-1, f"网络错误: {e.reason}") from e


def _check(result):
    code = int(result.get("errcode", 0))
    if code != 0:
        raise WechatError(code, result.get("errmsg", ""))
    return result


class WechatClient:
    """一个实例对应一个公众号账户。"""

    def __init__(self, appid, appsecret, cache_dir):
        self.appid = (appid or "").strip()
        self.secret = (appsecret or "").strip()
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ---------- 凭证 ----------

    def _cache_path(self):
        return self.cache_dir / f"{self.appid}.json"

    def get_token(self, force=False):
        """文件锁 + 缓存；stable_token 在 force_refresh=false 时不会挤掉已有 token。"""
        if not self.appid or not self.secret:
            raise WechatError(-2, "账户缺少 appid / appsecret")

        lock_path = self.cache_dir / f"{self.appid}.lock"
        cache_path = self._cache_path()
        with open(lock_path, "a+") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                cache = json.loads(cache_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                cache = {}

            now = time.time()
            if (
                not force
                and cache.get("token")
                and float(cache.get("expire_at", 0)) > now + 300
            ):
                return cache["token"]

            result = _http_json(
                f"{API_BASE}/stable_token",
                {
                    "grant_type": "client_credential",
                    "appid": self.appid,
                    "secret": self.secret,
                    "force_refresh": bool(force),
                },
            )
            _check(result)
            token = result["access_token"]
            expires = int(result.get("expires_in", 7200))
            tmp = cache_path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"token": token, "expire_at": now + expires}),
                encoding="utf-8",
            )
            tmp.replace(cache_path)
            return token

    def _url(self, path, token):
        return f"{API_BASE}/{path}?access_token={urllib.parse.quote(token)}"

    # ---------- 账户资料 ----------

    def get_account_basic_info(self):
        """公众号基本信息：昵称、头像、类型、主体类型、认证状态。空 body 即可。"""
        result = _http_json(
            self._url("account/getaccountbasicinfo", self.get_token()), {}
        )
        return _check(result)

    # ---------- 草稿箱 ----------

    def list_drafts(self, offset=0, count=20, with_content=False):
        result = _http_json(
            self._url("draft/batchget", self.get_token()),
            {
                "offset": int(offset),
                "count": int(count),
                "no_content": 0 if with_content else 1,
            },
        )
        return _check(result)

    def get_draft(self, media_id, max_scan=200):
        """
        按 media_id 取单篇草稿完整正文。

        draft/get 对未认证个人号返回 40007，不可用；
        只能 draft/batchget 带 content 翻页匹配。找不到返回 None。
        """
        token = self.get_token()
        page_size = 20
        for offset in range(0, max_scan, page_size):
            result = _http_json(
                self._url("draft/batchget", token),
                {"offset": offset, "count": page_size, "no_content": 0},
            )
            _check(result)
            items = result.get("item", [])
            for item in items:
                if item.get("media_id") == media_id:
                    news = item.get("content", {}).get("news_item", [])
                    return news[0] if news else None
            if len(items) < page_size:
                break
        return None

    def add_draft(self, articles):
        result = _http_json(
            self._url("draft/add", self.get_token()), {"articles": articles}
        )
        _check(result)
        return result["media_id"]

    def update_draft(self, media_id, index, article):
        result = _http_json(
            self._url("draft/update", self.get_token()),
            {"media_id": media_id, "index": int(index), "articles": article},
        )
        return _check(result)

    def delete_draft(self, media_id):
        result = _http_json(
            self._url("draft/delete", self.get_token()), {"media_id": media_id}
        )
        return _check(result)
