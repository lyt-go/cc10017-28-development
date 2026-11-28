"""测绘交付包专用接口：成图记录登记、幂等制备打包和现场成图资料下载。

通用查询/登记/动作仍走 /api/{module} 资源路由；本路由只补充领域专用端点，
必须先于通用资源路由注册，避免 /api/{module}/{entry_id} 抢占 /plottings 等路径。
"""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

from app.schemas import PlottingPayload, PreparePayload
from app.services import service_for
from app.services.survey_delivery import SurveyDeliveryService

router = APIRouter(prefix="/api/survey_delivery", tags=["测绘交付包"])


def _service() -> SurveyDeliveryService:
    service = service_for("survey_delivery")
    assert isinstance(service, SurveyDeliveryService)
    return service


@router.get("/plottings")
def list_plottings(
    剖面编号: str | None = Query(default=None, description="按剖面编号过滤成图记录"),
) -> dict[str, object]:
    """成图记录列表：每次成图一个批次，批次内容不可改。"""
    items = _service().list_plottings(剖面编号)
    return {"items": items, "total": len(items)}


@router.post("/plottings")
def register_plotting(payload: PlottingPayload) -> dict[str, object]:
    """登记成图：首次成图选定同项目端点；补测高程核验后整图重出新批次。"""
    session, message = _service().register_plotting(
        profile_code=payload.剖面编号.strip(),
        supplementary=payload.补测高程,
        endpoints=payload.端点清单,
        verifier=payload.核验人,
        basis=payload.依据说明,
    )
    return {"ok": session is not None, "message": message, "entry": session}


@router.post("/prepare")
def prepare_package(payload: PreparePayload) -> dict[str, object]:
    """制备交付包（幂等）：同剖面同批次重复制备返回原交付编号和端点范围。"""
    package, message = _service().prepare_package(
        profile_code=payload.剖面编号.strip(),
        batch_no=(payload.成图批次 or "").strip() or None,
        receiver=payload.接收人,
        remark=payload.备注说明 or "",
    )
    return {"ok": package is not None, "message": message, "entry": package}


@router.get("/{entry_id}/sheet")
def delivery_sheet(entry_id: int) -> StreamingResponse:
    """成图资料：剖面正文和端点清单（坐标+高程）出自同一次成图，供现场复核。"""
    service = _service()
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"测绘交付包 {entry_id} 不存在或已归档")
    body = entry.get("剖面正文") or {}
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["测绘交付包成图资料"])
    writer.writerow(["交付编号", entry.get("交付编号", "")])
    writer.writerow(["交付包状态", entry.get("status", "")])
    writer.writerow(["接收人", entry.get("接收人", "")])
    writer.writerow(["签收时间", entry.get("签收时间", "")])
    writer.writerow([])
    writer.writerow(["剖面正文", f"成图批次：{entry.get('成图批次', '')}"])
    for key in ("剖面编号", "所属项目", "剖面起点", "剖面终点",
                "水平比例尺", "垂直比例尺", "编绘人"):
        writer.writerow([key, body.get(key, "")])
    writer.writerow([])
    writer.writerow(["端点清单", "与剖面正文同一次成图，未选点不随包输出"])
    writer.writerow(["测点编号", "对应部位", "坐标X(m)", "坐标Y(m)", "高程(m)", "成图批次"])
    for ep in entry.get("端点清单") or []:
        writer.writerow([
            ep.get("测点编号", ""), ep.get("对应部位", ""),
            ep.get("坐标X(m)", ""), ep.get("坐标Y(m)", ""),
            ep.get("高程(m)", ""), ep.get("成图批次", ""),
        ])
    filename = str(entry.get("交付编号") or f"survey-delivery-{entry_id}")
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )
