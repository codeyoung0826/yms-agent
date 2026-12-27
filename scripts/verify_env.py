"""环境与配置自检（不连接 PG/Redis/MinIO/模型）。

运行：
    conda activate yms_agent
    python scripts/verify_env.py
"""

from __future__ import annotations

import importlib.metadata as metadata
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.core.config import get_settings  # noqa: E402

_REQUIRED_PACKAGES = (
    "fastapi",
    "uvicorn",
    "pydantic",
    "pydantic-settings",
    "httpx",
    "orjson",
    "openai",
    "redis",
    "sqlalchemy",
    "asyncpg",
    "alembic",
    "pgvector",
    "boto3",
    "tenacity",
    "apscheduler",
)

_ASSET_DIRS = (
    "app_prompt_dir",
    "app_api_catalog_dir",
    "app_term_dir",
    "app_dashboard_template_dir",
)


def main() -> int:
    try:
        settings = get_settings()
    except Exception as exc:  # noqa: BLE001 - 配置错误直接给出原因
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    print("[OK] 配置校验通过")
    print(json.dumps(settings.safe_summary(), ensure_ascii=False, indent=2))

    missing_packages: list[str] = []
    for name in _REQUIRED_PACKAGES:
        try:
            version = metadata.version(name)
        except metadata.PackageNotFoundError:
            missing_packages.append(name)
        else:
            print(f"[OK] {name}=={version}")
    if missing_packages:
        print(f"[FAIL] 缺少依赖：{', '.join(missing_packages)}", file=sys.stderr)
        return 1

    for field_name in _ASSET_DIRS:
        path = getattr(settings, field_name)
        if path.exists():
            print(f"[OK] {field_name}={path}")
        else:
            print(f"[WARN] 契约资产目录不存在：{field_name}={path}")

    print("[INFO] IN-01 不连接外部依赖；PG/Redis/MinIO/LLM 检查在后续迭代接入")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
