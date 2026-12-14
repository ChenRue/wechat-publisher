"""
@filename: main.py
wechat-publisher：多账户公众号草稿控制台 + MCP 接口。

- 控制页面挂在 /<secure_entry>，未登录只能看到登录页；管理接口一律要会话
- /mcp 是给智能体用的 POST 入口，用每个账户独立的 mcp_access_token 鉴权
"""

import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from app.accounts import AccountStore, now_ts
from app.settings import BASE_DIR, load_config, resolve_path
from app.wechat import WechatClient, WechatError, explain

cfg = load_config()

WEB_DIR = BASE_DIR / "web"
DATA_DIR = resolve_path(cfg.get("data_dir"), "data")
TOKEN_DIR = DATA_DIR / "tokens"
MCP_LOG = DATA_DIR / "mcp.log"

def require_secure(key, env_name):
    """安全数据只从环境变量或 config.ini 读，代码里不留任何默认值。"""
    value = os.environ.get(env_name, "").strip() or str(cfg.get(key, "") or "").strip()
    if not value:
        raise RuntimeError(f"缺少安全配置 {key}：写进 config.ini 或设置环境变量 {env_name}")
    return value


ENTRY = require_secure("secure_entry", "WP_SECURE_ENTRY").strip("/")
ADMIN_USER = require_secure("admin_user", "WP_ADMIN_USER")
ADMIN_PASSWORD = require_secure("admin_password", "WP_ADMIN_PASSWORD")
SECRET_KEY = require_secure("secret_key", "WP_SECRET_KEY")
SESSION_TTL = int(cfg.get("session_ttl") or 43200)
COOKIE_NAME = "wp_session"

if not ENTRY:
    raise RuntimeError("secure_entry 不能为空")
if not re.fullmatch(r"[A-Za-z0-9_-]{4,}", ENTRY):
    raise RuntimeError("secure_entry 只能用字母、数字、_ 和 -，至少 4 位")
if len(SECRET_KEY) < 16:
    raise RuntimeError("secret_key 太短，至少 16 位随机字符")

store = AccountStore(DATA_DIR)
app = FastAPI(title="wechat-publisher", version="1.0", docs_url=None, redoc_url=None)


# ---------- 通用返回 ----------

def ok(data=None, **extra):
    body = {"ok": True}
    if data is not None:
        body["data"] = data
    body.update(extra)
    return body


def fail(msg, status=200):
    return JSONResponse({"ok": False, "error": msg}, status_code=status)


@app.exception_handler(WechatError)
async def wechat_error_handler(request, exc):
    return JSONResponse(
        {"ok": False, "error": str(exc), "errcode": exc.errcode}, status_code=200
    )


# ---------- 会话 ----------

def _sign(payload):
    return hmac.new(SECRET_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()


def make_session(user):
    payload = f"{user}|{now_ts() + SESSION_TTL}"
    return f"{payload}|{_sign(payload)}"


def parse_session(value):
    if not value:
        return None
    payload, sep, sig = value.rpartition("|")
    if not sep or not hmac.compare_digest(sig, _sign(payload)):
        return None
    user, _, exp = payload.rpartition("|")
    if not user or user != ADMIN_USER:
        return None
    try:
        if int(exp) < now_ts():
            return None
    except ValueError:
        return None
    return user


def current_user(request):
    return parse_session(request.cookies.get(COOKIE_NAME))


def require_user(request: Request):
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="未登录")
    return user


def client_for(account):
    return WechatClient(account["appid"], account["appsecret"], TOKEN_DIR)


# ---------- 页面 ----------

@app.get("/")
async def root(request: Request):
    """控制台在根路径；未登录直接返回拦截页，不做跳转。"""
    if not current_user(request):
        return FileResponse(WEB_DIR / "locked.html", status_code=401)
    return FileResponse(WEB_DIR / "index.html")


@app.get(f"/{ENTRY}")
async def console_redirect():
    return RedirectResponse(f"/{ENTRY}/")


@app.get(f"/{ENTRY}/")
async def login_page(request: Request):
    """安全入口只放登录页，已登录的直接回控制台。"""
    if current_user(request):
        return RedirectResponse("/")
    return FileResponse(WEB_DIR / "login.html")


app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


# ---------- 登录 ----------

@app.get("/api/me")
async def api_me(request: Request):
    user = current_user(request)
    if not user:
        return JSONResponse(
            {"ok": False, "error": "未登录", "secure_entry": ENTRY}, status_code=401
        )
    return ok({"user": user, "secure_entry": ENTRY})


@app.post("/api/login")
async def api_login(request: Request, payload: dict):
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    if username != ADMIN_USER or not hmac.compare_digest(password, ADMIN_PASSWORD):
        return fail("账户或密码不对", status=401)
    # 在线部署走 Nginx + HTTPS：只在这种情况给 cookie 加 Secure
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    is_https = request.url.scheme == "https" or forwarded == "https"
    resp = JSONResponse(ok({"user": username}))
    resp.set_cookie(
        COOKIE_NAME,
        make_session(username),
        max_age=SESSION_TTL,
        httponly=True,
        samesite="lax",
        secure=is_https,
        path="/",
    )
    return resp


@app.post("/api/logout")
async def api_logout():
    resp = JSONResponse(ok())
    resp.delete_cookie(COOKIE_NAME, path="/")
    return resp


# ---------- 账户管理 ----------

ACCOUNT_TYPE_TEXT = {0: "服务号", 1: "订阅号"}
PRINCIPAL_TYPE_TEXT = {0: "个人", 1: "企业", 2: "媒体", 3: "政府", 4: "其他组织"}


def parse_profile(info):
    """把 account/getaccountbasicinfo 的返回削成展示用字段，主体名称等敏感信息不入库。"""
    head = info.get("head_image_info") or {}
    verify = info.get("wx_verify_info") or {}
    account_type = info.get("account_type")
    principal = info.get("principal_type")
    return {
        "nickname": info.get("nickname", ""),
        "head_image": head.get("head_image_url", ""),
        "account_type": account_type,
        "account_type_text": ACCOUNT_TYPE_TEXT.get(account_type, f"类型 {account_type}"),
        "principal_type": principal,
        "principal_type_text": PRINCIPAL_TYPE_TEXT.get(principal, f"主体 {principal}"),
        "is_verified": bool(verify.get("is_verified", False)),
    }


def public_account(acc):
    """给前端看的账户视图：AppSecret 打码，token 保留（要复制给智能体）。"""
    secret = acc.get("appsecret", "")
    return {
        "id": acc["id"],
        "name": acc.get("name", ""),
        "nickname": acc.get("nickname", ""),
        "head_image": acc.get("head_image", ""),
        "account_type_text": acc.get("account_type_text", ""),
        "principal_type_text": acc.get("principal_type_text", ""),
        "is_verified": bool(acc.get("is_verified", False)),
        "appid": acc.get("appid", ""),
        "appsecret_tail": secret[-6:] if secret else "",
        "token": acc.get("token", ""),
        "enabled": bool(acc.get("enabled", True)),
        "created_at": acc.get("created_at", 0),
        "last_used_at": acc.get("last_used_at", 0),
    }


@app.get("/api/accounts")
async def api_accounts(request: Request):
    require_user(request)
    accounts = store.list()
    # 老数据没有昵称/头像：顺手补一次资料，失败就跳过，不影响列表
    for acc in accounts:
        if acc.get("nickname"):
            continue
        try:
            info = client_for(acc).get_account_basic_info()
        except WechatError:
            continue
        updated = store.update_profile(acc["id"], parse_profile(info))
        if updated:
            acc.update(updated)
    return ok({"items": [public_account(a) for a in accounts]})


@app.post("/api/accounts")
async def api_create_account(request: Request, payload: dict):
    require_user(request)
    appid = str(payload.get("appid", "")).strip()
    appsecret = str(payload.get("appsecret", "")).strip()
    if not appid or not appsecret:
        return fail("AppID 和 AppSecret 都不能为空")

    # 只有 AppID / AppSecret：昵称、头像、类型全从微信动态获取
    client = WechatClient(appid, appsecret, TOKEN_DIR)
    try:
        info = client.get_account_basic_info()
    except WechatError as e:
        return fail(f"凭证校验失败：{e}")

    try:
        acc = store.create(appid, appsecret, parse_profile(info))
    except ValueError as e:
        return fail(str(e))
    return ok(public_account(acc))


@app.delete("/api/accounts/{{account_id}}")
async def api_delete_account(request: Request, account_id: str):
    require_user(request)
    if not store.delete(account_id):
        return fail("账户不存在")
    return ok({"id": account_id, "deleted": True})


@app.post("/api/accounts/{{account_id}}/enabled")
async def api_toggle_account(request: Request, account_id: str, payload: dict):
    require_user(request)
    acc = store.set_enabled(account_id, bool(payload.get("enabled")))
    if not acc:
        return fail("账户不存在")
    return ok(public_account(acc))


@app.get("/api/server-info")
async def api_server_info(request: Request):
    require_user(request)
    return ok(
        {
            "entry": ENTRY,
            "egress_ip": public_ip(),
            "port": cfg.get("port", "8091"),
            "bridge": {
                "command": sys.executable,
                "script": str(BASE_DIR / "app" / "mcp_bridge.py"),
            },
        }
    )


# ---------- 出口 IP ----------

_ip_cache = {"value": "", "at": 0.0}

# 微信白名单要的是 IPv4，优先取 IPv4 的来源；都失败才退回 IPv6
_IP_SOURCES_V4 = (
    "https://ipv4.icanhazip.com",
    "https://api64.ipify.org",
    "https://ipv4.ifconfig.co",
)
_IP_SOURCES_V6 = ("https://ifconfig.me/ip",)


def _fetch_ip(url):
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:
            return resp.read().decode("utf-8", "replace").strip()
    except Exception:
        return ""


def public_ip():
    """服务器出口 IP：微信白名单要加的就是它。缓存 5 分钟，失败返回空。"""
    if _ip_cache["value"] and time.time() - _ip_cache["at"] < 300:
        return _ip_cache["value"]
    for url in _IP_SOURCES_V4:
        ip = _fetch_ip(url)
        if ip.count(".") == 3 and all(p.isdigit() for p in ip.split(".")):
            _ip_cache.update(value=ip, at=time.time())
            return ip
    for url in _IP_SOURCES_V6:
        ip = _fetch_ip(url)
        if ip.count(":") >= 2:
            _ip_cache.update(value=ip, at=time.time())
            return ip
    return ""


# ---------- MCP ----------

def _log_mcp(account_id, action, ok_flag, detail):
    try:
        MCP_LOG.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(
            {
                "ts": now_ts(),
                "account": account_id,
                "action": action,
                "ok": ok_flag,
                "detail": detail[:300],
            },
            ensure_ascii=False,
        )
        with MCP_LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _all_drafts(client, with_content, max_scan=200):
    """翻页取全部草稿，最多 max_scan 条。"""
    items = []
    offset = 0
    while offset < max_scan:
        result = client.list_drafts(offset, 20, with_content)
        page = result.get("item", [])
        items.extend(page)
        offset += 20
        if len(page) < 20:
            break
    return {"total_count": len(items), "item_count": len(items), "item": items}


MCP_ACTIONS = {
    "list_drafts": "查询所有草稿",
    "get_draft": "查询单篇草稿（含正文与临时链接）",
    "create_draft": "创建草稿",
    "update_draft": "编辑草稿",
    "delete_draft": "删除草稿",
    "preview_url": "获取微信预览页临时链接",
}

# MCP 协议里暴露的工具：名称 = wechat_ + 动作名
MCP_TOOLS = [
    {
        "name": "wechat_list_drafts",
        "description": "查询公众号草稿列表（自动翻页取全部，最多 200 条）",
        "inputSchema": {
            "type": "object",
            "properties": {
                "with_content": {
                    "type": "boolean",
                    "description": "是否同时返回正文 HTML，默认 false",
                }
            },
        },
    },
    {
        "name": "wechat_get_draft",
        "description": "查询单篇草稿，返回正文与微信临时预览链接",
        "inputSchema": {
            "type": "object",
            "properties": {"media_id": {"type": "string", "description": "草稿 media_id"}},
            "required": ["media_id"],
        },
    },
    {
        "name": "wechat_create_draft",
        "description": "创建草稿，articles 结构与微信 draft/add 一致",
        "inputSchema": {
            "type": "object",
            "properties": {
                "articles": {
                    "type": "array",
                    "description": "草稿文章数组，thumb_media_id 必填",
                    "items": {"type": "object"},
                }
            },
            "required": ["articles"],
        },
    },
    {
        "name": "wechat_update_draft",
        "description": "编辑草稿，字段全量覆盖",
        "inputSchema": {
            "type": "object",
            "properties": {
                "media_id": {"type": "string"},
                "article": {"type": "object", "description": "新的文章对象"},
                "index": {"type": "integer", "description": "多图文里的第几篇，默认 0"},
            },
            "required": ["media_id", "article"],
        },
    },
    {
        "name": "wechat_delete_draft",
        "description": "删除草稿，不可恢复",
        "inputSchema": {
            "type": "object",
            "properties": {"media_id": {"type": "string"}},
            "required": ["media_id"],
        },
    },
    {
        "name": "wechat_preview_url",
        "description": "获取该草稿的微信预览页临时链接（会过期）",
        "inputSchema": {
            "type": "object",
            "properties": {"media_id": {"type": "string"}},
            "required": ["media_id"],
        },
    },
]


def run_action(account, action, params):
    """执行一个动作，参数不合法抛 ValueError，微信报错抛 WechatError。"""
    client = client_for(account)

    if action == "list_drafts":
        return _all_drafts(client, bool(params.get("with_content", False)))

    if action == "get_draft":
        media_id = str(params.get("media_id", "")).strip()
        if not media_id:
            raise ValueError("media_id 不能为空")
        article = client.get_draft(media_id)
        if article is None:
            raise ValueError("草稿不存在或已被删除")
        return article

    if action == "create_draft":
        articles = params.get("articles")
        if not isinstance(articles, list) or not articles:
            raise ValueError("articles 必须是非空数组")
        return {"media_id": client.add_draft(articles)}

    if action == "update_draft":
        media_id = str(params.get("media_id", "")).strip()
        article = params.get("article")
        if not media_id:
            raise ValueError("media_id 不能为空")
        if not isinstance(article, dict):
            raise ValueError("article 必须是对象")
        client.update_draft(media_id, int(params.get("index", 0)), article)
        return {"media_id": media_id, "updated": True}

    if action == "delete_draft":
        media_id = str(params.get("media_id", "")).strip()
        if not media_id:
            raise ValueError("media_id 不能为空")
        client.delete_draft(media_id)
        return {"media_id": media_id, "deleted": True}

    if action == "preview_url":
        media_id = str(params.get("media_id", "")).strip()
        if not media_id:
            raise ValueError("media_id 不能为空")
        article = client.get_draft(media_id)
        if article is None:
            raise ValueError("草稿不存在或已被删除")
        if not article.get("url"):
            raise ValueError("该草稿没有可用的临时链接")
        return {"media_id": media_id, "url": article["url"]}

    raise ValueError("未知 action，可选：" + " / ".join(MCP_ACTIONS))


@app.get("/mcp")
async def mcp_help():
    """非 POST 访问给一份用法说明，不暴露任何账户数据。"""
    return ok(
        {
            "transport": "MCP Streamable HTTP（JSON-RPC 2.0）",
            "auth": "Authorization: Bearer <mcp_access_token>",
            "tools": [t["name"] for t in MCP_TOOLS],
            "legacy": "POST {mcp_access_token, action, params} 仍然可用",
        }
    )


def _rpc_result(rid, result):
    return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": result})


def _rpc_error(rid, code, message, status=200):
    return JSONResponse(
        {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}},
        status_code=status,
    )


def _rpc_token(request, payload):
    auth = request.headers.get("authorization", "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    header = request.headers.get("x-mcp-token", "").strip()
    if header:
        return header
    return str(
        payload.get("mcp_access_token") or request.query_params.get("token") or ""
    ).strip()


async def mcp_rpc(request, payload):
    """标准 MCP：initialize / tools/list / tools/call，token 走请求头。"""
    rid = payload.get("id")
    method = str(payload.get("method", ""))
    params = payload.get("params") or {}

    if method == "initialize":
        return _rpc_result(
            rid,
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "wechat-publisher", "version": "1.0.0"},
            },
        )
    if method == "ping":
        return _rpc_result(rid, {})
    if method.startswith("notifications/"):
        return Response(status_code=202)

    account = store.find_by_token(_rpc_token(request, payload))
    if not account:
        return _rpc_error(
            rid,
            -32001,
            "未授权：请求头加 Authorization: Bearer <mcp_access_token>",
            status=401,
        )
    if not account.get("enabled", True):
        return _rpc_error(rid, -32003, "该账户已被禁用", status=403)

    if method == "tools/list":
        return _rpc_result(rid, {"tools": MCP_TOOLS})

    if method == "tools/call":
        name = str(params.get("name", ""))
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return _rpc_result(
                rid,
                {"content": [{"type": "text", "text": "arguments 必须是对象"}], "isError": True},
            )
        action = name[len("wechat_"):] if name.startswith("wechat_") else name
        store.touch(account["id"])
        try:
            data = run_action(account, action, args)
        except ValueError as e:
            _log_mcp(account["id"], action, False, str(e))
            return _rpc_result(
                rid, {"content": [{"type": "text", "text": str(e)}], "isError": True}
            )
        except WechatError as e:
            _log_mcp(account["id"], action, False, str(e))
            return _rpc_result(
                rid,
                {
                    "content": [{"type": "text", "text": f"[{e.errcode}] {e}"}],
                    "isError": True,
                },
            )
        _log_mcp(account["id"], action, True, "ok")
        return _rpc_result(
            rid,
            {
                "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                "isError": False,
            },
        )

    return _rpc_error(rid, -32601, f"未知方法：{method}")


@app.post("/mcp")
async def mcp(request: Request, payload: dict):
    if payload.get("jsonrpc") == "2.0":
        return await mcp_rpc(request, payload)

    token = str(payload.get("mcp_access_token", "")).strip()
    account = store.find_by_token(token)
    if not account:
        return fail("mcp_access_token 无效", status=401)
    if not account.get("enabled", True):
        return fail("该账户已被禁用", status=403)

    action = str(payload.get("action", "")).strip()
    params = payload.get("params") or {}
    if not isinstance(params, dict):
        return fail("params 必须是对象")

    store.touch(account["id"])

    try:
        data = run_action(account, action, params)
    except ValueError as e:
        _log_mcp(account["id"], action, False, str(e))
        return fail(str(e))
    except WechatError as e:
        _log_mcp(account["id"], action, False, str(e))
        return JSONResponse(
            {"ok": False, "error": str(e), "errcode": e.errcode}, status_code=200
        )

    _log_mcp(account["id"], action, True, "ok")
    return ok(data, action=action, account=account.get("name", ""))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=cfg.get("bind", "127.0.0.1"), port=int(cfg.get("port", 8091)))
