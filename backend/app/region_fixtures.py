"""包协议演示夹具：合法 flat / 合法 overlay 全量、缺基础包、引用错版本、依赖环、
同名键身份错配。API 的“包校验实验室”与 ``client_sim`` 的夹具生成器共用本模块，
保证本地客户端模拟与服务端校验看到同一份规范样例。"""

from __future__ import annotations

from typing import Any

from . import language_packages as lp
from .region_data import DATASET, GLOSSARY_KEYS, REGION_CODES


def _dataset_index() -> dict[str, dict[str, Any]]:
    return {row["key"]: row for row in DATASET}


def _pin_for(row: dict[str, Any], key_id: int, revision: int = 1) -> dict[str, Any]:
    return {
        "key": row["key"],
        "key_id": key_id,
        "source_revision": revision,
        "source_sha256": lp.source_fingerprint(row["source"]),
    }


def overlay_valid_all() -> list[dict[str, Any]]:
    """基础 100 + 三地区覆盖各 10（共 130 条目），引用元数据另计。"""
    idx = _dataset_index()
    base_entries = []
    for i, row in enumerate(DATASET):
        pin = _pin_for(row, key_id=2000 + i)
        base_entries.append(
            {**pin, "template": row["base_template"], "is_fallback": False}
        )
    base = lp.build_base_manifest(
        combo_no="FIX-COMBO-OVERLAY", package_no="FIX-BASE-ZHCN-V1", version="1.0.0",
        language="zh-CN", language_name="简体中文（基础）", entries=base_entries,
    )
    bundles = [base]
    for rcode in REGION_CODES:
        entries = []
        for key in GLOSSARY_KEYS:
            row = idx[key]
            key_id = 2000 + DATASET.index(row)
            pin = _pin_for(row, key_id=key_id)
            entries.append(
                {
                    **pin,
                    "decision": lp.DECISION_OVERRIDE,
                    "template": row["region_texts"][rcode],
                    "provenance": lp.PROV_REGION_OVERRIDE,
                    "review_status": "approved",
                    "needs_recheck": False,
                    "blank_approved": False,
                }
            )
        names = {"zh-TW": "繁體中文（台灣）", "zh-HK": "繁體中文（香港）", "zh-SG": "简体中文（新加坡）"}
        pkg = lp.build_overlay_manifest(
            combo_no="FIX-COMBO-OVERLAY",
            package_no=f"FIX-OV-{rcode.replace('-', '').upper()}-V1", version="1.0.0",
            region_code=rcode, region_name=names[rcode], base_language="zh-CN",
            base_package_no="FIX-BASE-ZHCN-V1", base_version="1.0.0", entries=entries,
        )
        bundles.append(pkg)
    return bundles


def flat_valid_zhtw() -> list[dict[str, Any]]:
    """平包：zh-TW 展开全部 100 条最终文本（10 条地区 + 90 条继承基础）。"""
    entries = []
    for i, row in enumerate(DATASET):
        pin = _pin_for(row, key_id=2000 + i)
        if row["region_texts"]:
            template = row["region_texts"]["zh-TW"]
            prov = lp.PROV_REGION_OVERRIDE
        else:
            template = row["base_template"]
            prov = lp.PROV_BASE_INHERITED
        entries.append({**pin, "template": template, "provenance": prov})
    pkg = lp.build_flat_manifest(
        combo_no="FIX-COMBO-FLAT", package_no="FIX-FLAT-ZHTW-V1", version="1.0.0",
        region_code="zh-TW", region_name="繁體中文（台灣）", entries=entries,
    )
    return [pkg]


def missing_base() -> list[dict[str, Any]]:
    """覆盖包引用了组合中不存在的基础包 -> MISSING_DEPENDENCY。"""
    row = _dataset_index()["rv.glossary.01"]
    pin = _pin_for(row, key_id=3001)
    ov = lp.build_overlay_manifest(
        combo_no="FIX-COMBO-NOMISS", package_no="FIX-OV-MISSING-V1", version="1.0.0",
        region_code="zh-TW", region_name="繁體中文（台灣）", base_language="zh-CN",
        base_package_no="FIX-BASE-GONE-V1", base_version="1.0.0",
        entries=[{
            **pin, "decision": lp.DECISION_OVERRIDE, "template": "儲存",
            "provenance": lp.PROV_REGION_OVERRIDE, "review_status": "approved",
        }],
    )
    return [ov]


def wrong_version() -> list[dict[str, Any]]:
    """覆盖包要求基础包 9.9.9，实际同包号提供 2.0.0 -> VERSION_MISMATCH。"""
    row = _dataset_index()["rv.glossary.01"]
    pin = _pin_for(row, key_id=3101)
    base = lp.build_base_manifest(
        combo_no="FIX-COMBO-VER", package_no="FIX-BASE-VER-V1", version="2.0.0",
        language="zh-CN", language_name="简体中文（基础）",
        entries=[{**pin, "template": "保存", "is_fallback": False}],
    )
    ov = lp.build_overlay_manifest(
        combo_no="FIX-COMBO-VER", package_no="FIX-OV-VER-V1", version="1.0.0",
        region_code="zh-TW", region_name="繁體中文（台灣）", base_language="zh-CN",
        base_package_no="FIX-BASE-VER-V1", base_version="9.9.9",
        entries=[{
            **pin, "decision": lp.DECISION_OVERRIDE, "template": "儲存",
            "provenance": lp.PROV_REGION_OVERRIDE, "review_status": "approved",
        }],
    )
    return [base, ov]


def dependency_cycle() -> list[dict[str, Any]]:
    """两个包互相 requires -> DEPENDENCY_CYCLE（附带种类不符）。"""
    a = {
        "format": lp.FORMAT_OVERLAY, "kind": lp.KIND_BASE,
        "package_no": "FIX-CYC-A", "combo_no": "FIX-COMBO-CYC", "version": "1.0.0",
        "language": "zh-CN", "language_name": "环 A（伪装基础包）",
        "requires": [{
            "package_no": "FIX-CYC-B", "version": "1.0.0",
            "format": lp.FORMAT_OVERLAY, "kind": lp.KIND_BASE,
        }],
        "entry_count": 0, "entries": [],
    }
    b = {
        "format": lp.FORMAT_OVERLAY, "kind": lp.KIND_OVERLAY,
        "package_no": "FIX-CYC-B", "combo_no": "FIX-COMBO-CYC", "version": "1.0.0",
        "language": "zh-TW", "language_name": "环 B（地区覆盖包）", "base_language": "zh-CN",
        "requires": [{
            "package_no": "FIX-CYC-A", "version": "1.0.0",
            "format": lp.FORMAT_OVERLAY, "kind": lp.KIND_BASE,
        }],
        "entry_count": 0, "entries": [],
    }
    lp.attach_checksum(a)
    lp.attach_checksum(b)
    return [a, b]


def identity_mismatch() -> list[dict[str, Any]]:
    """同名键但 key_id 不同（源键删除后同名新键）-> 覆盖条目隔离退出。"""
    row = _dataset_index()["rv.glossary.01"]
    base_pin = _pin_for(row, key_id=4001)
    base = lp.build_base_manifest(
        combo_no="FIX-COMBO-ID", package_no="FIX-BASE-ID-V1", version="1.0.0",
        language="zh-CN", language_name="简体中文（基础）",
        entries=[{**base_pin, "template": "保存", "is_fallback": False}],
    )
    overlay_pin = _pin_for(row, key_id=4999)  # 旧覆盖稿 pin 的是已删旧键 id
    ov = lp.build_overlay_manifest(
        combo_no="FIX-COMBO-ID", package_no="FIX-OV-ID-V1", version="1.0.0",
        region_code="zh-TW", region_name="繁體中文（台灣）", base_language="zh-CN",
        base_package_no="FIX-BASE-ID-V1", base_version="1.0.0",
        entries=[{
            **overlay_pin, "decision": lp.DECISION_OVERRIDE, "template": "儲存",
            "provenance": lp.PROV_REGION_OVERRIDE, "review_status": "approved",
        }],
    )
    return [base, ov]


def catalog() -> list[dict[str, Any]]:
    """返回校验实验室/CLI 演示用的场景目录（含每份包与期望错误码）。"""
    scenarios = [
        ("overlay_valid", "合法覆盖组合（基础100+三地区覆盖30）", overlay_valid_all(), []),
        ("flat_valid", "合法平包（zh-TW 全量 100 条，单包可装）", flat_valid_zhtw(), []),
        ("missing_base", "缺基础包（覆盖包引用的基础包不在组合中）", missing_base(), ["MISSING_DEPENDENCY"]),
        ("wrong_version", "引用错版本（要求 9.9.9，实际 2.0.0）", wrong_version(), ["VERSION_MISMATCH"]),
        ("cycle", "依赖环（A 与 B 互相引用）", dependency_cycle(), ["DEPENDENCY_CYCLE"]),
        ("identity_mismatch", "同名新键身份错配（旧覆盖不得绑定新键）", identity_mismatch(), ["KEY_IDENTITY_MISMATCH"]),
    ]
    out = []
    for name, title, bundles, expected in scenarios:
        report = lp.validate_bundle(bundles)
        out.append(
            {
                "name": name,
                "title": title,
                "expected_codes": expected,
                "manifests": bundles,
                "report": report,
            }
        )
    return out


def bundle_by_name(name: str) -> list[dict[str, Any]]:
    for item in catalog():
        if item["name"] == name:
            return item["manifests"]
    raise KeyError(f"未知夹具场景 {name}")
