"""MCP 工具定义：HTTP 服务与 stdio 桥接共用同一份，避免两处维护。"""

ACTIONS = {
    "list_drafts": {
        "desc": "查询公众号草稿箱里的全部草稿（自动翻页，最多 max_drafts 条）",
        "schema": {
            "type": "object",
            "properties": {
                "with_content": {
                    "type": "boolean",
                    "description": "是否同时返回正文 HTML，默认 false",
                }
            },
        },
    },
    "get_draft": {
        "desc": "按 media_id 查询单篇草稿，返回标题、作者、摘要、正文 HTML 和微信临时预览链接",
        "schema": {
            "type": "object",
            "properties": {"media_id": {"type": "string", "description": "草稿 media_id"}},
            "required": ["media_id"],
        },
    },
    "create_draft": {
        "desc": "新建草稿，articles 字段与微信 draft/add 一致，封面 thumb_media_id 必填",
        "schema": {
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
    "update_draft": {
        "desc": "编辑草稿里的第 index 篇文章，字段全量覆盖，media_id 保持不变",
        "schema": {
            "type": "object",
            "properties": {
                "media_id": {"type": "string"},
                "article": {"type": "object", "description": "文章对象，字段同 draft/add"},
                "index": {"type": "integer", "description": "第几篇，从 0 开始，默认 0"},
            },
            "required": ["media_id", "article"],
        },
    },
    "delete_draft": {
        "desc": "删除草稿，不可恢复",
        "schema": {
            "type": "object",
            "properties": {"media_id": {"type": "string"}},
            "required": ["media_id"],
        },
    },
    "preview_url": {
        "desc": "获取草稿的微信预览页临时链接（会过期，需要时重新获取）",
        "schema": {
            "type": "object",
            "properties": {"media_id": {"type": "string"}},
            "required": ["media_id"],
        },
    },
}

# MCP 工具名 -> 本项目动作名
TOOL_PREFIX = "wechat_"
ACTION_MAP = {TOOL_PREFIX + action: action for action in ACTIONS}
TOOLS = [
    {"name": TOOL_PREFIX + action, "description": meta["desc"], "inputSchema": meta["schema"]}
    for action, meta in ACTIONS.items()
]
