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

from app.core.config import ACTIVE_DEPENDENCY_GROUPS, get_settings  # noqa: E402
from app.llm.prompts import PromptAssetError, load_prompts  # noqa: E402
from app.routing.api_catalog import ApiCatalogError, load_api_catalog  # noqa: E402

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

    # IN-02：契约资产加载校验（Prompt 9 个、API 目录 12 个）
    try:
        prompts = load_prompts(settings.app_prompt_dir)
        print(f"[OK] Prompt 资产：{len(prompts.names())} 个")
    except PromptAssetError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    try:
        catalog = load_api_catalog(settings.app_api_catalog_dir)
        print(f"[OK] API 目录：{len(catalog)} 个（可见 {len(catalog.list_visible())} 个）")
    except ApiCatalogError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1

    try:
        settings.require_runtime_credentials(required=ACTIVE_DEPENDENCY_GROUPS)
        print("[OK] 运行凭据：DEEPSEEK_API_KEY/DEEPSEEK_BASE_URL、REDIS_URL 已配置")
    except ValueError as exc:
        print(f"[WARN] {exc}（IN-02 启动时需要）")
    print("[INFO] IN-02 依赖：DeepSeek + Redis（PG/MinIO/YMS 在 IN-03+ 接入）；本脚本不发起网络请求")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
