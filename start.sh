#!/bin/sh
# wechat-publisher-1 快速启动：固定使用 /Users/chenrui/.venv 环境
# 用法：./start.sh        启动
#       ./start.sh stop   停止

set -e
cd "$(dirname "$0")"

PY=/Users/chenrui/.venv/bin/python

PORT=$(sed -n 's/^port=//p' config.ini | head -1 | tr -d ' \r')
[ -n "$PORT" ] || PORT=8091

if [ "$1" = "stop" ]; then
	PIDS=$(lsof -ti tcp:"$PORT" 2>/dev/null || true)
	if [ -z "$PIDS" ]; then
		echo "端口 $PORT 没有进程在跑"
	else
		echo "$PIDS" | xargs kill
		echo "已停止（PID: $(echo $PIDS)）"
	fi
	exit 0
fi

[ -x "$PY" ] || { echo "找不到虚拟环境：$PY"; exit 1; }

if ! "$PY" -c "import fastapi, uvicorn" >/dev/null 2>&1; then
	echo "虚拟环境缺依赖，正在安装 fastapi / uvicorn ..."
	"$PY" -m pip install -q fastapi uvicorn
fi

if lsof -ti tcp:"$PORT" >/dev/null 2>&1; then
	echo "端口 $PORT 已被占用（PID: $(lsof -ti tcp:"$PORT" | tr '\n' ' ')）"
	echo "先执行 ./start.sh stop 再启动"
	exit 1
fi

ENTRY=$(sed -n 's/^secure_entry=//p' config.ini | head -1 | tr -d ' \r')
[ -n "$ENTRY" ] || ENTRY=wp-console

echo "启动 http://127.0.0.1:$PORT/$ENTRY"
exec "$PY" main.py
