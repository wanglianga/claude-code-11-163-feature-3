"""本地客户端模拟器命令行。

子命令：
  make-fixtures           生成 flat/overlay 与四类坏包夹具到 client_sim/fixtures
  demo                   一键演示全部规定场景（双格式、缺基础包、错版本、环、
                         同名键身份错配、断连原子性、两地区并行、撤回回退）
  install                安装一个包目录/夹具场景到本地客户端状态
  commit / abort         完成或放弃暂存安装
  withdraw               撤回当前地区包并回退上一次可用安装
  show                   查看某地区当前生效组合的逐键来源文本
  state                  查看客户端状态

示例：
  python -m client_sim.cli demo
  python -m client_sim.cli install --bundle fixtures/overlay_valid --region zh-TW
  python -m client_sim.cli show --region zh-TW --keys rv.glossary.01
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import language_packages as lp  # noqa: E402
from app import region_fixtures as rf  # noqa: E402
from client_sim.client import ClientInstallError, LocalClient  # noqa: E402

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"


class DemoFail(AssertionError):
    pass


def check(cond: bool, msg: str) -> None:
    if not cond:
        print(f"  [FAIL] {msg}")
        raise DemoFail(msg)
    ok(msg)


def ok(msg: str) -> None:
    print(f"  [OK] {msg}")


def _codes(report: dict[str, Any]) -> set[str]:
    return {e["code"] for e in report.get("errors", [])}


def run_demo(state_dir: str | None = None) -> dict[str, Any]:
    print("=" * 72)
    print("本地客户端模拟器 · 双格式协议演示（flat-v1 / overlay-v1）")
    print("=" * 72)
    tmp = tempfile.mkdtemp(prefix="client-sim-demo-") if state_dir is None else state_dir
    client = LocalClient(tmp)
    summary: dict[str, Any] = {}

    # 记账数字（题目固定规模）
    acct = lp.rework_accounting(key_count=100, region_count=3, overlay_directive_total=30)
    s = acct["seed_scale"]
    check(s["flat_total_text_entries"] == 300, "平包三地区共 300 条文本")
    check(s["overlay_payload_entries_total"] == 130, "覆盖方式 基础100+覆盖30=130 条目")
    ok(f"规模记账：平包 {s['flat_total_text_entries']} 条；覆盖 {s['overlay_payload_entries_total']} 条（引用元数据另计）")
    rw = acct["after_one_shared_base_text_change"]
    check(rw["flat"]["text_entries_redelivered"] == 300, "改一条基础文本：平包重交 300 条")
    check(rw["overlay"]["base_package_redeliver_entries"] == 100 and rw["overlay"]["region_pair_rechecks"] == 3,
          "改一条基础文本：覆盖重交基础 100 + 三地区重新核配对")
    ok("改共同基础文本工作量：平包 3×100=300；覆盖 基础100 + 3 次地区配对复核（非零工作）")

    # 场景 1：flat 平包单包安装（客户端理解第一种格式）
    print("\n[场景1] flat-v1 平包：zh-TW 单包安装，无运行时依赖")
    flat = rf.bundle_by_name("flat_valid")
    res = client.install(flat, "zh-TW")
    show = client.show("zh-TW", ["rv.glossary.01", "rv.action.01", "rv.tpl.welcome"])
    check(show["count"] == 100, f"平包应展开 100 条最终文本，实际 {show['count']}")
    check(show["messages"]["rv.glossary.01"]["template"] == "儲存", "平包地区特译 rv.glossary.01=儲存")
    check(show["messages"]["rv.glossary.01"]["provenance"] == lp.PROV_REGION_OVERRIDE, "来源标注 region_override")
    check(show["messages"]["rv.action.01"]["template"] == "打开", "90 条共享键取基础文本 打开")
    check(show["messages"]["rv.action.01"]["provenance"] == lp.PROV_BASE_INHERITED, "共享键来源 base_inherited")
    ok("平包安装成功：100 条完整结果，地区/基础来源可解释")
    summary["flat_install"] = {"count": show["count"], "attempt": res["attempt_id"]}

    # 场景 2：overlay 组合安装（本项目生成协议），两地区并行
    print("\n[场景2] overlay-v1：基础包 + 三地区覆盖，zh-TW / zh-HK 并行安装原子对")
    overlay_all = rf.overlay_valid_all()
    r_tw = client.install(overlay_all, "zh-TW")
    r_hk = client.install(overlay_all, "zh-HK")
    tw = client.show("zh-TW")["messages"]
    hk = client.show("zh-HK")["messages"]
    check(tw["rv.glossary.01"]["template"] == "儲存", "zh-TW overlay 特译=儲存")
    check(hk["rv.glossary.02"]["template"] == "軟件", "zh-HK overlay 特译 rv.glossary.02=軟件")
    check(tw["rv.nav.01"]["template"] == "首页", "zh-TW 未覆盖键继承基础 首页")
    check(tw["rv.glossary.01"]["provenance"] == lp.PROV_REGION_OVERRIDE, "overlay 地区条目来源正确")
    check(r_tw["package_nos"]["base"] == "FIX-BASE-ZHCN-V1", "记录实际基础包号")
    check(r_tw["package_nos"]["region"] == "FIX-OV-ZHTW-V1", "记录实际地区覆盖包号")
    check(r_hk["package_nos"]["region"] == "FIX-OV-ZHHK-V1", "香港地区包号独立")
    ok(f"zh-TW 安装 {r_tw['package_nos']}")
    ok(f"zh-HK 安装 {r_hk['package_nos']}（两地区并行、互不覆盖）")
    summary["overlay_parallel"] = {"zh-TW": r_tw["package_nos"], "zh-HK": r_hk["package_nos"]}

    # 场景 3：缺基础包
    print("\n[场景3] 缺基础包：覆盖包引用的基础包不在组合中")
    before = client.active("zh-SG")
    try:
        client.install(rf.missing_base(), "zh-TW")
        check(False, "缺基础包必须被拒绝")
    except ClientInstallError as e:
        check("MISSING_DEPENDENCY" in _codes(e.report), f"应报 MISSING_DEPENDENCY，实际 {_codes(e.report)}")
        ok("校验拒绝 MISSING_DEPENDENCY：少一个包不能混用")
    check(client.active("zh-TW").attempt_id == r_tw["attempt_id"], "被拒绝后 zh-TW 旧组合不变")
    summary["missing_base"] = "MISSING_DEPENDENCY blocked"

    # 场景 4：引用错版本
    print("\n[场景4] 引用错版本：覆盖要求 9.9.9，基础实际 2.0.0")
    try:
        client.install(rf.wrong_version(), "zh-TW")
        check(False, "错版本必须被拒绝")
    except ClientInstallError as e:
        check("VERSION_MISMATCH" in _codes(e.report), f"应报 VERSION_MISMATCH，实际 {_codes(e.report)}")
        ok("校验拒绝 VERSION_MISMATCH：版本必须精确配对")
    summary["wrong_version"] = "VERSION_MISMATCH blocked"

    # 场景 5：依赖环
    print("\n[场景5] 依赖环：两个包互相 requires")
    try:
        client.install(rf.dependency_cycle(), "zh-TW")
        check(False, "依赖环必须被拒绝")
    except ClientInstallError as e:
        check("DEPENDENCY_CYCLE" in _codes(e.report), f"应报 DEPENDENCY_CYCLE，实际 {_codes(e.report)}")
        ok("环检测拒绝 DEPENDENCY_CYCLE 并给出环路径")
    summary["cycle"] = "DEPENDENCY_CYCLE blocked"

    # 场景 6：同名新键身份错配 -> 旧覆盖退出有效集合
    print("\n[场景6] 源键删除后出现同名新键：旧地区覆盖不得悄悄绑定")
    id_bundle = rf.identity_mismatch()
    report = lp.validate_bundle(id_bundle)
    qcodes = {q["code"] for q in report["quarantined_entries"]}
    check("KEY_IDENTITY_MISMATCH" in qcodes, f"应隔离 KEY_IDENTITY_MISMATCH，实际 {qcodes}")
    r_id = client.install(id_bundle, "zh-TW")  # 致命错误为空，可安装，但错配条目被隔离
    msg = client.show("zh-TW")["messages"]
    check(msg["rv.glossary.01"]["template"] == "保存",
          "身份错配的旧覆盖被隔离，该键保持基础包文本 保存，不绑同名新键")
    check(msg["rv.glossary.01"]["provenance"] == lp.PROV_BASE_INHERITED, "隔离后来源回到基础")
    ok("错配覆盖条目退出有效集合并留痕；其余完整结果仍可安装")
    summary["identity"] = {"quarantined": sorted(qcodes), "effective_key": msg["rv.glossary.01"]["template"]}
    # 恢复 zh-TW 的正常 overlay 组合（演示客户端最终状态保持正确组合）
    client.install(overlay_all, "zh-TW")

    # 场景 7：安装中断 + 原子性 + 重试提交
    print("\n[场景7] 安装时断开：旧完整组合继续用，新组合不半放；随后重试提交")
    sg_first = client.install(overlay_all, "zh-SG")
    first_attempt = sg_first["attempt_id"]
    interrupted = client.install(overlay_all, "zh-SG", fault="disconnect_after_stage")
    check(interrupted["interrupted"] is True, "应返回中断响应")
    check(client.active("zh-SG").attempt_id == first_attempt, "中断后生效指针仍是旧组合")
    check(interrupted["attempt_id"] in {p.name for p in (client.root / "staging").iterdir() if p.is_dir()},
          "新组合完整留在暂存区而非半成品覆盖")
    ok(f"断连后 zh-SG 仍加载旧组合 attempt={first_attempt}")
    committed = client.commit(interrupted["attempt_id"])
    check(committed["package_nos"]["region"] == "FIX-OV-ZHSG-V1", "重试提交记录实际地区包号")
    check(client.active("zh-SG").attempt_id == interrupted["attempt_id"], "提交后指针原子切到新组合")
    ok("重试提交成功，指针原子切换")
    summary["disconnect_atomic"] = {"first": first_attempt, "staged": interrupted["attempt_id"],
                                    "committed": committed["attempt_id"]}

    # 场景 8：撤回当前包 -> 最后一次可用安装
    print("\n[场景8] 撤回当前包：回退到上一次可用完整组合")
    wd = client.withdraw("zh-SG")
    check(wd["restored"] == first_attempt, f"撤回应回指 {first_attempt}，实际 {wd.get('restored')}")
    sg = client.show("zh-SG")
    check(sg["attempt_id"] == first_attempt, "撤回后生效的是最后一次可用安装")
    check(sg["messages"]["rv.glossary.01"]["template"] == "储存", "回退后 zh-SG 特译=储存")
    ok(f"撤回 {wd['withdrew']} -> 恢复 {wd['restored']}，地区结果完整可解释")
    summary["withdraw"] = wd

    print("\n" + "=" * 72)
    print("CLIENT_SIM_DEMO_PASSED")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


# ---------- 简单 CLI ----------

def cmd_demo(args: argparse.Namespace) -> int:
    # 演示始终使用全新临时状态目录，保证场景可重复、断言不依赖历史运行。
    run_demo(None)
    return 0


def cmd_make_fixtures(args: argparse.Namespace) -> int:
    from client_sim.make_fixtures import main as make_main

    sys.argv = ["make_fixtures", "--out", args.out]
    return make_main()


def cmd_install(args: argparse.Namespace) -> int:
    client = LocalClient(args.state)
    source = args.bundle
    if not Path(source).exists() and (FIXTURE_DIR / source).exists():
        source = str(FIXTURE_DIR / source)
    try:
        res = client.install(source, args.region, fault=args.fault)
    except ClientInstallError as e:
        print(json.dumps(e.report, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def cmd_commit(args: argparse.Namespace) -> int:
    client = LocalClient(args.state)
    print(json.dumps(client.commit(args.attempt), ensure_ascii=False, indent=2))
    return 0


def cmd_abort(args: argparse.Namespace) -> int:
    client = LocalClient(args.state)
    print(json.dumps(client.abort(args.attempt), ensure_ascii=False, indent=2))
    return 0


def cmd_withdraw(args: argparse.Namespace) -> int:
    client = LocalClient(args.state)
    print(json.dumps(client.withdraw(args.region), ensure_ascii=False, indent=2))
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    client = LocalClient(args.state)
    keys = args.keys.split(",") if args.keys else None
    print(json.dumps(client.show(args.region, keys), ensure_ascii=False, indent=2))
    return 0


def cmd_state(args: argparse.Namespace) -> int:
    client = LocalClient(args.state)
    print(json.dumps(client.state(), ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="语言包本地客户端模拟器（双格式）")
    ap.add_argument("--state", default=str(Path(tempfile.gettempdir()) / "client-sim-state"),
                    help="客户端本地状态目录")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("demo", help="运行全部演示场景")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("make-fixtures", help="生成夹具包")
    p.add_argument("--out", default=str(FIXTURE_DIR))
    p.set_defaults(func=cmd_make_fixtures)

    p = sub.add_parser("install", help="安装包")
    p.add_argument("--bundle", required=True, help="夹具名或包目录/文件")
    p.add_argument("--region", required=True)
    p.add_argument("--fault", choices=["disconnect_after_stage"], default=None)
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("commit", help="提交暂存尝试")
    p.add_argument("attempt")
    p.set_defaults(func=cmd_commit)

    p = sub.add_parser("abort", help="放弃暂存尝试")
    p.add_argument("attempt")
    p.set_defaults(func=cmd_abort)

    p = sub.add_parser("withdraw", help="撤回当前地区包")
    p.add_argument("--region", required=True)
    p.set_defaults(func=cmd_withdraw)

    p = sub.add_parser("show", help="查看生效组合")
    p.add_argument("--region", required=True)
    p.add_argument("--keys", default="")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("state", help="查看客户端状态")
    p.set_defaults(func=cmd_state)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
