"""业务数据流断言测试：验证19个模块的跨模块数据完整性和关联性。

测试数据流链路：
  project_register → borehole_record → stratum_layer → soil_sample
  → lab_test → bearing_capacity → survey_report → quality_check → data_archive

横向关联：
  groundwater_obs / in_situ_test / rock_sample / drilling_log → borehole_record
  survey_point / profile_section / survey_delivery → project_register
  seismic_survey → project_register
  parameter_stat → lab_test
  equipment_calib → lab_test + in_situ_test
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.store import store

client = TestClient(app)


class TestCrossModuleDataflow:
    """跨模块数据流完整性测试"""

    def test_all_19_modules_present(self):
        """验证19个模块全部在store中存在"""
        expected_modules = {
            "project_register", "borehole_record", "stratum_layer",
            "soil_sample", "lab_test", "in_situ_test", "rock_sample",
            "groundwater_obs", "drilling_log", "survey_point",
            "profile_section", "survey_delivery", "bearing_capacity",
            "seismic_survey", "parameter_stat", "survey_report", "quality_check",
            "equipment_calib", "data_archive",
        }
        actual_modules = set(store.module_names())
        assert actual_modules == expected_modules, \
            f"模块数量不匹配: 期望{len(expected_modules)}个, 实际{len(actual_modules)}个"

    def test_health_endpoint(self):
        """验证健康检查端点返回正确数据"""
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is True
        assert data["modules"] == 19

    def test_overview_has_all_modules(self):
        """验证运营概览包含全部19个模块"""
        response = client.get("/api/overview")
        assert response.status_code == 200
        data = response.json()
        module_names = [m["name"] for m in data["modules"]]
        assert len(module_names) == 19
        assert "project_register" in module_names

    def test_cross_module_chain_endpoint(self):
        """验证跨模块数据流端点返回完整链路"""
        response = client.get("/api/cross-module/chain")
        assert response.status_code == 200
        data = response.json()
        assert data["modules_linked"] == 19
        assert data["total_projects"] == 3

    def test_cross_module_summary(self):
        """验证跨模块摘要端点"""
        response = client.get("/api/cross-module/summary")
        assert response.status_code == 200
        data = response.json()
        assert "modules" in data
        assert len(data["modules"]) == 19
        assert "completeness" in data
        assert data["completeness"]["total_records"] > 0

    def test_project_links_to_boreholes(self):
        """验证项目→钻孔关联：project_register的PROJ-0001有borehole_record数据"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        assert response.status_code == 200
        data = response.json()
        assert data["total_projects"] == 1
        chain = data["chains"][0]
        assert chain["project"]["项目编号"] == "PROJ-0001"
        assert len(chain["boreholes"]) >= 2  # ZK-A1, ZK-A2

    def test_borehole_links_to_strata(self):
        """验证钻孔→地层关联：ZK-A1有多层地层"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        data = response.json()
        chain = data["chains"][0]
        zk_a1 = [b for b in chain["boreholes"] if b["borehole"]["钻孔编号"] == "ZK-A1"]
        assert len(zk_a1) == 1
        assert len(zk_a1[0]["strata"]) >= 4  # ①填土 ②淤泥质粘土 ③粉质粘土 ④风化花岗岩

    def test_borehole_links_to_soil_samples(self):
        """验证钻孔→土样关联"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        data = response.json()
        chain = data["chains"][0]
        zk_a1 = [b for b in chain["boreholes"] if b["borehole"]["钻孔编号"] == "ZK-A1"]
        assert len(zk_a1[0]["soil_samples"]) >= 2  # TY-A1-01, TY-A1-02

    def test_soil_sample_links_to_lab_test(self):
        """验证土样→室内试验关联"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        data = response.json()
        chain = data["chains"][0]
        assert len(chain["lab_tests"]) >= 2  # SY-A1-01, SY-A1-02

    def test_lab_test_bearing_capacity_chain(self):
        """验证室内试验→承载力分析 关联"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        data = response.json()
        chain = data["chains"][0]
        assert len(chain["bearing_analyses"]) >= 1  # ZK-A1桩基 + ZK-A2(待分析)
        # 找已复核的分析记录
        ba_completed = [ba for ba in chain["bearing_analyses"] if ba["status"] == "已复核"]
        assert len(ba_completed) >= 1
        assert "SY-A1-01" in ba_completed[0]["分析依据"]

    def test_bearing_capacity_report_chain(self):
        """验证承载力→勘察报告 关联"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        data = response.json()
        chain = data["chains"][0]
        assert len(chain["reports"]) >= 1

    def test_report_quality_check_chain(self):
        """验证勘察报告→质量审查 关联"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        data = response.json()
        chain = data["chains"][0]
        assert len(chain["quality_checks"]) >= 1

    def test_project_b_has_complete_chain(self):
        """验证PROJ-0002也有完整数据链路"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0002")
        data = response.json()
        chain = data["chains"][0]
        assert chain["project"]["项目编号"] == "PROJ-0002"
        assert len(chain["boreholes"]) >= 1  # ZK-B1
        zk_b1 = [b for b in chain["boreholes"] if b["borehole"]["钻孔编号"] == "ZK-B1"]
        if zk_b1:
            assert len(zk_b1[0]["strata"]) >= 3  # 粉砂 中粗砂 中风化砂岩

    def test_equipment_calib_links_to_lab(self):
        """验证仪器标定与室内试验的关联"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        data = response.json()
        chain = data["chains"][0]
        assert "equipment_calibs" in chain

    def test_parameter_stat_uses_lab_data(self):
        """验证参数统计使用室内试验数据"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        data = response.json()
        chain = data["chains"][0]
        ps_stat = chain.get("param_stats", [])
        if ps_stat:
            assert "SY-A1-01" in str(ps_stat[0].get("备注说明", ""))

    def test_data_archive_links(self):
        """验证数据归档与项目的关联"""
        response = client.get("/api/cross-module/chain?project_id=PROJ-0001")
        data = response.json()
        chain = data["chains"][0]
        # PROJ-0001 has borehole archive and test data archive entries
        assert len(chain["archives"]) >= 2

    def test_abnormal_records_exist(self):
        """验证有异常记录存在（TDD需要异常数据场景）"""
        summary = store.overview()
        abnormal_total = sum(m["abnormal"] for m in summary["modules"])
        assert abnormal_total > 0, "应该存在至少一条异常记录"

    def test_stratum_controversy_exists(self):
        """验证存在争议地层数据（TDD需要争议处理场景）"""
        strata = store.rows("stratum_layer")
        controversial = [s for s in strata if s.get("status") == "有争议"]
        assert len(controversial) >= 1

    def test_equipment_expired_exists(self):
        """验证存在过期设备（TDD需要设备管理场景）"""
        equipment = store.rows("equipment_calib")
        expired = [e for e in equipment if e.get("status") == "已过期"]
        assert len(expired) >= 1

    def test_lab_test_needs_redo_exists(self):
        """验证存在需重做试验（TDD需要试验异常场景）"""
        lab_tests = store.rows("lab_test")
        redo = [t for t in lab_tests if t.get("status") == "需重做"]
        assert len(redo) >= 1


class TestModuleAPI:
    """模块CRUD API测试"""

    def test_list_project_register(self):
        response = client.get("/api/project_register")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 3

    def test_list_borehole_record(self):
        response = client.get("/api/borehole_record")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 4

    def test_list_stratum_layer(self):
        response = client.get("/api/stratum_layer")
        assert response.status_code == 200
        data = response.json()
        assert data["total"] >= 10

    def test_create_and_single_get(self):
        """验证创建和获取单个记录"""
        response = client.post("/api/project_register", json={
            "values": {"项目编号": "PROJ-TEST", "项目名称": "测试项目", "工程地点": "测试地点"}
        })
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is True
        entry_id = data["entry"]["id"]

        response = client.get(f"/api/project_register/{entry_id}")
        assert response.status_code == 200
        entry = response.json()
        assert entry["项目编号"] == "PROJ-TEST"
        assert entry["status"] == "待立项"

    def test_run_action_on_project(self):
        """验证执行动作流转状态"""
        # 获取已有的项目
        response = client.get("/api/project_register")
        projects = response.json()["items"]
        target = [p for p in projects if p["status"] == "已立项"]
        if target:
            entry_id = target[0]["id"]
            response = client.post(f"/api/project_register/{entry_id}/actions",
                                   json={"action": "启动勘察"})
            assert response.status_code == 200
            data = response.json()
            assert data["ok"] is True

            # 验证状态已变更
            response = client.get(f"/api/project_register/{entry_id}")
            entry = response.json()
            assert entry["status"] == "勘察中"

    def test_export_csv(self):
        """验证CSV导出"""
        response = client.get("/api/project_register/export")
        assert response.status_code == 200
        assert "text/csv" in response.headers.get("content-type", "")