#!/bin/sh
# 生产环境启动脚本
# 用法：./start.sh [start|stop|restart|status]
#
# 可用环境变量覆盖：
#   PYTHON            Python 解释器，默认 python3
#   HOST / PORT       监听地址与端口，默认取 config.ini 的 bind / port
#   WORKERS           uvicorn 进程数，默认 2
#   TRUSTED_PROXIES   信任的反代 IP，默认 *
#   RUN_DIR / LOG_FILE 运行时目录与日志文件，默认 run/

set -e
cd "$(dirname "$0")"

APP_NAME=wechat-publisher
PYTHON="${PYTHON:-python3}"

read_conf() {
	sed -n "s/^$1=//p" config.ini 2>/dev/null | head -1 | tr -d ' \r'
}

HOST="${HOST:-$(read_conf bind)}"
[ -n "$HOST" ] || HOST=127.0.0.1
PORT="${PORT:-$(read_conf port)}"
[ -n "$PORT" ] || PORT=8091
WORKERS="${WORKERS:-2}"
TRUSTED_PROXIES="${TRUSTED_PROXIES:-*}"
RUN_DIR="${RUN_DIR:-run}"
PID_FILE="$RUN_DIR/app.pid"
LOG_FILE="${LOG_FILE:-$RUN_DIR/app.log}"

running_pid() {
	[ -f "$PID_FILE" ] || return 1
	PID=$(cat "$PID_FILE" 2>/dev/null)
	[ -n "$PID" ] || return 1
	kill -0 "$PID" 2>/dev/null || return 1
	echo "$PID"
}

start() {
	mkdir -p "$RUN_DIR"
	PID=$(running_pid) && { echo "$APP_NAME 已在运行（PID: $PID）"; return 0; }

	command -v "$PYTHON" >/dev/null 2>&1 || {
		echo "找不到 Python：$PYTHON，可用 PYTHON=/path/to/python 指定" >&2
		exit 1
	}
	if ! "$PYTHON" -c "import fastapi, uvicorn" >/dev/null 2>&1; then
		echo "缺少依赖，按 requirements.txt 安装 ..."
		"$PYTHON" -m pip install -q -r requirements.txt
	fi

	echo "$APP_NAME 启动 http://$HOST:$PORT（workers: $WORKERS）"
	if [ "${FOREGROUND:-0}" = "1" ]; then
		# 前台运行，交给 systemd / supervisor / docker 托管
		exec "$PYTHON" -m uvicorn app.main:app \
			--host "$HOST" --port "$PORT" --workers "$WORKERS" \
			--proxy-headers --forwarded-allow-ips="$TRUSTED_PROXIES"
	fi
	nohup "$PYTHON" -m uvicorn app.main:app \
		--host "$HOST" --port "$PORT" --workers "$WORKERS" \
		--proxy-headers --forwarded-allow-ips="$TRUSTED_PROXIES" \
		>>"$LOG_FILE" 2>&1 </dev/null &
	echo $! >"$PID_FILE"
	echo "PID: $!，日志: $LOG_FILE"
}

stop() {
	PID=$(running_pid) || { rm -f "$PID_FILE"; echo "$APP_NAME 未在运行"; return 0; }
	kill "$PID" 2>/dev/null || true
	i=0
	while [ $i -lt 20 ] && kill -0 "$PID" 2>/dev/null; do
		i=$((i + 1))
		sleep 0.5
	done
	kill -0 "$PID" 2>/dev/null && kill -9 "$PID" 2>/dev/null || true
	rm -f "$PID_FILE"
	echo "已停止（PID: $PID）"
}

status() {
	PID=$(running_pid) || { echo "$APP_NAME 未在运行"; return 1; }
	echo "$APP_NAME 运行中（PID: $PID，端口: $PORT）"
}

case "${1:-start}" in
	start) start ;;
	stop) stop ;;
	restart) stop; start ;;
	status) status ;;
	*)
		echo "用法：$0 [start|stop|restart|status]" >&2
		exit 1
		;;
esac
