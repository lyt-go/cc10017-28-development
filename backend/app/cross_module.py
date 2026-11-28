"""跨模块数据流：聚合多个模块的关联数据，展示完整勘察业务流程。

数据流链路：
  project_register → borehole_record → stratum_layer → soil_sample
  → lab_test → bearing_capacity → survey_report → quality_check → data_archive
"""
from __future__ import annotations

from typing import Any

from app.store import store


def cross_module_chain(project_id: str = "") -> dict[str, Any]:
    """返回完整勘察数据链路，按项目聚合所有模块的关联记录。"""
    projects = store.rows("project_register")
    boreholes = store.rows("borehole_record")
    strata = store.rows("stratum_layer")
    soil_samples = store.rows("soil_sample")
    lab_tests = store.rows("lab_test")
    in_situ_tests = store.rows("in_situ_test")
    rock_samples = store.rows("rock_sample")
    groundwater = store.rows("groundwater_obs")
    drilling_logs = store.rows("drilling_log")
    survey_points = store.rows("survey_point")
    profiles = store.rows("profile_section")
    deliveries = store.rows("survey_delivery")
    bearing = store.rows("bearing_capacity")
    seismic = store.rows("seismic_survey")
    param_stats = store.rows("parameter_stat")
    reports = store.rows("survey_report")
    quality = store.rows("quality_check")
    equipment = store.rows("equipment_calib")
    archives = store.rows("data_archive")

    if project_id:
        projects = [p for p in projects if p.get("项目编号") == project_id]

    chains: list[dict[str, Any]] = []
    for proj in projects:
        proj_id = proj.get("项目编号", "")
        bh_list = [b for b in boreholes if b.get("所属项目") == proj_id]
        chain = {
            "project": proj,
            "boreholes": [],
        }
        for bh in bh_list:
            bh_id = bh.get("钻孔编号", "")
            bh_entry: dict[str, Any] = {
                "borehole": bh,
                "strata": [s for s in strata if s.get("所属钻孔") == bh_id],
                "soil_samples": [s for s in soil_samples if s.get("取样钻孔") == bh_id],
                "in_situ_tests": [t for t in in_situ_tests if t.get("测试钻孔") == bh_id],
                "rock_samples": [r for r in rock_samples if r.get("取样钻孔") == bh_id],
                "groundwater_obs": [g for g in groundwater if g.get("钻孔编号") == bh_id],
                "drilling_logs": [d for d in drilling_logs if d.get("钻孔编号") == bh_id],
            }
            chain["boreholes"].append(bh_entry)

        chain["lab_tests"] = [
            t for t in lab_tests
            if any(s.get("样品编号") == t.get("样品编号")
                   for s in soil_samples if s.get("取样钻孔")
                   in [b.get("钻孔编号") for b in bh_list])
        ]
        chain["bearing_analyses"] = [
            ba for ba in bearing
            if any(bh_id in str(ba.get("分析对象", "")) for bh_id in
                   [b.get("钻孔编号") for b in bh_list])
        ]
        chain["survey_points"] = [sp for sp in survey_points if sp.get("所属项目") == proj_id]
        chain["profiles"] = [pf for pf in profiles if pf.get("所属项目") == proj_id]
        chain["survey_deliveries"] = [d for d in deliveries if d.get("所属项目") == proj_id]
        chain["seismic_surveys"] = [s for s in seismic
                                    if proj_id in str(s.get("备注说明", ""))]
        chain["param_stats"] = [
            ps for ps in param_stats
            if proj_id in str(ps.get("统计范围", ""))
        ]
        chain["reports"] = [r for r in reports
                            if proj_id in str(r.get("报告编号", ""))
                            or r.get("所属项目") == proj_id]
        chain["quality_checks"] = [
            qc for qc in quality
            if proj_id in str(qc.get("审查对象", ""))
        ]
        chain["equipment_calibs"] = equipment
        chain["archives"] = [
            da for da in archives
            if proj_id in str(da.get("归档对象", ""))
        ]
        chains.append(chain)

    return {
        "chains": chains,
        "total_projects": len(chains),
        "modules_linked": 19,
        "dataflow_description": "project_register → borehole_record → stratum_layer → soil_sample → lab_test → bearing_capacity → survey_report → quality_check → data_archive",
    }


def cross_module_summary() -> dict[str, Any]:
    """返回跨模块关联摘要，展示数据完整性。"""
    projects = store.rows("project_register")
    boreholes = store.rows("borehole_record")

    summary = {
        "total_projects": len(projects),
        "total_boreholes": len(boreholes),
        "modules": {},
    }

    module_keys = [
        "project_register", "borehole_record", "stratum_layer",
        "soil_sample", "lab_test", "in_situ_test", "rock_sample",
        "groundwater_obs", "drilling_log", "survey_point",
        "profile_section", "survey_delivery", "bearing_capacity",
        "seismic_survey", "parameter_stat", "survey_report", "quality_check",
        "equipment_calib", "data_archive",
    ]

    for key in module_keys:
        rows = store.rows(key)
        abnormal = sum(1 for r in rows if r.get("abnormal"))
        pending = sum(1 for r in rows if r.get("pending"))
        summary["modules"][key] = {
            "total": len(rows),
            "abnormal": abnormal,
            "pending": pending,
        }

    # Calculate data completeness score
    total_records = sum(m["total"] for m in summary["modules"].values())
    total_abnormal = sum(m["abnormal"] for m in summary["modules"].values())
    summary["completeness"] = {
        "total_records": total_records,
        "total_abnormal": total_abnormal,
        "abnormal_rate": round(total_abnormal / max(total_records, 1), 3),
    }

    return summary