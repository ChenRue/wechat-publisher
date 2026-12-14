# agent.md

给 AI 智能体（Codex / Trae / WorkBuddy 等）看的接入与协作说明。人类使用说明见 [README.md](README.md)。

## 这是什么

`wechat-publisher` 是一个微信公众号**草稿箱**控制台 + MCP 服务：网页里管理多个公众号账户，每个账户对应一个 `mcp_access_token`；智能体凭 token 通过 MCP 协议读写该账户的草稿。

适合个人主体、未认证订阅号——这类账号只能进草稿箱，不能服务端直接发表。

## 接入方式

标准 MCP Streamable HTTP（JSON-RPC 2.0），无需本地进程：

```json
{
  "mcpServers": {
    "wechat-publisher": {
      "url": "http://<host>:8091/mcp",
      "headers": { "Authorization": "Bearer <mcp_access_token>" },
      "disabled": false
    }
  }
}
```

- token 在控制台创建账户时生成，一个账户一个，互不通用
- 也支持 `X-MCP-Token` 头和 `?token=` 查询参数，仅用于不支持自定义头的客户端
- 只支持 `command` 的客户端用 `app/mcp_bridge.py` 做 stdio 桥接，token 走 `WECHAT_MCP_TOKEN` 环境变量

## 可用工具

| 工具 | 参数 | 说明 |
|---|---|---|
| `wechat_list_drafts` | `with_content?` (bool) | 列出全部草稿，`true` 时连正文 HTML 一起返回 |
| `wechat_get_draft` | `media_id` | 单篇草稿，含正文与临时预览链接 |
| `wechat_create_draft` | `articles` (array) | 新建草稿，结构与微信 `draft/add` 一致 |
| `wechat_update_draft` | `media_id`、`article`、`index?` | 全量覆盖第 `index` 篇 |
| `wechat_delete_draft` | `media_id` | 删除草稿，不可恢复 |
| `wechat_preview_url` | `media_id` | 取微信预览页临时链接，会过期 |

调用示例（`tools/call` 的参数）：

```json
{
  "name": "wechat_list_drafts",
  "arguments": { "with_content": false }
}
```

返回内容在 `result.content[0].text` 里，是 JSON 字符串；出错时 `isError` 为 `true`，文本里是原因。

## 典型工作流

1. **读**：`wechat_list_drafts`（`with_content: false`）拿到 `media_id` 与标题
2. **取正文**：`wechat_get_draft` 拿 `content.news_item[0].content`，以及 `url`（微信预览页）
3. **改**：`wechat_update_draft`，`article` 需给出完整字段（标题、作者、摘要、正文、封面 `thumb_media_id` 等），未给的可选字段会被清空
4. **建**：`wechat_create_draft`，`articles[].thumb_media_id` 必填，否则微信报错
5. **核对排版**：`wechat_preview_url` 拿临时链接，在浏览器打开确认真实渲染
6. **清理**：`wechat_delete_draft`，不可恢复，调用前最好确认 `media_id`

## 行为约定

- 任何写操作（创建 / 更新 / 删除）都先说明将要改动哪篇草稿，得到确认再执行
- 不要循环重试写操作，失败时先读 `errcode`
- `media_id`、token 属于敏感信息，不要写进代码、提交记录或公开文档
- 取到正文 HTML 时可原样回传，不要自行改写微信内联样式
- 预览链接有时效，不要缓存后长期使用

## 错误码

| 错误 | 含义与处理 |
|---|---|
| HTTP 401 / `-32001` | token 无效或缺失，检查 `Authorization: Bearer` |
| HTTP 403 / `-32003` | 账户被禁用，去控制台启用 |
| `40013` | AppID 非法，重新填账户 |
| `40164` | 调用 IP 不在白名单，把控制台显示的出口 IP 加进微信后台 |
| `40007` | media_id 非法或草稿不存在 |
| `48001` | 接口无权限，通常是未认证账号调了发表/群发类接口 |

## 本地开发

```bash
cp config.example.ini config.ini   # 填 secure_entry / admin_password / secret_key
./start.sh start                   # 默认 http://127.0.0.1:8091
./start.sh stop
```

- 代码在 `app/`：`main.py` 路由与 MCP、`wechat.py` 微信接口、`accounts.py` 存储、`tools.py` 工具定义
- 工具定义只在 `app/tools.py` 维护，HTTP 服务与 stdio 桥接共用
- 配置与数据不提交：`config.ini`、`data/`、`run/` 都在 `.gitignore` 里
- 改完至少验证：`import app.main`、`sh -n start.sh`、`node --check web/app.js`，以及页面与 `/mcp` 的手工冒烟

## 边界

- 不实现发表（`freepublish`）、群发预览、素材库管理
- 不做账号托管授权，AppID / AppSecret 由使用者在控制台自行录入
