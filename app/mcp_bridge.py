"""
@filename: mcp_bridge.py
stdio MCP 桥接：把本项目的 HTTP /mcp 接口包装成标准 MCP 工具服务，
供 Trae / Codex / WorkBuddy 等客户端通过 command + args 方式接入。

- 协议：MCP stdio，换行分隔的 JSON-RPC 2.0
- 鉴权：优先用环境变量 WECHAT_MCP_TOKEN，没配就取 data/accounts.json 里第一个启用的账户
- 只依赖标准库，stdout 只输出协议消息，日志走 stderr
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # 项目根目录
DEFAULT_ENDPOINT = "http://127.0.0.1:8091/mcp"
PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "wechat_list_drafts",
        "description": "查询公众号草稿箱里的全部草稿（自动翻页）。with_content=true 时连正文 HTML 一起返回。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "with_content": {
                    "type": "boolean",
                    "description": "是否返回正文 HTML，默认 false",
                }
            },
        },
    },
    {
        "name": "wechat_get_draft",
        "description": "按 media_id 查询单篇草稿，返回标题、作者、摘要、正文 HTML 和微信临时预览链接。",
        "inputSchema": {
            "type": "object",
            "properties": {"media_id": {"type": "string", "description": "草稿 media_id"}},
            "required": ["media_id"],
        },
    },
    {
        "name": "wechat_create_draft",
        "description": "新建草稿。articles 数组字段与微信 draft/add 一致，封面 thumb_media_id 必填。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "articles": {
                    "type": "array",
                    "description": "文章数组，最多 8 篇",
                    "items": {"type": "object"},
                }
            },
            "required": ["articles"],
        },
    },
    {
        "name": "wechat_update_draft",
        "description": "编辑草稿里的第 index 篇文章，字段全量覆盖，media_id 保持不变。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "media_id": {"type": "string"},
                "article": {"type": "object", "description": "文章对象，字段同 draft/add"},
                "index": {"type": "integer", "description": "第几篇，从 0 开始，默认 0"},
            },
            "required": ["media_id", "article"],
        },
    },
    {
        "name": "wechat_delete_draft",
        "description": "删除草稿，不可恢复。",
        "inputSchema": {
            "type": "object",
            "properties": {"media_id": {"type": "string"}},
            "required": ["media_id"],
        },
    },
    {
        "name": "wechat_preview_url",
        "description": "获取草稿的微信预览页临时链接（会过期，需要时重新获取）。",
        "inputSchema": {
            "type": "object",
            "properties": {"media_id": {"type": "string"}},
            "required": ["media_id"],
        },
    },
]

# MCP 工具名 -> 本项目 /mcp 的 action
ACTION_MAP = {
    "wechat_list_drafts": "list_drafts",
    "wechat_get_draft": "get_draft",
    "wechat_create_draft": "create_draft",
    "wechat_update_draft": "update_draft",
    "wechat_delete_draft": "delete_draft",
    "wechat_preview_url": "preview_url",
}


def log(text):
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def resolve_token():
    token = os.environ.get("WECHAT_MCP_TOKEN", "").strip()
    if token:
        return token
    try:
        data = json.loads((BASE_DIR / "data" / "accounts.json").read_text(encoding="utf-8"))
        for acc in data.get("accounts", []):
            if acc.get("enabled") and acc.get("token"):
                return acc["token"]
    except (OSError, ValueError):
        pass
    return ""


def call_api(action, params):
    endpoint = os.environ.get("WECHAT_MCP_URL", DEFAULT_ENDPOINT).strip()
    payload = {
        "mcp_access_token": resolve_token(),
        "action": action,
        "params": params or {},
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            result = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as e:
        raise RuntimeError(f"连不上 {endpoint}：{e.reason}") from e
    if not result.get("ok"):
        raise RuntimeError(result.get("error", "调用失败"))
    return result.get("data")


def tool_result(data, is_error=False):
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def handle(msg):
    method = msg.get("method", "")
    msg_id = msg.get("id")

    if method == "initialize":
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "wechat-publisher", "version": "1.0.0"},
        }
    if method == "notifications/initialized":
        return None
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name", "")
        action = ACTION_MAP.get(name)
        if not action:
            return tool_result(f"未知工具：{name}", True)
        try:
            return tool_result(call_api(action, params.get("arguments") or {}))
        except Exception as e:
            return tool_result(str(e), True)
    if msg_id is None:
        return None
    raise KeyError(f"method not found: {method}")


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    log("wechat-publisher MCP bridge 已启动")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            log(f"忽略非法 JSON：{line[:120]}")
            continue

        msg_id = msg.get("id")
        try:
            result = handle(msg)
            if result is None or msg_id is None:
                continue
            send({"jsonrpc": "2.0", "id": msg_id, "result": result})
        except KeyError as e:
            send(
                {
                    "jsonrpc": "2.0",
                    "id": msg_id,
                    "error": {"code": -32601, "message": str(e)},
                }
            )
        except Exception as e:
            log(f"处理失败：{e}")
            if msg_id is not None:
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": msg_id,
                        "error": {"code": -32603, "message": str(e)},
                    }
                )


if __name__ == "__main__":
    main()
