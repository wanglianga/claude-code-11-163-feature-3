"""本地客户端模拟（Web 演示端）：包安装状态机。

语义与 ``client_sim`` 文件客户端一致，并额外把每次安装的**实际包号/地区/解析快照**
落库，供“虚构产品页面”真实加载已安装组合：

- 安装先把整组包写入 ``client_state/<client>/staging/<attempt>/``（准备中的新组合），
  并写 status=staging 的流水；此时生效指针与旧安装目录完全不动；
- 提交时把快照写入 ``installed/<region>/<record_id>/``，用 ``current.json`` 临时文件+
  os.replace 原子换指针，并在一个事务里切换 ClientActiveInstall；
- ``fault=disconnect_after_stage`` 模拟安装传输中断：停在暂存，旧完整组合继续可用；
  可随后 commit（重试完成）或 abort（清理暂存）；
- 撤回当前包：追加 withdraw 流水，指针回指上一次成功安装（最后一次可用安装）。
"""

from __future__ import annotations

import json
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import i18n_template as tpl
from . import language_packages as lp
from .database import DATA_DIR
from .models import ClientActiveInstall, ClientInstallRecord, EventLog
from .services import ServiceError

DEFAULT_CLIENT = "web-demo"


def _root(client_id: str) -> Path:
    p = Path(DATA_DIR) / "client_state" / client_id
    (p / "staging").mkdir(parents=True, exist_ok=True)
    (p / "installed").mkdir(parents=True, exist_ok=True)
    return p


def _atomic_write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _record_summary(rec: ClientInstallRecord | None) -> dict[str, Any] | None:
    if rec is None:
        return None
    return {
        "record_id": rec.id,
        "client_id": rec.client_id,
        "region_code": rec.region_code,
        "action": rec.action,
        "status": rec.status,
        "combo_id": rec.combo_id,
        "attempt_id": rec.attempt_id,
        "package_nos": json.loads(rec.package_nos or "{}"),
        "versions": json.loads(rec.versions or "{}"),
        "fault": rec.fault,
        "actor": rec.actor,
        "detail": rec.detail,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "provenance_counts": _provenance_counts(rec.effective_snapshot),
    }


def _provenance_counts(snapshot: str | None) -> dict[str, int]:
    if not snapshot:
        return {}
    try:
        messages = json.loads(snapshot).get("messages", {})
    except json.JSONDecodeError:
        return {}
    counts: dict[str, int] = {}
    for entry in messages.values():
        prov = entry.get("provenance", "unknown")
        counts[prov] = counts.get(prov, 0) + 1
    return counts


def _active_row(db: Session, client_id: str, region: str) -> ClientActiveInstall | None:
    return db.scalar(
        select(ClientActiveInstall).where(
            ClientActiveInstall.client_id == client_id,
            ClientActiveInstall.region_code == region,
        )
    )


def active_summary(db: Session, client_id: str, region: str) -> dict[str, Any] | None:
    row = _active_row(db, client_id, region)
    if not row:
        return None
    return _record_summary(db.get(ClientInstallRecord, row.record_id))


def _package_identity(manifests: list[dict[str, Any]], region: str) -> tuple[dict[str, str], dict[str, str]]:
    """从清单中识别该地区原子对的实际包号与版本（flat 单包 / overlay 基础+覆盖）。"""
    nos: dict[str, str] = {}
    vers: dict[str, str] = {}
    for m in manifests:
        if m.get("language") == region and m.get("kind") == lp.KIND_OVERLAY:
            nos["region"] = m["package_no"]
            vers[m["package_no"]] = m["version"]
            for req in m.get("requires", []):
                # 覆盖包的 requires 精确给出配对基础包号与版本
                nos["base"] = req["package_no"]
                vers[req["package_no"]] = req["version"]
        elif m.get("language") == region and m.get("kind") == lp.KIND_FLAT_REGION:
            nos["flat"] = m["package_no"]
            vers[m["package_no"]] = m["version"]
    if "base" not in nos:
        bases = [m for m in manifests if m.get("kind") == lp.KIND_BASE]
        if len(bases) == 1:
            nos["base"] = bases[0]["package_no"]
            vers[bases[0]["package_no"]] = bases[0]["version"]
    return nos, vers


def stage_install(
    db: Session,
    *,
    client_id: str,
    region: str,
    manifests: list[dict[str, Any]],
    actor: str = DEFAULT_CLIENT,
    combo_id: int | None = None,
    fault: str | None = None,
) -> dict[str, Any]:
    """校验 + 解析 + 写入暂存区 + 建 staging 流水；fault 时在此返回中断响应。"""
    report = lp.validate_bundle(manifests)
    if not report["ok"]:
        codes = ", ".join(sorted({e["code"] for e in report["errors"]}))
        raise ServiceError(
            409,
            f"客户端包校验失败，拒绝安装（错误码 {codes}）："
            + "；".join(e["message"] for e in report["errors"][:4]),
        )
    try:
        resolved = lp.resolve_bundle(manifests)
    except lp.PackageProtocolError as exc:
        raise ServiceError(409, str(exc)) from exc
    if region not in resolved:
        raise ServiceError(404, f"包组合中没有地区 {region} 的完整可解析结果")
    effective = resolved[region]
    snapshot = {"region": region, "format": effective["format"],
                "packages": effective["packages"], "messages": effective["messages"]}
    nos, vers = _package_identity(manifests, region)

    attempt_id = uuid.uuid4().hex[:12]
    stage_dir = _root(client_id) / "staging" / attempt_id
    stage_dir.mkdir(parents=True, exist_ok=True)
    for m in manifests:
        _atomic_write_json(stage_dir / f"{m['package_no']}.json", m)
    _atomic_write_json(stage_dir / "effective.json", snapshot)
    _atomic_write_json(
        stage_dir / "staging.json",
        {"attempt_id": attempt_id, "region": region, "package_nos": nos,
         "versions": vers, "fault": fault},
    )

    rec = ClientInstallRecord(
        client_id=client_id, region_code=region, action="install", status="staging",
        combo_id=combo_id, attempt_id=attempt_id,
        package_nos=json.dumps(nos, ensure_ascii=False),
        versions=json.dumps(vers, ensure_ascii=False),
        effective_snapshot=json.dumps(snapshot, ensure_ascii=False),
        fault=fault, actor=actor,
        detail=f"新组合已完整写入暂存区 {stage_dir}，生效指针未切换",
    )
    db.add(rec)
    db.add(EventLog(actor=actor, action="client.install.stage", target=f"{client_id}/{region}",
                    detail=f"attempt={attempt_id} packages={nos} fault={fault}"))
    db.commit()
    db.refresh(rec)

    if fault == "disconnect_after_stage":
        return {
            "interrupted": True,
            "attempt_id": attempt_id,
            "region_code": region,
            "record_id": rec.id,
            "message": "模拟安装传输在暂存后断开：新组合尚未提交，旧完整组合继续可用",
            "active": active_summary(db, client_id, region),
            "stage_dir": str(stage_dir),
        }

    return commit_staged(db, client_id=client_id, attempt_id=attempt_id, actor=actor)


def commit_staged(db: Session, *, client_id: str, attempt_id: str, actor: str | None = None) -> dict[str, Any]:
    rec = db.scalar(
        select(ClientInstallRecord).where(
            ClientInstallRecord.attempt_id == attempt_id,
            ClientInstallRecord.client_id == client_id,
        ).order_by(ClientInstallRecord.id.desc())
    )
    if not rec:
        raise ServiceError(404, f"找不到暂存安装 {attempt_id}")
    if rec.status == "committed":
        return {"interrupted": False, "record": _record_summary(rec), "active": active_summary(db, client_id, rec.region_code)}
    stage_dir = _root(client_id) / "staging" / attempt_id
    snapshot = json.loads(rec.effective_snapshot or "{}")

    rec.status = "committed"
    rec.fault = None
    rec.detail = "暂存校验通过，原子提交：写入已安装目录并切换生效指针"
    db.flush()  # 拿到 rec.id 作为安装版本目录

    install_dir = _root(client_id) / "installed" / rec.region_code / str(rec.id)
    if stage_dir.exists():
        if install_dir.exists():
            shutil.rmtree(install_dir)
        shutil.copytree(stage_dir, install_dir)
    _atomic_write_json(install_dir / "effective.json", snapshot)
    pointer = {
        "record_id": rec.id, "attempt_id": attempt_id, "region": rec.region_code,
        "package_nos": json.loads(rec.package_nos or "{}"),
        "versions": json.loads(rec.versions or "{}"),
        "committed_at": datetime.now(timezone.utc).isoformat(),
    }
    _atomic_write_json(_root(client_id) / "installed" / rec.region_code / "current.json", pointer)

    active = _active_row(db, client_id, rec.region_code)
    if active is None:
        active = ClientActiveInstall(client_id=client_id, region_code=rec.region_code, record_id=rec.id)
        db.add(active)
    else:
        active.record_id = rec.id
    db.add(EventLog(actor=actor or rec.actor, action="client.install.commit",
                    target=f"{client_id}/{rec.region_code}",
                    detail=f"record={rec.id} packages={rec.package_nos}"))
    db.commit()
    db.refresh(rec)
    return {
        "interrupted": False,
        "record": _record_summary(rec),
        "active": active_summary(db, client_id, rec.region_code),
        "message": "安装成功：已记录实际包号与地区，样例产品将加载该组合",
    }


def abort_staged(db: Session, *, client_id: str, attempt_id: str, actor: str = DEFAULT_CLIENT) -> dict[str, Any]:
    rec = db.scalar(
        select(ClientInstallRecord).where(
            ClientInstallRecord.attempt_id == attempt_id,
            ClientInstallRecord.client_id == client_id,
        ).order_by(ClientInstallRecord.id.desc())
    )
    if not rec:
        raise ServiceError(404, f"找不到暂存安装 {attempt_id}")
    rec.status = "aborted"
    rec.detail = "暂存新组合被放弃并清理，生效组合不变"
    stage_dir = _root(client_id) / "staging" / attempt_id
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    db.add(EventLog(actor=actor, action="client.install.abort", target=f"{client_id}/{rec.region_code}",
                    detail=f"attempt={attempt_id}"))
    db.commit()
    return {"aborted": attempt_id, "active": active_summary(db, client_id, rec.region_code)}


def withdraw_region(db: Session, *, client_id: str, region: str, actor: str = DEFAULT_CLIENT) -> dict[str, Any]:
    """撤回当前生效包：回指上一次成功安装（最后一次可用安装）；没有则清空指针。"""
    active = _active_row(db, client_id, region)
    if not active:
        raise ServiceError(409, f"客户端 {client_id} 的地区 {region} 当前没有已安装组合")
    current = db.get(ClientInstallRecord, active.record_id)
    previous = db.scalar(
        select(ClientInstallRecord).where(
            ClientInstallRecord.client_id == client_id,
            ClientInstallRecord.region_code == region,
            ClientInstallRecord.action == "install",
            ClientInstallRecord.status == "committed",
            ClientInstallRecord.id < current.id,
        ).order_by(ClientInstallRecord.id.desc())
    )
    wd = ClientInstallRecord(
        client_id=client_id, region_code=region, action="withdraw", status="committed",
        combo_id=current.combo_id if current else None,
        package_nos=current.package_nos if current else "{}",
        versions=current.versions if current else "{}",
        actor=actor,
        detail=f"撤回当前包 {current.package_nos if current else ''}；"
               + (f"回退到上一次可用安装 record={previous.id}" if previous else "无更早可用安装，指针清空"),
    )
    db.add(wd)
    db.flush()
    restored = None
    if previous is not None:
        active.record_id = previous.id
        pointer = {
            "record_id": previous.id, "region": region,
            "package_nos": json.loads(previous.package_nos or "{}"),
            "versions": json.loads(previous.versions or "{}"),
            "restored_at": datetime.now(timezone.utc).isoformat(),
        }
        _atomic_write_json(
            _root(client_id) / "installed" / region / "current.json", pointer
        )
        restored = _record_summary(previous)
    else:
        db.delete(active)
    db.add(EventLog(actor=actor, action="client.withdraw", target=f"{client_id}/{region}",
                    detail=f"withdrew record={current.id if current else None} restored={previous.id if previous else None}"))
    db.commit()
    return {
        "withdrawn": _record_summary(current),
        "restored_active": restored,
        "active": active_summary(db, client_id, region),
        "message": "已撤回当前包，地区保留最后一次可用安装的完整结果" if restored
        else "已撤回当前包，且没有更早的可用安装",
    }


def client_state(db: Session, client_id: str = DEFAULT_CLIENT) -> dict[str, Any]:
    from .models import LanguageVariant
    regions = list(
        db.scalars(
            select(LanguageVariant)
            .where(LanguageVariant.kind == "region", LanguageVariant.is_enabled == True)  # noqa: E712
            .order_by(LanguageVariant.sort_order)
        )
    )
    records = list(
        db.scalars(
            select(ClientInstallRecord)
            .where(ClientInstallRecord.client_id == client_id)
            .order_by(ClientInstallRecord.id.desc())
            .limit(60)
        )
    )
    staging = [_record_summary(r) for r in records if r.status == "staging"]
    history = [_record_summary(r) for r in records]
    region_states = []
    for v in regions:
        region_states.append({
            "region_code": v.code,
            "region_name": v.name,
            "active": active_summary(db, client_id, v.code),
            "staging": [s for s in staging if s["region_code"] == v.code],
            "history": [h for h in history if h["region_code"] == v.code][:12],
        })
    return {"client_id": client_id, "regions": region_states, "staging": staging, "history": history}


def sample_from_installed(
    db: Session, *, client_id: str, region: str, page_code: str, variables: dict[str, Any]
) -> dict[str, Any]:
    """从该地区**当前已安装快照**取词并渲染（客户端真实加载组合的服务端镜像）。"""
    from .models import MessageKey, Page
    active = _active_row(db, client_id, region)
    if not active:
        raise ServiceError(404, f"地区 {region} 尚无已安装组合，请先在客户端安装页安装")
    rec = db.get(ClientInstallRecord, active.record_id)
    if not rec or not rec.effective_snapshot:
        raise ServiceError(404, "当前安装记录缺少有效集合快照")
    snapshot = json.loads(rec.effective_snapshot)
    messages = snapshot.get("messages", {})
    page = db.scalar(select(Page).where(Page.code == page_code))
    if not page:
        raise ServiceError(404, f"页面 {page_code} 不存在")
    keys = list(
        db.scalars(
            select(MessageKey)
            .where(MessageKey.page_id == page.id, MessageKey.is_deleted == False)  # noqa: E712
            .order_by(MessageKey.key)
        )
    )
    rendered: list[dict[str, Any]] = []
    errors: list[dict[str, str]] = []
    for mk in keys:
        entry = messages.get(mk.key)
        if entry is None:
            # 已安装组合的有效集合不含该键（例如发布后新增键）：明确报缺，不静默拼旧词
            rendered.append({
                "key": mk.key, "context_tag": mk.context_tag, "text": None,
                "error": "该键不在当前已安装组合的有效集合中", "provenance": "missing_from_package",
                "raw_template": None,
            })
            errors.append({"key": mk.key, "error": "不在已安装包有效集合"})
            continue
        row: dict[str, Any] = {
            "key": mk.key,
            "context_tag": mk.context_tag,
            "raw_template": entry["template"],
            "provenance": entry.get("provenance"),
            "blank": bool(entry.get("blank_approved")),
        }
        try:
            row["text"] = tpl.render(entry["template"], variables)
        except (tpl.TemplateError, tpl.RenderError) as exc:
            row["text"] = None
            row["error"] = str(exc)
            errors.append({"key": mk.key, "error": str(exc)})
        rendered.append(row)
    return {
        "page_code": page_code,
        "region_code": region,
        "client_id": client_id,
        "install": {
            "record_id": rec.id,
            "combo_id": rec.combo_id,
            "package_nos": json.loads(rec.package_nos or "{}"),
            "versions": json.loads(rec.versions or "{}"),
            "created_at": rec.created_at.isoformat() if rec.created_at else None,
            "format": snapshot.get("format"),
        },
        "variables": variables,
        "items": rendered,
        "errors": errors,
    }
