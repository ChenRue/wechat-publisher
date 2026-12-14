"""
@filename: accounts.py
多账户存储：一个账户 = 一套公众号 AppID/AppSecret + 一个 MCP token + 启停状态。

落盘为 data/accounts.json，写入走临时文件 + 原子替换，读改写全程加锁。
明文存储 AppSecret 与 token：本工具定位是自建内网控制台，不做密钥托管。
"""

import json
import secrets
import threading
import time
import uuid
from pathlib import Path

_LOCK = threading.Lock()


def now_ts():
    return int(time.time())


class AccountStore:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "accounts.json"

    # ---------- 读写 ----------

    def _read(self):
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"version": 1, "accounts": []}
        if not isinstance(raw, dict):
            return {"version": 1, "accounts": []}
        raw.setdefault("accounts", [])
        return raw

    def _write(self, data):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # ---------- 查询 ----------

    def list(self):
        with _LOCK:
            return self._read()["accounts"]

    def get(self, account_id):
        for acc in self.list():
            if acc.get("id") == account_id:
                return acc
        return None

    def find_by_token(self, token):
        if not token:
            return None
        for acc in self.list():
            if acc.get("token") == token:
                return acc
        return None

    def find_by_appid(self, appid):
        for acc in self.list():
            if acc.get("appid") == appid:
                return acc
        return None

    # ---------- 变更 ----------

    def create(self, appid, appsecret, profile=None):
        """新建账户并生成唯一 mcp_access_token。AppID 不允许重复。

        profile 是 account/getaccountbasicinfo 解析出来的公开资料，
        昵称从这里来；拿不到就退回 AppID 后 6 位。
        """
        appid = (appid or "").strip()
        appsecret = (appsecret or "").strip()
        if not appid or not appsecret:
            raise ValueError("AppID 和 AppSecret 都不能为空")

        profile = profile or {}
        with _LOCK:
            data = self._read()
            for acc in data["accounts"]:
                if acc.get("appid") == appid:
                    raise ValueError("这个 AppID 已经创建过账户了")

            account = {
                "id": uuid.uuid4().hex[:12],
                "name": profile.get("nickname") or appid[-6:],
                "appid": appid,
                "appsecret": appsecret,
                "token": secrets.token_urlsafe(32),
                "enabled": True,
                "created_at": now_ts(),
                "last_used_at": 0,
            }
            account.update(profile)
            data["accounts"].append(account)
            self._write(data)
            return account

    def update_profile(self, account_id, profile):
        with _LOCK:
            data = self._read()
            for acc in data["accounts"]:
                if acc.get("id") == account_id:
                    acc.update(profile or {})
                    if profile and profile.get("nickname"):
                        acc["name"] = profile["nickname"]
                    self._write(data)
                    return acc
        return None

    def delete(self, account_id):
        with _LOCK:
            data = self._read()
            before = len(data["accounts"])
            data["accounts"] = [a for a in data["accounts"] if a.get("id") != account_id]
            if len(data["accounts"]) == before:
                return False
            self._write(data)
            return True

    def set_enabled(self, account_id, enabled):
        with _LOCK:
            data = self._read()
            for acc in data["accounts"]:
                if acc.get("id") == account_id:
                    acc["enabled"] = bool(enabled)
                    self._write(data)
                    return acc
        return None

    def rotate_token(self, account_id):
        """重置 token：旧 token 立即失效。"""
        with _LOCK:
            data = self._read()
            for acc in data["accounts"]:
                if acc.get("id") == account_id:
                    acc["token"] = secrets.token_urlsafe(32)
                    self._write(data)
                    return acc
        return None

    def touch(self, account_id):
        """记录最近一次 MCP 调用时间。"""
        with _LOCK:
            data = self._read()
            for acc in data["accounts"]:
                if acc.get("id") == account_id:
                    acc["last_used_at"] = now_ts()
                    self._write(data)
                    return
