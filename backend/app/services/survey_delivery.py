"""测绘交付包领域服务：按同一次成图制备剖面交付包，签收后支撑现场放样核验。

业务规则：
- 成图记录按批次管理，批次内容不可改；补测高程核验后整图重出新批次，
  不能只把一端替换为补测高程。
- 交付包的剖面正文和端点清单必须出自同一次成图（同一成图批次），
  提交交接和签收回执前都会校验，混批次的包不能流向现场。
- 只随包交付用于本条剖面的同项目端点，未选点不得被顺便输出。
- 制备打包幂等：同一剖面同一批次重复制备返回原交付编号和已确认端点范围；
  已存在更新批次时，不允许再按旧批次新制备交付包。
- 签收回执幂等：交接中断重试不改动交付编号、端点范围和签收时间。
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Any

from app.seed import SEED_PROFILE_PLOTTINGS
from app.services.base import BaseModuleService
from app.store import store

POINT_MODULE = "survey_point"
PROFILE_MODULE = "profile_section"
DELIVERY_MODULE = "survey_delivery"

PROFILE_BODY_KEYS = ["剖面编号", "所属项目", "剖面起点", "剖面终点",
                     "水平比例尺", "垂直比例尺", "编绘人"]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _strip_batch(endpoint: dict[str, Any]) -> dict[str, Any]:
    """去掉端点上的成图批次标签，用于和成图记录逐点比对。"""
    return {key: value for key, value in endpoint.items() if key != "成图批次"}


def signed_delivery_for_point(point_code: str) -> dict[str, Any] | None:
    """返回最近一次签收的、端点清单包含该测点的交付包，供测点复测/返场关联。"""
    signed = [
        row for row in store.rows(DELIVERY_MODULE)
        if row.get("status") == "已签收"
        and any(ep.get("测点编号") == point_code for ep in row.get("端点清单") or [])
    ]
    if not signed:
        return None
    return max(signed, key=lambda row: int(row.get("id", 0)))


class SurveyDeliveryService(BaseModuleService):
    MODULE = DELIVERY_MODULE
    ENTITY = "测绘交付包"
    LIST_FIELDS = ["交付编号", "所属项目", "剖面编号", "成图批次", "剖面起点", "剖面终点",
                   "起点高程(m)", "终点高程(m)", "接收人", "备注说明"]
    REQUIRED_FIELDS = ["剖面编号", "接收人"]
    STATUS_ORDER = ["制备中", "待交接", "已签收", "已作废"]
    ACTION_RULES = {"提交交接": "待交接", "签收回执": "已签收", "作废交付包": "已作废"}
    NEGATIVE_ACTIONS = ["作废交付包"]
    TRANSITIONS = {
        "制备中": {"提交交接", "作废交付包"},
        "待交接": {"签收回执", "作废交付包"},
    }

    def __init__(self) -> None:
        # 成图记录是交付包的一致性基准，由本服务按批次维护
        self._plottings: list[dict[str, Any]] = deepcopy(SEED_PROFILE_PLOTTINGS)

    # ---------- 成图记录 ----------

    def list_plottings(self, profile_code: str | None = None) -> list[dict[str, Any]]:
        sessions = [dict(session) for session in self._plottings]
        if profile_code:
            sessions = [s for s in sessions if s.get("剖面编号") == profile_code]
        return sessions

    def get_plotting(self, batch_no: str) -> dict[str, Any] | None:
        for session in self._plottings:
            if session.get("批次号") == batch_no:
                return session
        return None

    def latest_plotting(self, profile_code: str) -> dict[str, Any] | None:
        for session in reversed(self._plottings):
            if session.get("剖面编号") == profile_code and session.get("状态") == "有效":
                return session
        return None

    def register_plotting(
        self,
        *,
        profile_code: str,
        supplementary: dict[str, str] | None = None,
        endpoints: list[dict[str, str]] | None = None,
        verifier: str = "",
        basis: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """登记一次成图：首次成图选定同项目端点，补测高程核验后整图重出批次。"""
        profile = self._find_profile(profile_code)
        if profile is None:
            return None, f"剖面{profile_code}不存在，不能成图"
        if not verifier.strip():
            return None, "入图高程必须经核验人核验后才能成图"
        project = str(profile.get("所属项目", ""))
        supplementary = {str(k).strip(): v for k, v in (supplementary or {}).items()}
        current = self.latest_plotting(profile_code)
        if current is None:
            if not endpoints:
                return None, "首次成图必须选定用于该剖面的同项目端点"
            if supplementary:
                return None, "首次成图请直接在端点清单中给出核验高程"
            scope, error = self._build_initial_scope(endpoints, project)
            if error:
                return None, error
        else:
            if endpoints:
                return None, "端点范围沿用上一批次成图，不能重新选点"
            if not supplementary:
                return None, "请提交需要替换的补测高程"
            scope = [dict(ep) for ep in current["端点清单"]]
            in_scope = {ep["测点编号"] for ep in scope}
            for code, elevation in supplementary.items():
                if code not in in_scope:
                    return None, f"测点{code}不在剖面{profile_code}的端点范围内，不能补测入图"
                if not str(elevation).strip():
                    return None, f"测点{code}的补测高程为空，不能入图"
            for ep in scope:
                if ep["测点编号"] in supplementary:
                    ep["高程(m)"] = str(supplementary[ep["测点编号"]]).strip()
        seq = sum(1 for s in self._plottings if s.get("剖面编号") == profile_code) + 1
        session = {
            "批次号": f"CT-{profile_code}-{seq:03d}",
            "剖面编号": profile_code,
            "所属项目": project,
            "剖面正文": self._profile_body(profile),
            "端点清单": scope,
            "成图依据": basis.strip() or ("补测高程核验后重新成图" if current else "首次成图"),
            "核验人": verifier.strip(),
            "成图时间": _now(),
            "状态": "有效",
        }
        for old in self._plottings:
            if old.get("剖面编号") == profile_code and old.get("状态") == "有效":
                old["状态"] = "历史"
        self._plottings.append(session)
        return dict(session), f"已按核验高程成图：{session['批次号']}"

    # ---------- 交付包 ----------

    def prepare_package(
        self,
        *,
        profile_code: str,
        batch_no: str | None = None,
        receiver: str = "",
        remark: str = "",
    ) -> tuple[dict[str, Any] | None, str]:
        """按成图批次制备交付包；同剖面同批次重复制备返回原包（幂等）。"""
        profile = self._find_profile(profile_code)
        if profile is None:
            return None, f"剖面{profile_code}不存在，不能制备交付包"
        if not receiver.strip():
            return None, "接收人不能为空"
        if batch_no:
            session = self.get_plotting(batch_no)
            if session is None or session.get("剖面编号") != profile_code:
                return None, f"成图批次{batch_no or '（空）'}不属于剖面{profile_code}"
        else:
            session = self.latest_plotting(profile_code)
            if session is None:
                return None, f"剖面{profile_code}尚无成图记录，不能制备交付包"
        existing = self._find_package(profile_code, session["批次号"])
        if existing is not None:
            return existing, (f"交付包{existing['交付编号']}已存在，"
                              f"交付编号与已确认端点范围不变")
        latest = self.latest_plotting(profile_code)
        if latest is not None and session["批次号"] != latest["批次号"]:
            return None, (f"已存在更新的成图批次{latest['批次号']}，"
                          f"请按最新成图制备交付包")
        batch = session["批次号"]
        endpoints = [{"成图批次": batch, **ep} for ep in session["端点清单"]]
        seq = sum(1 for row in store.rows(self.MODULE)
                  if row.get("剖面编号") == profile_code) + 1
        package = {
            "id": self._next_id(),
            "status": "制备中", "pending": True, "abnormal": False,
            "交付编号": f"JH-{session['所属项目']}-{profile_code}-{seq:03d}",
            "所属项目": session["所属项目"],
            "剖面编号": profile_code,
            "成图批次": batch,
            "剖面起点": profile.get("剖面起点", ""),
            "剖面终点": profile.get("剖面终点", ""),
            "起点高程(m)": self._endpoint_elevation(endpoints, "剖面起点"),
            "终点高程(m)": self._endpoint_elevation(endpoints, "剖面终点"),
            "接收人": receiver.strip(),
            "备注说明": remark.strip(),
            "剖面正文": {"成图批次": batch, **session["剖面正文"]},
            "端点清单": endpoints,
            "签收时间": "",
        }
        store.rows(self.MODULE).append(package)
        return package, f"测绘交付包{package['交付编号']}已按成图批次{batch}制备"

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        """登记交付包即按成图批次制备：交付编号、高程等由系统按成图记录生成。"""
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing
        package, message = self.prepare_package(
            profile_code=str(values.get("剖面编号", "")).strip(),
            batch_no=str(values.get("成图批次", "")).strip() or None,
            receiver=str(values.get("接收人", "")).strip(),
            remark=str(values.get("备注说明", "")).strip(),
        )
        if package is None:
            return None, [message]
        return package, []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        if entry["status"] == target:
            return entry, (f"{self.ENTITY}{entry['交付编号']}已{action}，"
                           f"重复操作不改动交付编号与端点范围")
        if entry["status"] == "已作废":
            return None, f"{self.ENTITY}{entry['交付编号']}已作废，不能继续流转"
        if entry["status"] == "已签收":
            return None, f"{self.ENTITY}{entry['交付编号']}已签收，不能退回或作废"
        if action not in self.TRANSITIONS.get(entry["status"], set()):
            return None, (f"{self.ENTITY}{entry['交付编号']}当前状态为{entry['status']}，"
                          f"不能执行{action}")
        if action in ("提交交接", "签收回执"):
            error = self._consistency_error(entry)
            if error:
                return None, error
        entry["status"] = target
        entry["pending"] = target not in ("已签收", "已作废")
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        if action == "签收回执":
            entry["签收时间"] = _now()
        return entry, f"{self.ENTITY}{entry['交付编号']}已{action}"

    # ---------- 内部工具 ----------

    def _consistency_error(self, package: dict[str, Any]) -> str | None:
        """校验剖面正文和端点清单出自同一次成图，且与成图记录逐点一致。"""
        batch = str(package.get("成图批次", ""))
        session = self.get_plotting(batch)
        if session is None:
            return f"成图批次{batch or '（空）'}不存在，交付包无法核对"
        body = package.get("剖面正文") or {}
        if body.get("成图批次") != batch:
            return "剖面正文与端点清单必须出自同一次成图，不能交付"
        if body != {"成图批次": batch, **session["剖面正文"]}:
            return "剖面正文与成图记录不一致，不能交付"
        endpoints = package.get("端点清单") or []
        if any(ep.get("成图批次") != batch for ep in endpoints):
            return "端点清单混入了其他成图批次的测点，不能交付"
        got = [_strip_batch(ep) for ep in endpoints]
        want = [_strip_batch(ep) for ep in session["端点清单"]]
        if got != want:
            return "端点清单与成图记录不一致，不能只替换一端高程"
        return None

    def _build_initial_scope(
        self, endpoints: list[dict[str, str]], project: str,
    ) -> tuple[list[dict[str, Any]], str | None]:
        scope: list[dict[str, Any]] = []
        for item in endpoints:
            code = str(item.get("测点编号", "")).strip()
            point = self._find_point(code)
            if point is None:
                return [], f"测点{code}不存在，不能入图"
            if str(point.get("所属项目", "")) != project:
                return [], f"测点{code}不属于项目{project}，只随包交付同项目端点"
            if not str(point.get("坐标X(m)", "")).strip() \
                    or not str(point.get("坐标Y(m)", "")).strip():
                return [], f"测点{code}尚无坐标，不能入图"
            elevation = str(item.get("高程(m)", "")).strip()
            if not elevation:
                return [], f"测点{code}缺少核验高程，不能入图"
            scope.append({
                "测点编号": code,
                "对应部位": str(item.get("对应部位", "")).strip() or "剖面端点",
                "坐标X(m)": str(point.get("坐标X(m)", "")),
                "坐标Y(m)": str(point.get("坐标Y(m)", "")),
                "高程(m)": elevation,
            })
        return scope, None

    def _find_package(self, profile_code: str, batch_no: str) -> dict[str, Any] | None:
        for row in store.rows(self.MODULE):
            if row.get("剖面编号") == profile_code \
                    and row.get("成图批次") == batch_no \
                    and row.get("status") != "已作废":
                return row
        return None

    def _next_id(self) -> int:
        rows = store.rows(self.MODULE)
        return max((int(row.get("id", 0)) for row in rows), default=0) + 1

    @staticmethod
    def _find_profile(profile_code: str) -> dict[str, Any] | None:
        for row in store.rows(PROFILE_MODULE):
            if row.get("剖面编号") == profile_code:
                return row
        return None

    @staticmethod
    def _find_point(point_code: str) -> dict[str, Any] | None:
        for row in store.rows(POINT_MODULE):
            if row.get("测点编号") == point_code:
                return row
        return None

    @staticmethod
    def _profile_body(profile: dict[str, Any]) -> dict[str, Any]:
        return {key: profile.get(key, "") for key in PROFILE_BODY_KEYS}

    @staticmethod
    def _endpoint_elevation(endpoints: list[dict[str, Any]], part: str) -> str:
        for ep in endpoints:
            if ep.get("对应部位") == part:
                return str(ep.get("高程(m)", ""))
        return ""
