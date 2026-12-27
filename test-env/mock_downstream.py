"""
YMS 下游 API 本地 Mock 服务。

用途：
- 为 Python 重构提供 12 个下游接口的契约联调环境；
- 支持延迟、500、超时三种故障注入；
- 返回合成数据，仅用于流程/契约测试，不用于准确率/性能验收。

运行：
    pip install -r requirements.txt
    uvicorn mock_downstream:app --host 127.0.0.1 --port 8080

环境变量：
    MOCK_DELAY_MS=0        # 每个请求延迟毫秒
    MOCK_FAIL_MODE=        # 空 / 500 / timeout
    MOCK_REQUIRE_AUTH=0    # 1 时要求 Authorization
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("mock-downstream")

app = FastAPI(title="YMS Mock Downstream", version="0.1.0")

DELAY_MS = int(os.getenv("MOCK_DELAY_MS", "0"))
FAIL_MODE = os.getenv("MOCK_FAIL_MODE", "").strip().lower()
REQUIRE_AUTH = os.getenv("MOCK_REQUIRE_AUTH", "0") == "1"

STDF_RECORDS: list[dict[str, Any]] = [
    {
        "stdfSeq": 1,
        "lotId": "N20L28",
        "subLotId": "01",
        "waferId": "W01",
        "deviceName": "DEV-A",
        "programName": "CP1",
        "testCount": 1200,
        "eventDay": "2026-12-01",
        "productNo": "P-001",
        "machineNo": "T01",
        "temperature": "25C",
        "osat": "OSAT-A",
    },
    {
        "stdfSeq": 2,
        "lotId": "N20L28",
        "subLotId": "01",
        "waferId": "W02",
        "deviceName": "DEV-A",
        "programName": "CP1",
        "testCount": 1180,
        "eventDay": "2026-12-01",
        "productNo": "P-001",
        "machineNo": "T01",
        "temperature": "25C",
        "osat": "OSAT-A",
    },
    {
        "stdfSeq": 3,
        "lotId": "N20L29",
        "subLotId": "01",
        "waferId": "W01",
        "deviceName": "DEV-B",
        "programName": "CP2",
        "testCount": 1500,
        "eventDay": "2026-12-02",
        "productNo": "P-002",
        "machineNo": "T02",
        "temperature": "25C",
        "osat": "OSAT-A",
    },
]

TEST_ITEMS: list[dict[str, Any]] = [
    {"testItemId": 1, "testId": 1, "testNo": 1, "testName": "VDD"},
    {"testItemId": 2, "testId": 2, "testNo": 2, "testName": "IDD"},
    {"testItemId": 3, "testId": 3, "testNo": 3, "testName": "FREQ"},
]

DATASETS: list[dict[str, Any]] = [
    {"id": 9001, "searchPoolName": "mock-dataset", "datasetName": "mock-dataset"},
]


def ok(body: Any = None, message: str = "ok") -> dict[str, Any]:
    return {"result": {"code": 200, "message": message}, "body": body}


@app.middleware("http")
async def inject_failure(request: Request, call_next):
    if DELAY_MS > 0:
        await asyncio.sleep(DELAY_MS / 1000)
    if REQUIRE_AUTH and not request.headers.get("Authorization"):
        return JSONResponse(
            {"result": {"code": 401, "message": "missing Authorization"}},
            status_code=401,
        )
    if FAIL_MODE == "500":
        return JSONResponse(
            {"result": {"code": 500, "message": "mock downstream failure"}},
            status_code=500,
        )
    if FAIL_MODE == "timeout":
        await asyncio.sleep(60)
    return await call_next(request)


@app.get("/health")
async def health():
    return {"status": "ok", "failMode": FAIL_MODE or "none", "delayMs": DELAY_MS}


@app.post("/yms/stdf/stdfLotInfor/list")
async def stdf_lot_info_list(request: Request):
    body = await request.json() if await request.body() else {}
    current = int(body.get("current", 1) or 1)
    size = int(body.get("size", 10) or 10)
    size = max(1, min(size, 1000))
    start = (max(1, current) - 1) * size
    page = STDF_RECORDS[start : start + size]
    log.info("stdfLotInforList current=%s size=%s page=%s", current, size, len(page))
    return ok({"total": len(STDF_RECORDS), "records": page})


@app.post("/yms/stdf/fileSearch/list")
async def file_search_list(request: Request):
    body = await request.json() if await request.body() else {}
    name = (body.get("searchPoolName") or "").strip()
    rows = DATASETS if not name else [d for d in DATASETS if d["searchPoolName"] == name]
    return ok({"total": len(rows), "records": rows})


@app.get("/yms/stdf/fileSearch/info/{dataset_id}")
async def file_search_info(dataset_id: int):
    return ok(
        {
            "id": dataset_id,
            "searchPoolName": "mock-dataset",
            "details": STDF_RECORDS,
        }
    )


@app.post("/yms/stdf/fileSearch/save")
async def file_search_save(request: Request):
    body = await request.json() if await request.body() else {}
    dataset_id = int(body.get("id") or 9001)
    name = body.get("searchPoolName") or "mock-dataset"
    details = body.get("details") or []
    log.info("fileSearchSave id=%s name=%s details=%s", dataset_id, name, len(details))
    return ok({"id": dataset_id, "searchPoolName": name, "recordCount": len(details)})


@app.post("/yms/analysis/filter/filterCondition")
async def filter_condition():
    return ok(
        {
            "sbin": [{"code": "1", "name": "Pass"}],
            "hbin": [{"code": "1", "name": "Pass"}],
            "sites": [0, 1, 2, 3],
        }
    )


@app.post("/yms/analysis/filter/testItem")
async def filter_test_item(request: Request):
    body = await request.json() if await request.body() else {}
    log.info("filterTestItem searchId=%s", body.get("searchId"))
    return ok({"total": len(TEST_ITEMS), "records": TEST_ITEMS})


@app.post("/yms/analysis/yield/stackedBarChart")
async def yield_stacked_bar_chart():
    return ok(
        {
            "groups": [
                {
                    "groupByKey": "LOT_A",
                    "binDataMap": {"1": 95.0, "2": 3.0, "3": 2.0},
                },
                {
                    "groupByKey": "LOT_B",
                    "binDataMap": {"1": 93.0, "2": 4.0, "3": 3.0},
                },
            ],
            "binInfoList": [
                {"binNo": "1", "binName": "Pass"},
                {"binNo": "2", "binName": "Fail-A"},
                {"binNo": "3", "binName": "Fail-B"},
            ],
        }
    )


@app.post("/yms/analysis/yield/boxPlot")
async def yield_box_plot():
    return ok(
        {
            "groups": [
                {"groupByKey": "LOT_A", "lower": 90, "q1": 93, "median": 95, "q3": 97, "upper": 99},
                {"groupByKey": "LOT_B", "lower": 88, "q1": 91, "median": 93, "q3": 95, "upper": 98},
            ]
        }
    )


@app.post("/yms/analysis/yield/export")
async def yield_export():
    # 仅用于验证文件响应链路；内容不是有效 xlsx。
    content = b"MOCK-XLSX-DO-NOT-OPEN"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="mock-yield.xlsx"'},
    )


@app.post("/yms/sys/dashboard/save")
async def dashboard_save(request: Request):
    body = await request.json() if await request.body() else {}
    name = body.get("dashboardName") or "mock-dashboard"
    log.info("dashboardSave name=%s layoutLen=%s", name, len(str(body.get("layout") or "")))
    return ok({"id": 5001, "dashboardName": name})


@app.get("/yms/sys/dashboard/detail/{dashboard_id}")
async def dashboard_detail(dashboard_id: int):
    return ok(
        {
            "id": dashboard_id,
            "dashboardName": "mock-dashboard",
            "layout": '{"draggableItems":[],"pageAllData":{"dataSet":{}}}',
            "dashboardType": 0,
            "valid": True,
        }
    )


@app.post("/yms/sys/dashboard/update")
async def dashboard_update(request: Request):
    body = await request.json() if await request.body() else {}
    log.info("dashboardUpdate id=%s", body.get("id"))
    return ok({"id": body.get("id") or 5001, "dashboardName": body.get("dashboardName")})
