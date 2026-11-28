"""测绘交付包场景测试：成图批次、幂等制备、签收重试和复测返场联动。

验收场景：
  以 CP-A1 的 12.50 米出图并领用资料（种子数据），制备期间补一份已核验的
  12.35 米测量；模拟交接没有收到回执就断开，重试签收后执行复测坐标，
  核对本轮采用的图、高程和仍待返场的具体测点。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.store import store

client = TestClient(app)


def _point_id(code: str) -> int:
    resp = client.get("/api/survey_point", params={"测点编号": code})
    exact = [p for p in resp.json()["items"] if p["测点编号"] == code]
    assert exact, f"测点{code}不存在"
    return int(exact[0]["id"])


def _point_status(code: str) -> str:
    return str(client.get(f"/api/survey_point/{_point_id(code)}").json()["status"])


class TestSurveyDeliveryScenario:
    """交付包全流程：12.50 成图领用 → 补 12.35 重新成图 → 断点重试签收 → 复测/返场"""

    def test_delivery_package_full_scenario(self):
        # ---- 0. 初始：12.50m 成图批次存在，对应交付包已签收（现场已领用）
        plottings = client.get(
            "/api/survey_delivery/plottings", params={"剖面编号": "PM-A-N"}).json()["items"]
        assert [p["批次号"] for p in plottings] == ["CT-PM-A-N-001"]
        seed_pkg = client.get("/api/survey_delivery/1").json()
        assert seed_pkg["status"] == "已签收"
        assert seed_pkg["成图批次"] == "CT-PM-A-N-001"
        assert seed_pkg["起点高程(m)"] == "12.50"
        assert seed_pkg["终点高程(m)"] == "11.80"

        # ---- 1. 制备期间补一份已核验的 12.35 米测量 → 整图重出新批次
        resp = client.post("/api/survey_delivery/plottings", json={
            "剖面编号": "PM-A-N",
            "补测高程": {"CP-A1": "12.35"},
            "核验人": "刘测绘",
            "依据说明": "制备期间补测，CP-A1高程12.35m已核验",
        })
        assert resp.status_code == 200
        assert resp.json()["ok"] is True
        session2 = resp.json()["entry"]
        assert session2["批次号"] == "CT-PM-A-N-002"
        elevations = {ep["测点编号"]: ep["高程(m)"] for ep in session2["端点清单"]}
        assert elevations == {"CP-A1": "12.35", "CP-A2": "11.80"}  # 另一端保持不变
        # 旧批次转为历史，不再用于新交付包
        batches = client.get(
            "/api/survey_delivery/plottings", params={"剖面编号": "PM-A-N"}).json()["items"]
        assert [(b["批次号"], b["状态"]) for b in batches] == [
            ("CT-PM-A-N-001", "历史"), ("CT-PM-A-N-002", "有效")]

        # ---- 2. 按最新成图制备交付包；模拟打包中断后重试，交付编号和端点范围不变
        payload = {"剖面编号": "PM-A-N", "接收人": "刘测绘",
                   "备注说明": "按12.35m成图批次制备，供现场放样核对"}
        first = client.post("/api/survey_delivery/prepare", json=payload).json()
        assert first["ok"] is True
        pkg = first["entry"]
        assert pkg["交付编号"] == "JH-PROJ-0001-PM-A-N-002"
        assert pkg["成图批次"] == "CT-PM-A-N-002"
        assert pkg["status"] == "制备中"
        assert pkg["起点高程(m)"] == "12.35"
        assert pkg["终点高程(m)"] == "11.80"
        # 只随包交付用于这条剖面的同项目端点，未选点不得被顺便输出
        codes = [ep["测点编号"] for ep in pkg["端点清单"]]
        assert codes == ["CP-A1", "CP-A2"]
        assert "CP-A3" not in codes and "CP-B1" not in codes
        # 重试制备：同一交付编号、同一端点范围，不产生新包
        retry = client.post("/api/survey_delivery/prepare", json=payload).json()
        assert retry["ok"] is True
        assert retry["entry"]["交付编号"] == pkg["交付编号"]
        assert retry["entry"]["端点清单"] == pkg["端点清单"]
        total = client.get(
            "/api/survey_delivery", params={"剖面编号": "PM-A-N"}).json()["total"]
        assert total == 2

        # ---- 3. 提交交接 → 签收回执；模拟没有收到回执就断开，重试签收
        pkg_id = pkg["id"]
        handover = client.post(
            f"/api/survey_delivery/{pkg_id}/actions", json={"action": "提交交接"}).json()
        assert handover["ok"] is True
        assert handover["entry"]["status"] == "待交接"
        # 交接中断重试提交：幂等，不改动状态
        handover_retry = client.post(
            f"/api/survey_delivery/{pkg_id}/actions", json={"action": "提交交接"}).json()
        assert handover_retry["ok"] is True
        assert handover_retry["entry"]["status"] == "待交接"
        sign1 = client.post(
            f"/api/survey_delivery/{pkg_id}/actions", json={"action": "签收回执"}).json()
        assert sign1["ok"] is True
        assert sign1["entry"]["status"] == "已签收"
        assert sign1["entry"]["签收时间"]
        # 回执未送达就断开 → 重试签收：同一交付编号，签收时间不重复刷新
        sign2 = client.post(
            f"/api/survey_delivery/{pkg_id}/actions", json={"action": "签收回执"}).json()
        assert sign2["ok"] is True
        assert sign2["entry"]["交付编号"] == pkg["交付编号"]
        assert sign2["entry"]["签收时间"] == sign1["entry"]["签收时间"]
        assert sign2["entry"]["端点清单"] == sign1["entry"]["端点清单"]

        # ---- 4. 签收后从复测坐标办理放样核验，复测接口关联签收采用的端点
        resurvey = client.post(
            f"/api/survey_point/{_point_id('CP-A1')}/actions",
            json={"action": "复测坐标"}).json()
        assert resurvey["ok"] is True
        assert resurvey["entry"]["status"] == "已复测"
        assert resurvey["entry"]["关联交付编号"] == pkg["交付编号"]
        assert resurvey["entry"]["关联成图批次"] == "CT-PM-A-N-002"
        # CP-A2 需返场 → 具体测点留给下一班
        revisit = client.post(
            f"/api/survey_point/{_point_id('CP-A2')}/actions",
            json={"action": "标记返场"}).json()
        assert revisit["ok"] is True
        assert revisit["entry"]["status"] == "待返场"
        # 其他未采用点保留原状态：复测/返场都被拒绝
        rejected = client.post(
            f"/api/survey_point/{_point_id('CP-A3')}/actions",
            json={"action": "复测坐标"}).json()
        assert rejected["ok"] is False
        assert _point_status("CP-A3") == "已布设"
        rejected_b1 = client.post(
            f"/api/survey_point/{_point_id('CP-B1')}/actions",
            json={"action": "标记返场"}).json()
        assert rejected_b1["ok"] is False
        assert _point_status("CP-B1") == "已布设"

        # ---- 5. 核对本轮采用的图、高程和仍待返场的具体测点
        final = client.get(f"/api/survey_delivery/{pkg_id}").json()
        assert final["成图批次"] == "CT-PM-A-N-002"
        assert final["剖面正文"]["成图批次"] == "CT-PM-A-N-002"
        assert all(ep["成图批次"] == "CT-PM-A-N-002" for ep in final["端点清单"])
        assert final["起点高程(m)"] == "12.35"
        assert final["终点高程(m)"] == "11.80"
        # 交给现场的成图资料：图和两端高程取自同一份成图记录，未选点不输出
        sheet = client.get(f"/api/survey_delivery/{pkg_id}/sheet")
        assert sheet.status_code == 200
        text = sheet.text
        assert "CT-PM-A-N-002" in text
        assert "CP-A1" in text and "12.35" in text
        assert "CP-A2" in text and "11.80" in text
        assert "CP-A3" not in text and "CP-B1" not in text
        # 上一轮的 12.50 交付包保持原样，图与端点记录对应哪次成图可区分
        old_pkg = client.get("/api/survey_delivery/1").json()
        assert old_pkg["成图批次"] == "CT-PM-A-N-001"
        assert old_pkg["起点高程(m)"] == "12.50"
        # 仍待返场的具体测点
        pending = client.get("/api/survey_point", params={"status": "待返场"}).json()["items"]
        assert [p["测点编号"] for p in pending] == ["CP-A2"]


class TestPlottingRegistration:
    """成图登记与制备校验：核验人、端点范围、同项目和批次新旧"""

    def test_supplementary_elevation_requires_verifier(self):
        resp = client.post("/api/survey_delivery/plottings", json={
            "剖面编号": "PM-A-N", "补测高程": {"CP-A1": "12.35"}, "核验人": ""})
        assert resp.json()["ok"] is False
        assert "核验" in resp.json()["message"]

    def test_supplementary_point_must_be_in_scope(self):
        # CP-B1 不在 PM-A-N 的端点范围内，不能借补测混入交付包
        resp = client.post("/api/survey_delivery/plottings", json={
            "剖面编号": "PM-A-N", "补测高程": {"CP-B1": "8.20"}, "核验人": "刘测绘"})
        assert resp.json()["ok"] is False
        assert "端点范围" in resp.json()["message"]

    def test_prepare_without_plotting_rejected(self):
        resp = client.post("/api/survey_delivery/prepare", json={
            "剖面编号": "PM-B-W", "接收人": "王测量"})
        assert resp.json()["ok"] is False
        assert "成图" in resp.json()["message"]

    def test_prepare_unknown_profile_rejected(self):
        resp = client.post("/api/survey_delivery/prepare", json={
            "剖面编号": "PM-UNKNOWN", "接收人": "王测量"})
        assert resp.json()["ok"] is False
        assert "不存在" in resp.json()["message"]

    def test_existing_old_batch_package_is_idempotent(self):
        # 旧批次已制备过的包：重试返回原交付编号，不新制备
        resp = client.post("/api/survey_delivery/prepare", json={
            "剖面编号": "PM-A-N", "成图批次": "CT-PM-A-N-001", "接收人": "刘测绘"})
        assert resp.json()["ok"] is True
        assert resp.json()["entry"]["交付编号"] == "JH-PROJ-0001-PM-A-N-001"
        assert resp.json()["entry"]["起点高程(m)"] == "12.50"

    def test_old_batch_cannot_build_new_package(self):
        # 连续补测出 003/004 两个批次后，003 没有制备过包且已不是最新
        for elevation in ("12.40", "12.45"):
            resp = client.post("/api/survey_delivery/plottings", json={
                "剖面编号": "PM-A-N", "补测高程": {"CP-A1": elevation},
                "核验人": "刘测绘"})
            assert resp.json()["ok"] is True
        resp = client.post("/api/survey_delivery/prepare", json={
            "剖面编号": "PM-A-N", "成图批次": "CT-PM-A-N-003", "接收人": "刘测绘"})
        assert resp.json()["ok"] is False
        assert "更新" in resp.json()["message"]


class TestPlottingConsistency:
    """交付包一致性：剖面正文和端点清单必须出自同一次成图"""

    def test_first_plotting_requires_same_project_points(self):
        # CP-A1 属于 PROJ-0001，不能入 PROJ-0002 剖面的图
        resp = client.post("/api/survey_delivery/plottings", json={
            "剖面编号": "PM-B-W",
            "端点清单": [
                {"测点编号": "CP-B1", "对应部位": "剖面起点", "高程(m)": "8.20"},
                {"测点编号": "CP-A1", "对应部位": "剖面终点", "高程(m)": "12.50"},
            ],
            "核验人": "李工",
        })
        assert resp.json()["ok"] is False
        assert "同项目" in resp.json()["message"]
        plottings = client.get(
            "/api/survey_delivery/plottings", params={"剖面编号": "PM-B-W"}).json()
        assert plottings["total"] == 0

    def test_package_must_come_from_single_plotting(self):
        # 登记剖面终点测点 CP-B2
        created = client.post("/api/survey_point", json={"values": {
            "测点编号": "CP-B2", "所属项目": "PROJ-0002",
            "坐标X(m)": "520160.000", "坐标Y(m)": "3460040.000",
            "高程(m)": "8.35", "测点类型": "钻孔定位点", "布设人": "李工",
            "备注说明": "拟补ZK-B2孔位"}})
        assert created.json()["ok"] is True
        # 首次成图：选定同项目端点
        plotting = client.post("/api/survey_delivery/plottings", json={
            "剖面编号": "PM-B-W",
            "端点清单": [
                {"测点编号": "CP-B1", "对应部位": "剖面起点", "高程(m)": "8.20"},
                {"测点编号": "CP-B2", "对应部位": "剖面终点", "高程(m)": "8.35"},
            ],
            "核验人": "李工", "依据说明": "首次成图"})
        assert plotting.json()["ok"] is True
        assert plotting.json()["entry"]["批次号"] == "CT-PM-B-W-001"
        # 制备交付包
        prepared = client.post("/api/survey_delivery/prepare", json={
            "剖面编号": "PM-B-W", "接收人": "王测量"})
        assert prepared.json()["ok"] is True
        pkg = prepared.json()["entry"]
        # 未签收前，复测接口不关联该包端点
        rejected = client.post(
            f"/api/survey_point/{_point_id('CP-B1')}/actions",
            json={"action": "复测坐标"}).json()
        assert rejected["ok"] is False
        assert _point_status("CP-B1") == "已布设"
        # 只把一端替换为补测高程（模拟制备时手工改数）→ 不能提交交接
        row = store.find("survey_delivery", int(pkg["id"]))
        assert row is not None
        row["端点清单"][0]["高程(m)"] = "8.66"
        blocked = client.post(
            f"/api/survey_delivery/{pkg['id']}/actions",
            json={"action": "提交交接"}).json()
        assert blocked["ok"] is False
        assert "成图" in blocked["message"]
        # 恢复与成图记录一致后才能流转
        row["端点清单"][0]["高程(m)"] = "8.20"
        allowed = client.post(
            f"/api/survey_delivery/{pkg['id']}/actions",
            json={"action": "提交交接"}).json()
        assert allowed["ok"] is True
        assert allowed["entry"]["status"] == "待交接"
