"""``python -m app`` 入口：按配置启动单进程 Uvicorn。"""

from __future__ import annotations

import argparse
import sys

import uvicorn

from app.core.config import ACTIVE_DEPENDENCY_GROUPS, get_settings
from app.llm.prompts import load_prompts
from app.routing.api_catalog import load_api_catalog


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app", description="启动 yms-agent（单实例、workers=1）")
    parser.add_argument("--reload", action="store_true", help="本地热重载（生产禁用）")
    args = parser.parse_args(argv)

    try:
        settings = get_settings()
        settings.require_runtime_credentials(required=ACTIVE_DEPENDENCY_GROUPS)
        # 契约资产缺失属启动失败（技术方案 2.4），提前校验以便给出可读的 [FATAL] 信息
        load_prompts(settings.app_prompt_dir)
        load_api_catalog(settings.app_api_catalog_dir)
    except Exception as exc:  # noqa: BLE001 - 配置/资产错误友好退出，不进入半可用状态
        print(f"[FATAL] {exc}", file=sys.stderr)
        raise SystemExit(2) from exc

    uvicorn.run(
        "app.main:app",
        host=settings.app_host,
        port=settings.app_port,
        workers=1,
        reload=args.reload,
        log_config=None,
        access_log=False,
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
        timeout_graceful_shutdown=20,
    )


if __name__ == "__main__":
    main()
