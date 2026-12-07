"""语言包交付协议内核（纯标准库；服务端生成器与本地客户端模拟器共用）。

本任务实现者选择 **overlay-v1（基础包 + 地区覆盖包）** 作为项目实际生成协议；
但本内核与 ``client_sim`` 同时能读 **flat-v1（平包）**，用于客户端模拟与规范对照。

两种格式
--------
flat-v1（平包 / 自包含）::

    {
      "format": "flat-v1", "kind": "flat-region",
      "package_no": "LP-FLAT-ZHTW-...", "language": "zh-TW", "version": "1.0.0",
      "combo_no": "COMBO-...", "entry_count": 100,
      "entries": [{"key", "key_id", "source_revision", "source_sha256",
                   "template", "provenance"}],
      "checksum": "sha256:<hex>"
    }

每个地区一个包，entries 展开该地区**全部最终文本**（三地区各 100，共 300 条）。
单包即可安装，无运行时依赖；代价是共享文字重复传输。

overlay-v1（覆盖包）::

    基础包 kind="base"：entries 为基础语言全部最终文本（100 条）。
    地区覆盖包 kind="region-overlay"：entries 只含地区差异决策
      decision="override"      -> 明确地区译文（template 为地区模板）
      decision="force_source"  -> 明确回原文（template 快照为当前原文）
    覆盖包用 requires=[{"package_no", "version", "format"}] **精确引用**基础包；
    安装端必须校验依赖存在、版本精确一致、依赖图无环、条目键身份配对，
    并把基础包与覆盖包作为**原子对**提交，少一个包/错版本都不能混用。

计数（种子数据集）：平包 3×100=300 条文本；覆盖方式 基础 100 + 地区差异 3×10=30
= 130 条条目，另有 requires 引用与每条 key_id/source 指纹等元数据（另计）。
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

FORMAT_FLAT = "flat-v1"
FORMAT_OVERLAY = "overlay-v1"

KIND_FLAT_REGION = "flat-region"
KIND_BASE = "base"
KIND_OVERLAY = "region-overlay"

DECISION_OVERRIDE = "override"
DECISION_FORCE_SOURCE = "force_source"

# 解析来源（与平台逐键预览的 provenance 对齐）
PROV_REGION_OVERRIDE = "region_override"
PROV_REGION_FORCE_SOURCE = "region_force_source"
PROV_BASE_INHERITED = "base_inherited"
PROV_SOURCE_FALLBACK = "source_fallback"
PROV_FLAT = "flat_package"


class PackageProtocolError(ValueError):
    """清单结构/校验错误，code 供客户端与界面分类展示。"""

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"[{code}] {message}")


# ---------- 序列化 / 校验和 ----------

def canonical_dumps(obj: Any) -> str:
    """跨实现稳定的规范化 JSON（排序键、无空白、ensure_ascii=False）。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def source_fingerprint(source_template: Any) -> str:
    """原文模板的稳定指纹：同一规范模板无论输入顺序如何都得到同一哈希。"""
    return hashlib.sha256(canonical_dumps(source_template).encode("utf-8")).hexdigest()


def checksum_of(manifest: dict[str, Any]) -> str:
    """对去掉 checksum 字段后的清单计算 sha256。"""
    body = {k: v for k, v in manifest.items() if k != "checksum"}
    return "sha256:" + hashlib.sha256(canonical_dumps(body).encode("utf-8")).hexdigest()


def attach_checksum(manifest: dict[str, Any]) -> dict[str, Any]:
    manifest.pop("checksum", None)
    manifest["checksum"] = checksum_of(manifest)
    return manifest


def verify_checksum(manifest: dict[str, Any]) -> None:
    given = manifest.get("checksum")
    if not given:
        raise PackageProtocolError("CHECKSUM_MISSING", f"包 {manifest.get('package_no')} 缺少 checksum")
    expected = checksum_of(manifest)
    if given != expected:
        raise PackageProtocolError(
            "CHECKSUM_MISMATCH",
            f"包 {manifest.get('package_no')} 校验和不一致：清单可能被篡改或传输不完整",
        )


# ---------- 清单构造（服务端生成器使用） ----------

def _pin(key: str, key_id: int, source_revision: int, source_template: Any) -> dict[str, Any]:
    return {
        "key": key,
        "key_id": int(key_id),
        "source_revision": int(source_revision),
        "source_sha256": source_fingerprint(source_template),
    }


def build_base_manifest(
    *,
    combo_no: str,
    package_no: str,
    version: str,
    language: str,
    language_name: str,
    entries: list[dict[str, Any]],
    created_at: str = "",
) -> dict[str, Any]:
    """overlay-v1 基础包：entries 每项含 pin + 最终 template（基础语言完整文本）。"""
    manifest = {
        "format": FORMAT_OVERLAY,
        "kind": KIND_BASE,
        "package_no": package_no,
        "combo_no": combo_no,
        "version": version,
        "language": language,
        "language_name": language_name,
        "entry_count": len(entries),
        "entries": sorted(entries, key=lambda e: e["key"]),
    }
    if created_at:
        manifest["created_at"] = created_at
    return attach_checksum(manifest)


def build_overlay_manifest(
    *,
    combo_no: str,
    package_no: str,
    version: str,
    region_code: str,
    region_name: str,
    base_language: str,
    base_package_no: str,
    base_version: str,
    entries: list[dict[str, Any]],
    created_at: str = "",
) -> dict[str, Any]:
    """overlay-v1 地区覆盖包：只含差异决策，并精确引用配对基础包。"""
    manifest = {
        "format": FORMAT_OVERLAY,
        "kind": KIND_OVERLAY,
        "package_no": package_no,
        "combo_no": combo_no,
        "version": version,
        "language": region_code,
        "language_name": region_name,
        "base_language": base_language,
        "requires": [
            {
                "package_no": base_package_no,
                "version": base_version,
                "format": FORMAT_OVERLAY,
                "kind": KIND_BASE,
            }
        ],
        "entry_count": len(entries),
        "entries": sorted(entries, key=lambda e: e["key"]),
    }
    if created_at:
        manifest["created_at"] = created_at
    return attach_checksum(manifest)


def build_flat_manifest(
    *,
    combo_no: str,
    package_no: str,
    version: str,
    region_code: str,
    region_name: str,
    entries: list[dict[str, Any]],
    created_at: str = "",
) -> dict[str, Any]:
    """flat-v1 平包：地区全部最终文本自包含展开。"""
    manifest = {
        "format": FORMAT_FLAT,
        "kind": KIND_FLAT_REGION,
        "package_no": package_no,
        "combo_no": combo_no,
        "version": version,
        "language": region_code,
        "language_name": region_name,
        "entry_count": len(entries),
        "entries": sorted(entries, key=lambda e: e["key"]),
    }
    if created_at:
        manifest["created_at"] = created_at
    return attach_checksum(manifest)


def make_base_entry(
    *, key: str, key_id: int, source_revision: int, source_template: Any, template: Any,
    is_fallback: bool = False,
) -> dict[str, Any]:
    e = _pin(key, key_id, source_revision, source_template)
    e["template"] = template
    e["is_fallback"] = bool(is_fallback)
    return e


def make_overlay_entry(
    *,
    key: str,
    key_id: int,
    source_revision: int,
    source_template: Any,
    decision: str,
    template: Any,
    provenance: str,
    review_status: str = "",
    needs_recheck: bool = False,
    blank_approved: bool = False,
) -> dict[str, Any]:
    if decision not in (DECISION_OVERRIDE, DECISION_FORCE_SOURCE):
        raise PackageProtocolError("BAD_DECISION", f"未知地区决策 {decision!r}")
    e = _pin(key, key_id, source_revision, source_template)
    e.update(
        {
            "decision": decision,
            "template": template,
            "provenance": provenance,
            "review_status": review_status,
            "needs_recheck": bool(needs_recheck),
            "blank_approved": bool(blank_approved),
        }
    )
    return e


def make_flat_entry(
    *,
    key: str,
    key_id: int,
    source_revision: int,
    source_template: Any,
    template: Any,
    provenance: str,
) -> dict[str, Any]:
    e = _pin(key, key_id, source_revision, source_template)
    e["template"] = template
    e["provenance"] = provenance
    return e


# ---------- 解析 ----------

def parse_manifest(obj: Any) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise PackageProtocolError("NOT_OBJECT", "语言包清单必须是 JSON 对象")
    fmt = obj.get("format")
    if fmt not in (FORMAT_FLAT, FORMAT_OVERLAY):
        raise PackageProtocolError(
            "UNKNOWN_FORMAT", f"不认识的包格式 {fmt!r}，客户端同时支持 {FORMAT_FLAT} / {FORMAT_OVERLAY}"
        )
    for field in ("package_no", "version", "language", "entries"):
        if field not in obj:
            raise PackageProtocolError("MISSING_FIELD", f"清单缺少必填字段 {field}（包 {obj.get('package_no')}）")
    if not isinstance(obj["entries"], list):
        raise PackageProtocolError("BAD_ENTRIES", f"包 {obj['package_no']} 的 entries 必须是数组")
    if obj.get("entry_count") != len(obj["entries"]):
        raise PackageProtocolError(
            "ENTRY_COUNT_MISMATCH",
            f"包 {obj['package_no']} 声明 entry_count={obj.get('entry_count')}，实际 {len(obj['entries'])}",
        )
    return obj


def load_manifest_file(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return parse_manifest(json.load(fh))


# ---------- 依赖校验 / 环检测 / 键身份配对 ----------

def _find_cycles(graph: dict[str, list[str]]) -> list[list[str]]:
    """返回图中所有有向环（每个环一条路径，节点用 package_no）。"""
    cycles: list[list[str]] = []
    state: dict[str, int] = {}  # 0=未访问 1=在当前栈 2=完成
    stack: list[str] = []

    def dfs(node: str) -> None:
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, []):
            if state.get(nxt, 0) == 1:
                idx = stack.index(nxt)
                cycles.append(stack[idx:] + [nxt])
            elif state.get(nxt, 0) == 0:
                dfs(nxt)
        stack.pop()
        state[node] = 2

    for node in graph:
        if state.get(node, 0) == 0:
            dfs(node)
    return cycles


def validate_bundle(manifests: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """校验一组待安装包。返回结构化报告；``ok=True`` 仅表示无致命错误。

    致命错误 errors：格式/结构、校验和、缺依赖、版本不匹配、依赖种类不符、依赖环。
    条目级问题 quarantined：键不在基础包 / key_id 身份不符 / 源指纹不符——
    这些覆盖条目从有效集合退出，但不阻止其余完整组合安装。
    """
    manifest_list: list[dict[str, Any]] = []
    parse_errors: list[dict[str, str]] = []
    for raw in manifests:
        try:
            manifest_list.append(parse_manifest(raw))
        except PackageProtocolError as exc:
            parse_errors.append({"code": exc.code, "message": str(exc), "package": (raw or {}).get("package_no", "?")})

    errors: list[dict[str, Any]] = list(parse_errors)
    by_no: dict[str, dict[str, Any]] = {}
    duplicates: list[str] = []
    for m in manifest_list:
        no = m["package_no"]
        if no in by_no:
            duplicates.append(no)
            errors.append({"code": "DUPLICATE_PACKAGE", "package": no, "message": f"包号 {no} 在同一组合中出现多次"})
        else:
            by_no[no] = m

    # 校验和
    for m in manifest_list:
        try:
            verify_checksum(m)
        except PackageProtocolError as exc:
            errors.append({"code": exc.code, "package": m.get("package_no"), "message": str(exc)})

    # 依赖边与逐项引用检查
    graph: dict[str, list[str]] = {m["package_no"]: [] for m in manifest_list}
    for m in manifest_list:
        for req in m.get("requires", []) or []:
            req_no = req.get("package_no", "?")
            graph[m["package_no"]].append(req_no)
            target = by_no.get(req_no)
            if target is None:
                errors.append(
                    {
                        "code": "MISSING_DEPENDENCY",
                        "package": m["package_no"],
                        "message": (
                            f"{m['package_no']}（{m.get('language')} 覆盖包）依赖基础包 {req_no}"
                            f"@{req.get('version')}，但组合中缺少该包——少一个包不能混用"
                        ),
                        "required": req,
                    }
                )
                continue
            if req.get("version") and target.get("version") != req["version"]:
                errors.append(
                    {
                        "code": "VERSION_MISMATCH",
                        "package": m["package_no"],
                        "message": (
                            f"引用错版本：{m['package_no']} 要求 {req_no}@{req['version']}，"
                            f"实际提供 {target.get('version')}"
                        ),
                        "required_version": req.get("version"),
                        "actual_version": target.get("version"),
                    }
                )
            if req.get("format") and target.get("format") != req["format"]:
                errors.append(
                    {
                        "code": "FORMAT_INCOMPATIBLE",
                        "package": m["package_no"],
                        "message": f"依赖 {req_no} 格式为 {target.get('format')}，与要求 {req.get('format')} 不兼容",
                    }
                )
            if req.get("kind") and target.get("kind") != req["kind"]:
                errors.append(
                    {
                        "code": "DEPENDENCY_KIND_MISMATCH",
                        "package": m["package_no"],
                        "message": f"依赖 {req_no} 的种类是 {target.get('kind')}，要求 {req.get('kind')}",
                    }
                )

    for cycle in _find_cycles(graph):
        errors.append(
            {
                "code": "DEPENDENCY_CYCLE",
                "package": cycle[0],
                "message": "依赖图存在环：" + " -> ".join(cycle),
                "cycle": cycle,
            }
        )

    # 键身份配对（覆盖包 -> 其基础包）
    quarantined: list[dict[str, Any]] = []
    for m in manifest_list:
        if m.get("kind") != KIND_OVERLAY:
            continue
        reqs = m.get("requires", []) or []
        base = None
        for req in reqs:
            cand = by_no.get(req.get("package_no"))
            if cand and cand.get("kind") == KIND_BASE:
                base = cand
                break
        if base is None:
            continue  # 缺基础包已在 errors 中报告
        base_by_key = {e["key"]: e for e in base["entries"]}
        for e in m["entries"]:
            key = e["key"]
            b = base_by_key.get(key)
            if b is None:
                quarantined.append(
                    {
                        "package": m["package_no"], "key": key, "code": "KEY_NOT_IN_BASE",
                        "message": f"覆盖键 {key} 不在基础包有效集合中，该覆盖退出新包",
                    }
                )
                continue
            if b.get("key_id") != e.get("key_id"):
                quarantined.append(
                    {
                        "package": m["package_no"], "key": key, "code": "KEY_IDENTITY_MISMATCH",
                        "message": (
                            f"同名键 {key} 的 key_id 不一致（覆盖 pin={e.get('key_id')}，"
                            f"基础包={b.get('key_id')}）：源键删除后不得悄悄绑到同名新键，覆盖留待清理"
                        ),
                    }
                )
                continue
            if b.get("source_revision") != e.get("source_revision") or b.get("source_sha256") != e.get("source_sha256"):
                quarantined.append(
                    {
                        "package": m["package_no"], "key": key, "code": "SOURCE_PIN_MISMATCH",
                        "message": f"覆盖键 {key} 与基础包的原文版本/指纹不配对，需重新核配对后才能生效",
                    }
                )

    region_summary = [
        {
            "package_no": m["package_no"],
            "format": m["format"],
            "kind": m["kind"],
            "language": m["language"],
            "version": m["version"],
            "entry_count": m["entry_count"],
        }
        for m in manifest_list
    ]
    return {
        "ok": not errors,
        "errors": errors,
        "quarantined_entries": quarantined,
        "packages": region_summary,
        "dependency_graph": graph,
    }


# ---------- 客户端解析：把包组合解析成每地区最终文本 ----------

def resolve_bundle(manifests: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """把一组包解析为 ``{region_code: {language, packages, messages: {key: entry}}}``。

    - flat-v1：直接取 entries（provenance 保留包内标注）；
    - overlay-v1：先铺基础包全部条目（来源 base_inherited），再逐条应用覆盖决策；
      被隔离（键身份不配对等）的覆盖条目不参与有效集合。
    调用方应先 ``validate_bundle``；本函数对缺基础包等情况抛 PackageProtocolError。
    """
    manifest_list = [parse_manifest(m) for m in manifests]
    by_no = {m["package_no"]: m for m in manifest_list}
    report = validate_bundle(manifest_list)
    quarantined_keys = {
        (q["package"], q["key"]) for q in report["quarantined_entries"]
    }

    result: dict[str, dict[str, Any]] = {}

    for m in manifest_list:
        if m["format"] == FORMAT_FLAT and m["kind"] == KIND_FLAT_REGION:
            messages: dict[str, Any] = {}
            for e in m["entries"]:
                messages[e["key"]] = {
                    "template": e["template"],
                    "provenance": e.get("provenance", PROV_FLAT),
                    "source_revision": e.get("source_revision"),
                    "key_id": e.get("key_id"),
                }
            result[m["language"]] = {
                "language": m["language"],
                "language_name": m.get("language_name", ""),
                "format": FORMAT_FLAT,
                "packages": [m["package_no"]],
                "versions": {m["package_no"]: m["version"]},
                "messages": messages,
                "quarantined": [q for q in report["quarantined_entries"] if q["package"] == m["package_no"]],
            }

    for m in manifest_list:
        if m["kind"] != KIND_OVERLAY:
            continue
        reqs = m.get("requires", []) or []
        base = None
        for req in reqs:
            cand = by_no.get(req.get("package_no"))
            if cand and cand.get("kind") == KIND_BASE:
                base = cand
                break
        if base is None:
            raise PackageProtocolError(
                "BASE_MISSING_FOR_RESOLVE",
                f"覆盖包 {m['package_no']} 找不到配对基础包，无法解析完整结果",
            )
        region = m["language"]
        slot = result.setdefault(
            region,
            {
                "language": region,
                "language_name": m.get("language_name", ""),
                "format": FORMAT_OVERLAY,
                "packages": [base["package_no"], m["package_no"]],
                "versions": {base["package_no"]: base["version"], m["package_no"]: m["version"]},
                "messages": {},
                "quarantined": [],
            },
        )
        # 基础铺底（若该地区已由 flat 包提供则不覆盖；同一地区不应混装两种格式）
        if not slot["messages"]:
            for e in base["entries"]:
                slot["messages"][e["key"]] = {
                    "template": e["template"],
                    "provenance": PROV_BASE_INHERITED,
                    "source_revision": e.get("source_revision"),
                    "key_id": e.get("key_id"),
                }
        for e in m["entries"]:
            if (m["package_no"], e["key"]) in quarantined_keys:
                continue
            if e.get("decision") == DECISION_FORCE_SOURCE:
                prov = PROV_REGION_FORCE_SOURCE
            else:
                prov = e.get("provenance") or PROV_REGION_OVERRIDE
            slot["messages"][e["key"]] = {
                "template": e["template"],
                "provenance": prov,
                "source_revision": e.get("source_revision"),
                "key_id": e.get("key_id"),
                "blank_approved": e.get("blank_approved", False),
                "review_status": e.get("review_status", ""),
                "needs_recheck": e.get("needs_recheck", False),
            }
        slot["quarantined"] = [
            q for q in report["quarantined_entries"] if q["package"] == m["package_no"]
        ]

    return result


# ---------- 工作量记账（题目给定数字的程序化核对） ----------

def rework_accounting(*, key_count: int, region_count: int, overlay_directive_total: int) -> dict[str, Any]:
    """改一条共同基础文本后，两种包组织方式的重交/重核工作量。"""
    return {
        "seed_scale": {
            "keys_per_region": key_count,
            "regions": region_count,
            "flat_total_text_entries": key_count * region_count,
            "overlay_base_entries": key_count,
            "overlay_region_directive_entries": overlay_directive_total,
            "overlay_payload_entries_total": key_count + overlay_directive_total,
        },
        "after_one_shared_base_text_change": {
            "flat": {
                "regenerate_packages": region_count,
                "text_entries_redelivered": key_count * region_count,
                "per_region_full_entries": key_count,
                "description": "平包每地区都是自包含全量，三个地区各重交 100 条，共 300 条文本",
            },
            "overlay": {
                "base_package_redeliver_entries": key_count,
                "region_pair_rechecks": region_count,
                "reference_repins": region_count,
                "description": (
                    "覆盖方式重交基础包 100 条；三个地区覆盖包差异文本不必重写，"
                    "但必须用新基础包号/版本重新原子配对，并逐地区复核依赖、版本与键身份——引用校验是真实工作"
                ),
            },
        },
    }
