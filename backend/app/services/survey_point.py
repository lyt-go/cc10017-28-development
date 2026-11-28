"""测绘布点领域服务"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.survey_delivery import signed_delivery_for_point
from app.store import store


class SurveyPointService(BaseModuleService):
    MODULE = "survey_point"
    ENTITY = "测点档案"
    LIST_FIELDS = ["测点编号", "所属项目", "坐标X(m)", "坐标Y(m)", "高程(m)", "测点类型", "布设人", "备注说明"]
    REQUIRED_FIELDS = ["测点编号", "所属项目", "坐标X(m)"]
    STATUS_ORDER = ["待布设", "已布设", "已复测", "待返场", "已废弃"]
    ACTION_RULES = {"确认测点": "已布设", "复测坐标": "已复测", "标记返场": "待返场", "废弃测点": "已废弃"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action not in ("复测坐标", "标记返场"):
            return super().run_action(entry_id, action)
        # 复测/返场是放样核验接口：只关联已签收交付包采用的端点，
        # 未采用点保持原状态不动。
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        code = str(entry.get("测点编号", ""))
        package = signed_delivery_for_point(code)
        if package is None:
            return None, f"测点{code}未随已签收的测绘交付包交付，不能{action}，保持原状态"
        target = self.ACTION_RULES[action]
        delivery_no = str(package.get("交付编号", ""))
        batch_no = str(package.get("成图批次", ""))
        if entry.get("status") == target and entry.get("关联交付编号") == delivery_no:
            return entry, f"测点{code}已按交付包{delivery_no}{action}，重复操作不改动"
        entry["status"] = target
        entry["pending"] = target != self.STATUS_ORDER[-1]
        entry["abnormal"] = False
        entry["关联交付编号"] = delivery_no
        entry["关联成图批次"] = batch_no
        if action == "标记返场":
            entry["返场说明"] = "放样核验需返场，具体测点留待下一班"
            return entry, f"测点{code}已标记返场，留待下一班（依据交付包{delivery_no}）"
        return entry, f"测点{code}已复测坐标（依据交付包{delivery_no}，成图批次{batch_no}）"
