# wechat-publisher

为微信公众号打造的**草稿控制台 + MCP 服务**：把公众号的 AppID / AppSecret 交给它托管，就能在网页里管理草稿箱，并让 Codex / Trae / WorkBuddy 等智能体通过标准 MCP 协议直接读写草稿。

> 适合个人主体、未认证的订阅号：这类账号只能进草稿箱，不能用 `freepublish` 直接发表，本项目的定位正是"把草稿写进去，人工在后台点发表"。

## 功能

- **多账户管理**：只需填 AppID / AppSecret，昵称、头像、账号类型（订阅号 / 服务号）、主体类型、认证状态均从微信动态获取；支持启用 / 禁用 / 删除
- **一个账户一个 MCP token**：创建账户时生成 `mcp_access_token`，智能体凭 token 调用，账户之间互不影响
- **标准 MCP 接入**：`/mcp` 支持 Streamable HTTP（JSON-RPC 2.0），客户端直接填 `url` + `Authorization` 头即可，无需本地桥接
- **草稿全流程**：查询列表、读单篇（含正文）、新建、编辑、删除、取微信预览页临时链接
- **安全入口**：控制台登录页挂在自定义路径下，未登录访问根路径直接返回拦截页；管理接口全部要求会话
- **出口 IP 提示**：控制页显示服务器出口 IP，方便加进微信开发者平台的 API IP 白名单

## 目录结构

```
wechat-publisher/
├── app/               # 后端代码
│   ├── main.py        # FastAPI 入口：控制台页面、管理接口、MCP
│   ├── wechat.py      # 微信接口封装（token / 素材 / 草稿）
│   ├── accounts.py    # 账户存储与 MCP token
│   ├── settings.py    # 配置读取
│   └── mcp_bridge.py  # stdio 桥接，供只支持 command 的客户端
├── web/               # 控制台前端（原生 HTML/CSS/JS，无构建）
├── config.example.ini # 配置模板，复制成 config.ini 后修改
├── start.sh           # 启动 / 停止 / 状态
├── Dockerfile         # 容器镜像
├── docker-compose.yml # 容器编排（安全配置走环境变量）
└── requirements.txt   # Python 依赖
```

## 快速开始

```bash
git clone https://github.com/ChenRue/wechat-publisher.git
cd wechat-publisher

cp config.example.ini config.ini
# 修改 config.ini：secure_entry、admin_password、secret_key

./start.sh start      # 后台启动，默认 http://127.0.0.1:8091
./start.sh status     # 查看状态
./start.sh stop       # 停止
FOREGROUND=1 ./start.sh start   # 前台运行，交给 systemd / supervisor 托管
```

依赖：Python 3.9+、`fastapi`、`uvicorn`，见 `requirements.txt`。脚本默认用 `python3`，可用 `PYTHON=/path/to/python` 指定，缺依赖会自动安装。

可覆盖的环境变量：`PYTHON`、`HOST`、`PORT`、`WORKERS`（默认 2）、`TRUSTED_PROXIES`、`RUN_DIR`、`LOG_FILE`。日志与 pid 文件在 `run/` 下。

## Docker 部署

```bash
export WP_SECURE_ENTRY=your-entry
export WP_ADMIN_USER=admin
export WP_ADMIN_PASSWORD='强密码'
export WP_SECRET_KEY="$(openssl rand -hex 32)"

docker compose up -d --build
```

- 安全配置只从环境变量注入，容器内不挂载 `config.ini`
- 数据目录 `./data` 挂载进容器，账户与 token 缓存持久化
- 端口默认只绑定 `127.0.0.1:8091`，对外请走 Nginx / 反向代理
- 镜像内置健康检查，探测 `GET /mcp`

## 配置

`config.ini` 不入库，参考 `config.example.ini`。

| 配置项 | 说明 |
|---|---|
| `bind` / `port` | 监听地址与端口，默认 `127.0.0.1:8091` |
| `secure_entry` | 登录页路径，如 `wp-console`，登录地址为 `/<secure_entry>` |
| `admin_user` / `admin_password` | 控制台登录账户 |
| `secret_key` | 会话签名密钥，至少 16 位随机字符 |
| `session_ttl` | 会话有效期（秒），默认 12 小时 |
| `data_dir` | 账户、token 缓存、调用日志的存放目录 |
| `max_drafts` | 查询草稿时最多扫描的条数，默认 200 |

安全项支持环境变量覆盖：`WP_SECURE_ENTRY`、`WP_ADMIN_USER`、`WP_ADMIN_PASSWORD`、`WP_SECRET_KEY`，优先级高于配置文件，均无代码内默认值，缺失即拒绝启动。

## 使用

1. 打开 `http://<host>:<port>/<secure_entry>` 登录（默认账户 `admin`，密码在 `config.ini`）
2. 登录后进入 `/` 控制台：右上「新建账户」填公众号 AppID / AppSecret
3. 创建成功后复制该账户的 `mcp_access_token`（同时缓存到浏览器本地）
4. 把控制页显示的出口 IP 加入微信开发者平台 → 基本配置 → IP 白名单，否则调用会报 `40164`
5. 点「复制 Codex / Trae / WorkBuddy」，把配置贴进对应客户端

## MCP 接入

`/mcp` 是标准 MCP 服务，鉴权用请求头：

```json
{
  "mcpServers": {
    "wechat-publisher": {
      "url": "http://127.0.0.1:8091/mcp",
      "headers": { "Authorization": "Bearer <mcp_access_token>" },
      "disabled": false
    }
  }
}
```

提供的工具：

| 工具 | 说明 |
|---|---|
| `wechat_list_drafts` | 查询全部草稿，`with_content` 控制是否带正文 |
| `wechat_get_draft` | 查单篇，含正文与临时预览链接 |
| `wechat_create_draft` | 新建草稿，`articles` 结构同微信 `draft/add` |
| `wechat_update_draft` | 编辑草稿，字段全量覆盖 |
| `wechat_delete_draft` | 删除草稿，不可恢复 |
| `wechat_preview_url` | 取微信预览页临时链接（会过期） |

只支持 `command` 的客户端可改用 `mcp_bridge.py`，token 走环境变量：

```json
{
  "mcpServers": {
    "wechat-publisher": {
      "command": "/path/to/python",
      "args": ["/path/to/wechat-publisher/app/mcp_bridge.py"],
      "env": { "WECHAT_MCP_TOKEN": "<mcp_access_token>", "WECHAT_MCP_URL": "http://127.0.0.1:8091/mcp" }
    }
  }
}
```

## HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 控制台，未登录返回拦截页 |
| GET | `/<secure_entry>/` | 登录页 |
| POST | `/api/login` · `/api/logout` | 登录 / 退出 |
| GET | `/api/me` | 当前会话 |
| GET / POST | `/api/accounts` | 账户列表 / 新建 |
| DELETE | `/api/accounts/{id}` | 删除账户 |
| POST | `/api/accounts/{id}/enabled` | 启用 / 禁用 |
| GET | `/api/server-info` | 入口、出口 IP、端口 |
| POST | `/mcp` | MCP（JSON-RPC）与旧版 JSON 调用 |

## 部署建议

- 监听 `127.0.0.1`，由 Nginx 反代并配 HTTPS，转发 `X-Forwarded-Proto`（会话 cookie 会自动加 `Secure`）
- 一个域名一个独立 Nginx 配置文件，不要与其他站点混在一起
- 上线前务必修改 `secure_entry`、`admin_password`、`secret_key`
- `config.ini` 与 `data/` 已在 `.gitignore` 中，不要提交；`data/accounts.json` 明文存 AppSecret 与 token，注意目录权限

## 已知限制

- 个人主体 / 未认证账号只能用草稿箱接口，`freepublish` 会返回 `48001 api unauthorized`
- 群发预览（`message/mass/preview`）同样需要认证能力，个人号不可用
- 草稿临时预览链接会随 `draft/batchget` 刷新，有时效，不适合长期保存
- 自定义菜单、素材库等接口未接入
