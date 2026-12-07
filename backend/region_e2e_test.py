"""地区语言变体端到端验证（独立临时 SQLite + FastAPI TestClient 子进程隔离）。

场景：
  seed_accounting  种子拓扑/100 键/三态计数/来源解释/300 vs 130 记账/种子安装与样例真加载/
                   六类包夹具校验/拓扑关系规则
  states_review    三态优先级、明确回原文抗基础补译、恢复继承、基础缺译回原文、
                   空串须 PM 批准、地区覆盖审核与译审同人阻断、原文改版三地区待重核钩子
  combo_lifecycle  组合生成门控、缺基础包/坏包安装拒绝、断连暂存原子性与重试、
                   两地区并行、平包经 API 安装、撤回回退最后可用、未重核阻断与修复重发、
                   删键覆盖退出有效集且不绑同名键

另在 main 中以子进程运行 ``python -m client_sim.cli demo`` 验证独立客户端双格式演示。

用法：python region_e2e_test.py [seed_accounting|states_review|combo_lifecycle|all]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

SCENARIOS = ("seed_accounting", "states_review", "combo_lifecycle")
BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))


class Fail(AssertionError):
    pass


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise Fail(msg)


def expect_error(client, method: str, url: str, status: int, contains: str, **kw):
    resp = getattr(client, method)(url, **kw)
    check(resp.status_code == status,
          f"{method} {url} 应返回 {status}，实际 {resp.status_code}: {resp.text[:400]}")
    check(contains in resp.text, f"{method} {url} 错误应包含 {contains!r}，实际 {resp.text[:400]}")
    return resp


def login(client, username: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    check(r.status_code == 200, f"登录 {username} 失败: {r.text}")
    return {"X-Username": username}


def region_rows(client, h, region: str, include_deleted: bool = False) -> list[dict]:
    q = f"/api/regions/{region}/keys"
    if include_deleted:
        q += "?include_deleted=true"
    r = client.get(q, headers=h)
    check(r.status_code == 200, r.text)
    return r.json()


def row_of(rows: list[dict], key: str) -> dict:
    return next(r for r in rows if r["key"] == key)


def full_variables() -> str:
    return json.dumps({
        "name": "Ada", "count": 3, "folder": "文档", "amount": "¥128",
        "channel": "产品群", "page": 2, "total": 10, "code": "482910",
        "date": "2026-12-07", "workspace": "本地化项目",
    }, ensure_ascii=False)


# ---------- 场景一：种子规模、记账、来源解释、夹具、拓扑 ----------

def scenario_seed_accounting() -> dict:
    from fastapi.testclient import TestClient
    from app.main import app, SESSIONS
    from app.seed import seed

    seed()
    SESSIONS.clear()
    c = TestClient(app)
    h_pm = login(c, "pm", "pm123")
    counts: dict = {}

    topo = c.get("/api/regions/topology", headers=h_pm).json()
    check(topo["base"]["code"] == "zh-CN" and topo["base"]["kind"] == "base", "唯一基础语言 zh-CN")
    check([r["code"] for r in topo["regions"]] == ["zh-TW", "zh-HK", "zh-SG"], "三个地区顺序正确")
    check(all(r["parent_code"] == "zh-CN" for r in topo["regions"]), "地区都单指基础 zh-CN")
    counts["topology"] = 4

    # 拓扑规则：重复码 409；地区不能指向地区；第二个基础被拒；可新增地区
    expect_error(c, "post", "/api/regions/variants", 409, "已存在", headers=h_pm,
                 json={"code": "zh-TW", "name": "重复"})
    expect_error(c, "put", "/api/regions/variants/zh-TW/parent", 422, "只能指向项目唯一基础",
                 headers=h_pm, json={"parent_code": "zh-HK"})
    expect_error(c, "post", "/api/regions/base", 409, "已指定基础语言", headers=h_pm,
                 json={"code": "en-US", "name": "English"})
    r = c.post("/api/regions/variants", headers=h_pm, json={"code": "zh-MO", "name": "繁體中文（澳門）"})
    check(r.status_code == 201, r.text)
    counts["topology_rules"] = 4

    # 三地区各 100 键、10 override / 90 uncovered
    expected_terms = {
        "zh-TW": {"rv.glossary.01": "儲存", "rv.glossary.02": "軟體", "rv.glossary.10": "桌上型電腦"},
        "zh-HK": {"rv.glossary.01": "儲存", "rv.glossary.02": "軟件", "rv.glossary.04": "熒幕"},
        "zh-SG": {"rv.glossary.01": "储存", "rv.glossary.02": "软体", "rv.glossary.09": "电邮"},
    }
    for region, terms in expected_terms.items():
        rows = region_rows(c, h_pm, region)
        check(len(rows) == 100, f"{region} 应有 100 键，实际 {len(rows)}")
        modes = {m: sum(1 for r in rows if r["mode"] == m)
                 for m in ("uncovered", "override", "force_source")}
        check(modes == {"uncovered": 90, "override": 10, "force_source": 0},
              f"{region} 三态计数应为 90/10/0，实际 {modes}")
        for key, text in terms.items():
            row = row_of(rows, key)
            check(row["resolution"]["provenance"] == "region_override",
                  f"{region}/{key} 应来自地区，实际 {row['resolution']['provenance']}")
            check(row["resolution"]["preview_text"] == text,
                  f"{region}/{key} 预览应为 {text!r}，实际 {row['resolution']['preview_text']!r}")
        shared = row_of(rows, "rv.action.01")
        check(shared["resolution"]["provenance"] == "base_inherited"
              and shared["resolution"]["preview_text"] == "打开",
              f"{region} 共享键应继承基础 打开，实际 {shared['resolution']}")
        tpl = row_of(rows, "rv.tpl.unread")
        check(tpl["resolution"]["preview_text"] == "你有 3 条未读消息，Ada",
              f"模板键继承基础并渲染复数，实际 {tpl['resolution']['preview_text']!r}")
        counts[f"keys_{region}"] = 100

    # 种子组合记账：平包 300 vs 覆盖 130
    combos = c.get("/api/regions/combos/list", headers=h_pm).json()
    seed_combo = next(x for x in combos if x["combo_no"] == "COMBO-SEED-0001")
    check(seed_combo["status"] == "ready", "种子组合应 ready")
    pkgs = {(p["language_code"], p["kind"]): p for p in seed_combo["packages"]}
    check(pkgs[("zh-CN", "base")]["entry_count"] == 100, "基础包 100 条")
    for region in ("zh-TW", "zh-HK", "zh-SG"):
        check(pkgs[(region, "region-overlay")]["entry_count"] == 10, f"{region} 覆盖包 10 条差异")
    acc = seed_combo["accounting"]
    check(acc["seed_scale"]["flat_total_text_entries"] == 300, "平包共 300 条文本")
    check(acc["seed_scale"]["overlay_payload_entries_total"] == 130, "覆盖共 130 条目")
    check(acc["dependency_refs"] == 3 and acc["identity_pins"] == 130, "引用元数据另计：3 依赖 + 130 身份 pin")
    rw = acc["after_one_shared_base_text_change"]
    check(rw["flat"]["text_entries_redelivered"] == 300
          and rw["overlay"]["base_package_redeliver_entries"] == 100
          and rw["overlay"]["region_pair_rechecks"] == 3, "改共同基础文本的重交/复核记账正确")
    counts["accounting"] = {"flat": 300, "overlay": 130}

    # 种子客户端安装：三个种子地区都有最后可用安装，样例产品真加载该组合
    state = c.get("/api/client/state", headers=h_pm).json()
    state_by_region = {rs["region_code"]: rs for rs in state["regions"]}
    for region in ("zh-TW", "zh-HK", "zh-SG"):
        act = state_by_region[region]["active"]
        check(act is not None and act["package_nos"].get("base") == "LP-BASE-ZHCN-SEED1",
              f"{region} 应有种子基础包安装记录")
        check(act["package_nos"].get("region", "").startswith("LP-OV-"), "记录实际地区覆盖包号")
    # 测试中新增的 zh-MO 尚未安装，active 为空（不影响三种子地区的最后可用安装）
    check(state_by_region["zh-MO"]["active"] is None, "新增未发布地区暂无安装")
    samp = c.get("/api/client/sample/region",
                 params={"region_code": "zh-TW", "variables": full_variables()},
                 headers=h_pm).json()
    check(len(samp["items"]) == 100 and len(samp["errors"]) == 0,
          f"种子安装样例应 100 键零渲染错误，实际 {len(samp['items'])} / {len(samp['errors'])}")
    g01 = next(i for i in samp["items"] if i["key"] == "rv.glossary.01")
    check(g01["text"] == "儲存" and g01["provenance"] == "region_override", "样例从已安装快照加载地区文本")
    check(samp["install"]["record_id"] is not None and samp["install"]["package_nos"]["region"] == "LP-OV-ZHTW-SEED1",
          "样例响应携带实际安装记录与包号")
    counts["seed_install_sample"] = 100

    # 六类协议夹具经服务端校验端点得到与规范一致的错误码
    fixtures = c.get("/api/client/fixtures", headers=h_pm).json()
    by_name = {f["name"]: f for f in fixtures}
    check(by_name["overlay_valid"]["report"]["ok"] and by_name["flat_valid"]["report"]["ok"],
          "合法 overlay/flat 夹具校验通过")
    for name, code in (("missing_base", "MISSING_DEPENDENCY"),
                       ("wrong_version", "VERSION_MISMATCH"),
                       ("cycle", "DEPENDENCY_CYCLE")):
        rep = c.post("/api/client/validate-bundle",
                     headers=h_pm, json={"manifests": by_name[name]["manifests"]}).json()
        codes = {e["code"] for e in rep["errors"]}
        check(code in codes, f"夹具 {name} 应报 {code}，实际 {codes}")
    rep = c.post("/api/client/validate-bundle", headers=h_pm,
                 json={"manifests": by_name["identity_mismatch"]["manifests"]}).json()
    qcodes = {q["code"] for q in rep["quarantined_entries"]}
    check("KEY_IDENTITY_MISMATCH" in qcodes, "同名新键身份错配应隔离条目")
    counts["fixtures"] = 6
    return counts


# ---------- 场景二：三态语义、空串、审核、重核钩子 ----------

def scenario_states_review() -> dict:
    from fastapi.testclient import TestClient
    from app.main import app, SESSIONS
    from app.seed import seed

    seed()
    SESSIONS.clear()
    c = TestClient(app)
    h_pm = login(c, "pm", "pm123")
    h_tr = login(c, "trans", "trans123")
    h_rev = login(c, "rev", "rev123")
    h_dual = login(c, "dual", "dual123")
    counts = {"force_source": 0, "blank": 0, "review_gate": 0, "recheck_hook": 0}

    # 新建两个地区页键：一个有基础补译流程，一个始终无基础译
    def create_demo_key(key: str, source: str) -> int:
        r = c.post("/api/keys", headers=h_pm, json={
            "key": key, "page_code": "region", "context_tag": "region-page",
            "description": "地区三态验证键", "sample_data": {}, "source_template": source})
        check(r.status_code == 201, r.text)
        return r.json()["id"]

    kid_later = create_demo_key("rv.demo.later", "Later label")
    kid_nobase = create_demo_key("rv.demo.nobase", "No base yet")

    # 审核人把 rv.demo.later 设为明确回原文
    r = c.put(f"/api/regions/zh-TW/keys/{kid_later}/decision", headers=h_rev,
              json={"mode": "force_source"})
    check(r.status_code == 200, r.text)
    row = r.json()
    check(row["mode"] == "force_source"
          and row["resolution"]["provenance"] == "region_force_source"
          and row["resolution"]["preview_text"] == "Later label",
          "明确回原文应直接显示原文")
    counts["force_source"] += 1

    # 基础语言后来补译并批准
    trs = c.get("/api/translations", params={"language": "zh-CN"}, headers=h_tr).json()
    base_tid = next(t["id"] for t in trs if t["key"] == "rv.demo.later")
    check(c.put(f"/api/translations/{base_tid}/draft", headers=h_tr,
                json={"target_template": "稍后标签"}).status_code == 200, "基础补译保存")
    check(c.post(f"/api/translations/{base_tid}/submit", headers=h_tr).status_code == 200, "基础补译提交")
    rr = c.post(f"/api/translations/{base_tid}/review", params={"approve": "true"},
                headers=h_rev, json={"comment": "基础补译确认"})
    check(rr.status_code == 200, rr.text)

    # 明确回原文不被基础补译覆盖
    rows = region_rows(c, h_rev, "zh-TW")
    later = row_of(rows, "rv.demo.later")
    check(later["resolution"]["provenance"] == "region_force_source"
          and later["resolution"]["preview_text"] == "Later label",
          "基础后来补译后，明确回原文仍显示原文")
    # 改为未覆盖 -> 恢复继承基础译文
    r = c.put(f"/api/regions/zh-TW/keys/{kid_later}/decision", headers=h_rev,
              json={"mode": "uncovered"})
    check(r.status_code == 200 and r.json()["resolution"]["provenance"] == "base_inherited"
          and r.json()["resolution"]["preview_text"] == "稍后标签",
          "改为未覆盖后恢复继承基础译文")
    counts["force_source"] += 1

    # 基础缺译 -> 回原文
    nobase = row_of(region_rows(c, h_rev, "zh-TW"), "rv.demo.nobase")
    check(nobase["resolution"]["provenance"] == "source_fallback"
          and nobase["resolution"]["preview_text"] == "No base yet",
          "基础缺译按主任务规则回原文")

    # 空串：未批准被阻断；PM 批准后合法（空串不是删除）
    close_row = row_of(region_rows(c, h_tr, "zh-TW"), "rv.action.02")
    close_kid = close_row["key_id"]
    expect_error(c, "put", f"/api/regions/zh-TW/keys/{close_kid}/override", 422,
                 "BLANK_NOT_APPROVED", headers=h_tr, json={"target_template": ""})
    r = c.post(f"/api/regions/zh-TW/keys/{close_kid}/blank-approval", headers=h_pm,
               json={"approved": True, "comment": "该装饰键产品确认应空白"})
    check(r.status_code == 200 and r.json()["blank_approved"] is True, "PM 批准空白")
    r = c.put(f"/api/regions/zh-TW/keys/{close_kid}/override", headers=h_tr,
              json={"target_template": ""})
    check(r.status_code == 200, r.text)
    blank_row = r.json()
    check(blank_row["mode"] == "override" and blank_row["resolution"]["is_blank"] is True
          and blank_row["resolution"]["preview_text"] == "",
          "批准后的空串是合法地区空白译文（解析为空文本）")
    check(not any(i["code"] == "BLANK_NOT_APPROVED" for i in blank_row["gate_issues"]),
          "已产品批准的空串不得再报空白非法（草稿未批准是另一道门）")
    counts["blank"] = 1
    ov_id = blank_row["region_override"]["id"]
    check(c.post(f"/api/regions/overrides/{ov_id}/submit", headers=h_tr).status_code == 200, "空串稿送审")
    check(c.post(f"/api/regions/overrides/{ov_id}/review", params={"approve": "true"},
                 headers=h_rev, json={"comment": "空白经产品批准，审核确认"}).status_code == 200,
          "空白稿可审核批准")

    # 地区覆盖审核职责分离：dual 自译自审被阻断；rev 可批准
    hk_rows = region_rows(c, h_dual, "zh-HK")
    mouse = row_of(hk_rows, "rv.glossary.03")
    mouse_ov = mouse["region_override"]["id"]
    r = c.put(f"/api/regions/zh-HK/keys/{mouse['key_id']}/override", headers=h_dual,
              json={"target_template": "滑鼠（香港修订）"})
    check(r.status_code == 200 and r.json()["region_override"]["last_translator"] == "dual",
          "dual 保存地区译文")
    check(c.post(f"/api/regions/overrides/{mouse_ov}/submit", headers=h_dual).status_code == 200, "dual 送审")
    expect_error(c, "post", f"/api/regions/overrides/{mouse_ov}/review", 409, "职责分离",
                 headers=h_dual, params={"approve": "true"}, json={"comment": "自审"})
    r = c.post(f"/api/regions/overrides/{mouse_ov}/review", params={"approve": "true"},
               headers=h_rev, json={"comment": "香港用词确认"})
    check(r.status_code == 200 and r.json()["status"] == "approved"
          and r.json()["needs_recheck"] is False, "另一位审核人可批准并清重核标记")
    counts["review_gate"] = 1

    # 原文改版：三地区 g01 覆盖全部待语义重核、已批重开
    g01_id = row_of(region_rows(c, h_pm, "zh-TW"), "rv.glossary.01")["key_id"]
    r = c.patch(f"/api/keys/{g01_id}", headers=h_pm, json={"source_template": "Save now"})
    check(r.status_code == 200 and r.json()["current_revision"] == 2, "原文改版到 v2")
    for region, text in (("zh-TW", "儲存"), ("zh-HK", "儲存"), ("zh-SG", "储存")):
        row = row_of(region_rows(c, h_rev, region), "rv.glossary.01")
        ov = row["region_override"]
        check(ov["needs_recheck"] is True and ov["stale"] is True and ov["status"] == "submitted",
              f"{region} 地区特译应标记待重核并重开，实际 {ov}")
        check(row["gate_issues"], f"{region} 解析应带出门控问题")
    queue = c.get("/api/regions/review-queue/list", headers=h_rev).json()
    q_keys = {(q["region_code"], q["key"]) for q in queue}
    check(("zh-TW", "rv.glossary.01") in q_keys and ("zh-HK", "rv.glossary.01") in q_keys
          and ("zh-SG", "rv.glossary.01") in q_keys, "审核队列含三地区待重核项")
    counts["recheck_hook"] = 3
    return counts


# ---------- 场景三：组合门控、安装原子性、并行、撤回、清理 ----------

def scenario_combo_lifecycle() -> dict:
    from fastapi.testclient import TestClient
    from app.main import app, SESSIONS
    from app.seed import seed

    seed()
    SESSIONS.clear()
    c = TestClient(app)
    h_pm = login(c, "pm", "pm123")
    h_tr = login(c, "trans", "trans123")
    h_rev = login(c, "rev", "rev123")
    counts: dict = {"installs": 0, "disconnect": 0, "withdraw": 0, "blocked": 0, "cleanup": 0}

    def client_state():
        return c.get("/api/client/state", headers=h_pm).json()

    def active_record(region: str) -> dict:
        st = client_state()
        rs = next(r for r in st["regions"] if r["region_code"] == region)
        check(rs["active"] is not None, f"{region} 应有活动安装")
        return rs["active"]

    def sample(region: str, variables: str = full_variables()) -> dict:
        return c.get("/api/client/sample/region",
                     params={"region_code": region, "variables": variables}, headers=h_pm).json()

    # 初始种子安装
    seed_tw = active_record("zh-TW")
    check(seed_tw["package_nos"]["region"] == "LP-OV-ZHTW-SEED1", "种子 zh-TW 包号")
    check(sample("zh-TW")["install"]["record_id"] == seed_tw["record_id"], "样例加载种子记录")

    # 生成新组合 C1（内容全清 -> ready），安装 zh-TW 与 zh-HK（两地区并行）
    c1 = c.post("/api/regions/combos", headers=h_pm, json={"page_code": "region"}).json()
    check(c1["status"] == "ready", f"C1 应 ready，实际 {c1['status']} {c1['gate_report']}")
    r = c.post("/api/client/install", headers=h_pm,
               json={"region_code": "zh-TW", "combo_id": c1["id"]})
    check(r.status_code == 200 and r.json()["record"]["package_nos"]["region"].startswith("LP-OV-ZHTW-"),
          f"安装 C1 zh-TW 失败: {r.text}")
    tw_c1 = active_record("zh-TW")
    check(tw_c1["combo_id"] == c1["id"] and tw_c1["record_id"] != seed_tw["record_id"], "zh-TW 切到 C1 记录")
    r = c.post("/api/client/install", headers=h_pm,
               json={"region_code": "zh-HK", "combo_id": c1["id"]})
    check(r.status_code == 200, r.text)
    hk_c1 = active_record("zh-HK")
    check(hk_c1["package_nos"]["region"].startswith("LP-OV-ZHHK-"), "zh-HK 并行安装独立包号")
    sg_active = active_record("zh-SG")
    check(sg_active["package_nos"]["region"] == "LP-OV-ZHSG-SEED1", "zh-SG 未参与本次并行发布，仍是种子")
    counts["installs"] += 2

    # 坏包（缺基础包夹具）经安装端点被拒，活动组合不变
    fixtures = c.get("/api/client/fixtures", headers=h_pm).json()
    missing = next(f for f in fixtures if f["name"] == "missing_base")
    expect_error(c, "post", "/api/client/install", 409, "MISSING_DEPENDENCY", headers=h_pm,
                 json={"region_code": "zh-TW", "manifests": missing["manifests"]})
    check(active_record("zh-TW")["record_id"] == tw_c1["record_id"], "坏包拒绝后活动记录不变")

    # 平包（第二种格式）经同一安装端点安装并被样例真实加载
    flat = next(f for f in fixtures if f["name"] == "flat_valid")
    r = c.post("/api/client/install", headers=h_pm,
               json={"region_code": "zh-TW", "manifests": flat["manifests"]})
    check(r.status_code == 200, r.text)
    flat_rec = active_record("zh-TW")
    check(flat_rec["package_nos"].get("flat") == "FIX-FLAT-ZHTW-V1", "平包记录实际包号")
    sp = sample("zh-TW")
    check(sp["install"]["format"] == "flat-v1"
          and next(i for i in sp["items"] if i["key"] == "rv.glossary.01")["text"] == "儲存",
          "样例从平包快照加载")

    # 装回 overlay C1，随后模拟断连：暂存成功、指针不动；重试提交后切换
    check(c.post("/api/client/install", headers=h_pm,
                 json={"region_code": "zh-TW", "combo_id": c1["id"]}).status_code == 200, "装回 C1")
    before_disconnect = active_record("zh-TW")["record_id"]
    r = c.post("/api/client/install", headers=h_pm,
               json={"region_code": "zh-TW", "combo_id": c1["id"],
                     "fault": "disconnect_after_stage"})
    check(r.status_code == 200 and r.json()["interrupted"] is True, "断连返回中断")
    aid = r.json()["attempt_id"]
    st = client_state()
    tw_state = next(x for x in st["regions"] if x["region_code"] == "zh-TW")
    check(any(s["attempt_id"] == aid for s in tw_state["staging"]), "暂存尝试可见")
    check(active_record("zh-TW")["record_id"] == before_disconnect, "断连期间旧组合继续生效")
    check(sample("zh-TW")["install"]["record_id"] == before_disconnect, "样例仍加载旧组合")
    r = c.post(f"/api/client/attempts/{aid}/commit", headers=h_pm, json={"client_id": "web-demo"})
    check(r.status_code == 200 and r.json()["active"]["record_id"] != before_disconnect, "重试提交成功切换")
    counts["disconnect"] = 1

    # 撤回当前包 -> 回指上一次可用安装（C1 装回那条）
    r = c.post("/api/client/withdraw", headers=h_pm, json={"region_code": "zh-TW"})
    check(r.status_code == 200, r.text)
    wd = r.json()
    check(wd["restored_active"] is not None and wd["restored_active"]["record_id"] == before_disconnect,
          f"撤回应回退到断连前的可用记录 {before_disconnect}，实际 {wd.get('restored_active')}")
    after_wd = active_record("zh-TW")
    check(after_wd["record_id"] == before_disconnect and after_wd["combo_id"] == c1["id"],
          "撤回后活动指针回到 C1 最后可用组合")
    sp = sample("zh-TW")
    check(sp["install"]["combo_id"] == c1["id"]
          and next(i for i in sp["items"] if i["key"] == "rv.glossary.01")["text"] == "儲存",
          "撤回后样例加载回退组合，结果完整")
    counts["withdraw"] = 1

    # 原文改版 g01 -> 三地区特译未重核 -> 新组合 blocked 且安装被拒，旧组合继续服务
    g01_id = row_of(region_rows(c, h_pm, "zh-TW"), "rv.glossary.01")["key_id"]
    check(c.patch(f"/api/keys/{g01_id}", headers=h_pm,
                  json={"source_template": "Save now"}).status_code == 200, "g01 原文改版")
    c2 = c.post("/api/regions/combos", headers=h_pm, json={"page_code": "region"}).json()
    check(c2["status"] == "blocked", "未重核组合应为 blocked")
    recheck_issues = [i for i in c2["gate_report"]["issues"]
                      if i["code"] == "REGION_OVERRIDE_NEEDS_RECHECK" and i["key"] == "rv.glossary.01"]
    check(len(recheck_issues) == 3, f"应列出三地区未重核，实际 {len(recheck_issues)}")
    expect_error(c, "post", "/api/client/install", 409, "内容门未通过", headers=h_pm,
                 json={"region_code": "zh-TW", "combo_id": c2["id"]})
    check(active_record("zh-TW")["record_id"] == before_disconnect, "blocked 组合不得安装，旧组合不变")
    check(sample("zh-TW")["install"]["combo_id"] == c1["id"], "样例仍由旧 C1 组合提供")
    counts["blocked"] = 1

    # 基础译文按新原文补译批准
    trs = c.get("/api/translations", params={"language": "zh-CN"}, headers=h_tr).json()
    base_g01_tid = next(t["id"] for t in trs if t["key"] == "rv.glossary.01")
    check(c.put(f"/api/translations/{base_g01_tid}/draft", headers=h_tr,
                json={"target_template": "立即保存"}).status_code == 200, "基础 g01 新译文")
    check(c.post(f"/api/translations/{base_g01_tid}/submit", headers=h_tr).status_code == 200, "基础 g01 提交")
    check(c.post(f"/api/translations/{base_g01_tid}/review", params={"approve": "true"},
                 headers=h_rev, json={"comment": "按 Save now 重译确认"}).status_code == 200, "基础 g01 批准")

    # 三地区特译逐键按新原文重新核对（文本语义仍相符，重新保存+送审+批准）
    region_text = {"zh-TW": "儲存", "zh-HK": "儲存", "zh-SG": "储存"}
    for region, text in region_text.items():
        row = row_of(region_rows(c, h_tr, region), "rv.glossary.01")
        ov_id = row["region_override"]["id"]
        kid = row["key_id"]
        r = c.put(f"/api/regions/{region}/keys/{kid}/override", headers=h_tr,
                  json={"target_template": text})
        check(r.status_code == 200, f"{region} 特译按新原文重存: {r.text}")
        check(c.post(f"/api/regions/overrides/{ov_id}/submit", headers=h_tr).status_code == 200,
              f"{region} 重核送审")
        r = c.post(f"/api/regions/overrides/{ov_id}/review", params={"approve": "true"},
                   headers=h_rev, json={"comment": "新原文下语义仍相符，重核通过"})
        check(r.status_code == 200 and r.json()["needs_recheck"] is False, f"{region} 重核批准")

    # 重新发布 C3：ready，配对重新校验；两地区并行安装
    c3 = c.post("/api/regions/combos", headers=h_pm, json={"page_code": "region"}).json()
    check(c3["status"] == "ready" and not c3["gate_report"]["issues"], f"C3 应 ready: {c3['gate_report']}")
    check(c3["accounting"]["directive_counts"] == {"zh-TW": 10, "zh-HK": 10, "zh-SG": 10},
          "重核后地区差异仍各 10")
    for region in ("zh-TW", "zh-HK"):
        r = c.post("/api/client/install", headers=h_pm,
                   json={"region_code": region, "combo_id": c3["id"]})
        check(r.status_code == 200, f"C3 安装 {region}: {r.text}")
    sp = sample("zh-TW")
    check(sp["install"]["combo_id"] == c3["id"]
          and next(i for i in sp["items"] if i["key"] == "rv.glossary.01")["text"] == "儲存",
          "C3 安装后样例真实加载新组合，地区特译保留")
    counts["repress"] = 2

    # 删键清理：地区覆盖保留留痕、退出新包有效集、不绑同名键
    r = c.post("/api/keys", headers=h_pm, json={
        "key": "rv.orphan.demo", "page_code": "region", "context_tag": "region-page",
        "description": "将被删除的地区覆盖键", "sample_data": {}, "source_template": "Orphan term"})
    orphan_id = r.json()["id"]
    r = c.put(f"/api/regions/zh-TW/keys/{orphan_id}/override", headers=h_tr,
              json={"target_template": "孤儿术语"})
    check(r.status_code == 200, r.text)
    orphan_ov = r.json()["region_override"]["id"]
    check(c.post(f"/api/regions/overrides/{orphan_ov}/submit", headers=h_tr).status_code == 200, "孤儿覆盖送审")
    check(c.post(f"/api/regions/overrides/{orphan_ov}/review", params={"approve": "true"},
                 headers=h_rev, json={"comment": "批准"}).status_code == 200, "孤儿覆盖批准")
    check(c.delete(f"/api/keys/{orphan_id}", headers=h_pm).status_code == 200, "软删源键")
    c4 = c.post("/api/regions/combos", headers=h_pm, json={"page_code": "region"}).json()
    cleanup = c4["gate_report"]["cleanup_candidates"]
    check(any(x["key"] == "rv.orphan.demo" and x["region"] == "zh-TW" for x in cleanup),
          f"删除键的地区覆盖应列入清理候选，实际 {cleanup}")
    tw_pkg = next(p for p in c4["packages"] if p["language_code"] == "zh-TW" and p["kind"] == "region-overlay")
    manifest = c.get(f"/api/regions/packages/{tw_pkg['id']}/manifest", headers=h_pm).json()["manifest"]
    check(all(e["key"] != "rv.orphan.demo" for e in manifest["entries"]), "已删键覆盖退出新包有效集合")
    hidden = region_rows(c, h_pm, "zh-TW", include_deleted=True)
    check(any(r["key"] == "rv.orphan.demo" and r["mode"] == "override" for r in hidden),
          "删除后地区覆盖状态仍保留可查（留待清理）")
    counts["cleanup"] = 1
    return counts


# ---------- 运行器 ----------

def run_one(name: str) -> dict:
    tmp = tempfile.mkdtemp(prefix=f"region-e2e-{name}-")
    env = {**os.environ, "APP_DATA_DIR": tmp}
    code = (
        "import os, sys, json; "
        f"sys.path.insert(0, {BACKEND_DIR!r}); "
        f"from region_e2e_test import scenario_{name} as f; "
        "print('RESULT=' + json.dumps(f(), ensure_ascii=False))"
    )
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, cwd=BACKEND_DIR)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr)
        raise Fail(f"场景 {name} 失败")
    line = next(l for l in proc.stdout.splitlines() if l.startswith("RESULT="))
    return json.loads(line[len("RESULT="):])


def run_client_sim_demo() -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "client_sim.cli", "demo"],
        capture_output=True, text=True, cwd=BACKEND_DIR,
    )
    if proc.returncode != 0 or "CLIENT_SIM_DEMO_PASSED" not in proc.stdout:
        print(proc.stdout[-3000:])
        print(proc.stderr[-3000:])
        raise Fail("client_sim demo 失败")
    return {"client_sim_demo": "passed"}


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "all"
    names = SCENARIOS if target == "all" else (target,)
    summaries = {}
    for name in names:
        summaries[name] = run_one(name)
        print(f"[OK] 地区场景 {name}: {json.dumps(summaries[name], ensure_ascii=False)}")
    if target in ("all", "client_sim"):
        summaries["client_sim"] = run_client_sim_demo()
        print(f"[OK] 本地客户端模拟器双格式 demo: {json.dumps(summaries['client_sim'], ensure_ascii=False)}")
    print("\n===== 地区验证汇总 =====")
    for name, s in summaries.items():
        print(f"{name:20s} {json.dumps(s, ensure_ascii=False)}")
    print("REGION_E2E_ALL_PASSED")


if __name__ == "__main__":
    main()
