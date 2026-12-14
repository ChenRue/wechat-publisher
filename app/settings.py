"""
@filename: settings.py
配置读取：key=value 形式的 config.ini，与 wechat-publisher 保持同一套格式。
"""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # 项目根目录
CONFIG_PATH = BASE_DIR / "config.ini"


def load_config(path=CONFIG_PATH):
    """读取 key=value 配置，忽略 # ; 注释行。"""
    cfg = {}
    p = Path(path)
    if not p.exists():
        return cfg
    for raw in p.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line[0] in "#;":
            continue
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        cfg[key.strip()] = val.strip()
    return cfg


def resolve_path(raw, default):
    """相对项目根解析路径；空值走默认。"""
    value = (raw or "").strip() or default
    p = Path(value)
    return p if p.is_absolute() else (BASE_DIR / p)
