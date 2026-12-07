"""地区变体业务服务：语言拓扑与环检测、逐键三态决策、来源解释解析、
地区覆盖稿审核状态机、原文改版重核标记、发布组合（overlay-v1 生成器）与工作量记账。"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import i18n_template as tpl
from . import language_packages as lp
from .config import ST_APPROVED, ST_DRAFT, ST_SUBMITTED
from .models import (
    EventLog,
    KeyRevision,
    LanguageVariant,
    MessageKey,
    Page,
    PackageArtifact,
    RegionCombo,
    RegionKeyState,
    RegionOverride,
    RegionReviewRecord,
    Translation,
    User,
)
from .region_data import (
    BASE_CODE,
    BASE_NAME,
    REGION_PAGE_CODE,
    REGIONS,
    build_dataset,
)
from .services import ServiceError, has_role, log_event

MODE_UNCOVERED = "uncovered"
MODE_OVERRIDE = "override"
MODE_FORCE_SOURCE = "force_source"
REGION_MODES = {MODE_UNCOVERED, MODE_OVERRIDE, MODE_FORCE_SOURCE}


def utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _loads(s: str | None) -> Any:
    return json.loads(s) if s else None


def _log(db: Session, actor: str, action: str, target: str = "", detail: str = "") -> None:
    db.add(EventLog(actor=actor, action=action, target=target, detail=detail))


# ---------- 语言拓扑 ----------

def serialize_variant(v: LanguageVariant) -> dict[str, Any]:
    return {
        "code": v.code,
        "name": v.name,
        "kind": v.kind,
        "parent_code": v.parent_code,
        "sort_order": v.sort_order,
        "is_enabled": v.is_enabled,
        "created_at": v.created_at.isoformat() if v.created_at else None,
    }


def get_base_variant(db: Session) -> LanguageVariant | None:
    return db.scalar(
        select(LanguageVariant)
        .where(LanguageVariant.kind == "base", LanguageVariant.is_enabled == True)  # noqa: E712
        .order_by(LanguageVariant.sort_order)
    )


def get_topology(db: Session) -> dict[str, Any]:
    variants = list(
        db.scalars(select(LanguageVariant).order_by(LanguageVariant.sort_order, LanguageVariant.code))
    )
    base = next((v for v in variants if v.kind == "base"), None)
    regions = [v for v in variants if v.kind == "region" and v.is_enabled]
    return {
        "base": serialize_variant(base) if base else None,
        "regions": [serialize_variant(v) for v in regions],
        "all": [serialize_variant(v) for v in variants],
        "region_page_code": REGION_PAGE_CODE,
        "seed_regions": [{"code": c, "name": n} for c, n, _ in REGIONS],
    }


def set_base(db: Session, actor: User, code: str, name: str) -> dict[str, Any]:
    code = code.strip()
    existing = db.get(LanguageVariant, code)
    base = get_base_variant(db)
    if base and base.code != code:
        raise ServiceError(
            409,
            f"本项目已指定基础语言 {base.code}（{base.name}）；一个项目只能有一个基础语言，"
            "地区只能指向该基础，不能把既有基础替换成另一个码",
        )
    if existing and existing.kind == "region":
        raise ServiceError(409, f"{code} 已是地区变体，不能同时指定为基础语言")
    if existing:
        existing.name = name or existing.name
        existing.kind = "base"
        existing.parent_code = None
        out = serialize_variant(existing)
    else:
        v = LanguageVariant(code=code, name=name, kind="base", parent_code=None, sort_order=0)
        db.add(v)
        db.flush()
        out = serialize_variant(v)
    _log(db, actor.username, "region.base.set", code, f"name={name}")
    db.commit()
    return out


def add_region(db: Session, actor: User, code: str, name: str) -> dict[str, Any]:
    code = code.strip()
    if not code or len(code) < 2:
        raise ServiceError(422, "地区语言码不能为空（如 zh-TW）")
    if db.get(LanguageVariant, code):
        raise ServiceError(409, f"语言码 {code} 已存在")
    base = get_base_variant(db)
    if not base:
        raise ServiceError(409, "请先指定项目基础语言，再添加地区变体")
    count = db.scalar(select(func.count()).select_from(LanguageVariant)) or 0
    v = LanguageVariant(
        code=code, name=name.strip() or code, kind="region",
        parent_code=base.code, sort_order=count + 1,
    )
    db.add(v)
    _log(db, actor.username, "region.variant.add", code, f"parent={base.code} name={name}")
    db.commit()
    db.refresh(v)
    return serialize_variant(v)


def set_parent(db: Session, actor: User, code: str, parent_code: str) -> dict[str, Any]:
    """设置父语言；业务规则：地区只能指向唯一基础；并做父链环检测。"""
    v = db.get(LanguageVariant, code)
    if not v:
        raise ServiceError(404, f"语言 {code} 不存在")
    parent = db.get(LanguageVariant, parent_code)
    if not parent:
        raise ServiceError(404, f"父语言 {parent_code} 不存在")
    if code == parent_code:
        raise ServiceError(422, "依赖环：语言不能指向自己")
    base = get_base_variant(db)
    if parent.kind != "base" or (base and parent.code != base.code):
        raise ServiceError(
            422,
            f"依赖规则：地区 {code} 只能指向项目唯一基础语言"
            f"（当前基础 {base.code if base else '未设置'}），不能指向另一个地区",
        )
    # 父链环检测（防御性：正常星型拓扑不可能成环）
    cur: LanguageVariant | None = parent
    seen: set[str] = set()
    while cur is not None:
        if cur.code == code:
            raise ServiceError(422, f"依赖环检测：{code} 的父链最终回到自身，禁止成环")
        if cur.code in seen:
            raise ServiceError(422, "依赖环检测：语言父链出现循环")
        seen.add(cur.code)
        cur = db.get(LanguageVariant, cur.parent_code) if cur.parent_code else None
    v.parent_code = parent.code
    _log(db, actor.username, "region.parent.set", code, f"parent={parent_code}")
    db.commit()
    db.refresh(v)
    return serialize_variant(v)


def _get_region(db: Session, region_code: str) -> LanguageVariant:
    v = db.get(LanguageVariant, region_code)
    if not v or v.kind != "region":
        raise ServiceError(404, f"地区变体 {region_code} 不存在或不是地区语言")
    return v


def _get_key(db: Session, key_id: int, *, allow_deleted: bool = False) -> MessageKey:
    mk = db.get(MessageKey, key_id)
    if not mk or (mk.is_deleted and not allow_deleted):
        raise ServiceError(404, "消息键不存在或已删除")
    return mk


# ---------- 逐键状态与来源解析 ----------

def _state_map(db: Session, region_code: str, key_ids: list[int]) -> dict[int, RegionKeyState]:
    if not key_ids:
        return {}
    rows = db.scalars(
        select(RegionKeyState).where(
            RegionKeyState.region_code == region_code,
            RegionKeyState.key_id.in_(key_ids),
        )
    )
    return {r.key_id: r for r in rows}


def _override_map(db: Session, region_code: str, key_ids: list[int]) -> dict[int, RegionOverride]:
    if not key_ids:
        return {}
    rows = db.scalars(
        select(RegionOverride).where(
            RegionOverride.region_code == region_code,
            RegionOverride.key_id.in_(key_ids),
        )
    )
    return {r.key_id: r for r in rows}


def resolve_region_key(
    db: Session,
    region_code: str,
    mk: MessageKey,
    state: RegionKeyState | None = None,
    ov: RegionOverride | None = None,
) -> dict[str, Any]:
    """按题目优先级解析一个地区键的最终结果并给出可解释来源。

    1) 地区明确状态优先：force_source -> 当前原文；override -> 地区明确译文（含批准空白）；
    2) uncovered（或无覆盖稿）-> 当前配对基础译文（要求当前版本已批）；
    3) 基础缺译 -> 主任务规则回退当前原文。
    任何基础更新/补译都不会改写地区的明确状态。
    """
    base = get_base_variant(db)
    base_code = base.code if base else BASE_CODE
    base_name = base.name if base else BASE_NAME

    rev = db.scalar(
        select(KeyRevision).where(
            KeyRevision.key_id == mk.id, KeyRevision.revision == mk.current_revision
        )
    )
    source_obj = _loads(rev.source_template) if rev else None

    base_tr = next((t for t in mk.translations if t.language == base_code), None)
    base_template = _loads(base_tr.target_template) if base_tr and base_tr.target_template else None
    base_approved_current = bool(
        base_tr
        and base_tr.status == ST_APPROVED
        and base_tr.source_revision == mk.current_revision
        and base_tr.target_template
    )

    if state is None:
        state = db.scalar(
            select(RegionKeyState).where(
                RegionKeyState.region_code == region_code, RegionKeyState.key_id == mk.id
            )
        )
    if ov is None and state is not None:
        ov = state.override
    if ov is None:
        ov = db.scalar(
            select(RegionOverride).where(
                RegionOverride.region_code == region_code, RegionOverride.key_id == mk.id
            )
        )

    mode = state.mode if state is not None else MODE_UNCOVERED
    blank_approved = bool(state.blank_approved if state else False)

    provenance = lp.PROV_BASE_INHERITED
    label = ""
    effective: Any = source_obj
    blank = False
    gate_issues: list[dict[str, str]] = []

    if mode == MODE_FORCE_SOURCE:
        effective = source_obj
        provenance = lp.PROV_REGION_FORCE_SOURCE
        label = (
            f"地区 {region_code} 审核人将该键设为「明确回原文」：最终显示当前原文；"
            "即使基础语言 later 补译也继续显示原文，只有改回「未覆盖」才恢复继承"
        )
    elif mode == MODE_OVERRIDE and ov is not None and ov.target_template is not None:
        effective = _loads(ov.target_template)
        provenance = lp.PROV_REGION_OVERRIDE
        is_blank = isinstance(effective, str) and effective == ""
        blank = is_blank
        if is_blank and not blank_approved:
            gate_issues.append(
                {"code": "BLANK_NOT_APPROVED", "message": "空字符串未经产品批准，不能作为合法空白"}
            )
        if is_blank and blank_approved:
            label = f"来源：地区 {region_code} 的明确译文（空字符串，已经 PM 产品批准为确实空白）"
        else:
            label = f"来源：地区 {region_code} 的明确地区译文（不经过基础继承）"
        if ov.status != ST_APPROVED:
            gate_issues.append(
                {"code": "REGION_OVERRIDE_NOT_APPROVED",
                 "message": f"地区覆盖稿状态为 {ov.status}，未批准，不能进入可安装组合"}
            )
        if ov.source_revision != mk.current_revision or ov.needs_recheck:
            gate_issues.append(
                {"code": "REGION_OVERRIDE_NEEDS_RECHECK",
                 "message": f"地区特译基于原文 v{ov.source_revision}，当前原文 v{mk.current_revision}，"
                            "须重新核对语义是否仍相符"}
            )
            label += "；⚠ 该特译在原文改版后标记为待语义重核"
    else:
        # uncovered：继承当前配对基础译文；基础不可用则回原文
        if base_approved_current and base_template is not None:
            effective = base_template
            provenance = lp.PROV_BASE_INHERITED
            label = (
                f"地区状态为「未覆盖」：取配对基础语言 {base_code}（{base_name}）的当前版本已批译文"
            )
        else:
            effective = source_obj
            provenance = lp.PROV_SOURCE_FALLBACK
            reason = (
                f"基础译稿状态={base_tr.status}" if base_tr else "基础语言无该键译稿"
            )
            label = (
                f"地区「未覆盖」，但基础 {base_code} 无当前版本已批译文（{reason}）："
                "按主任务规则回退当前原文并明确标识"
            )

    preview_text: str | None = None
    preview_error: str | None = None
    try:
        sample = json.loads(mk.sample_data or "{}")
        preview_text = tpl.render(effective, sample) if effective is not None else None
    except (tpl.TemplateError, tpl.RenderError) as exc:
        preview_error = str(exc)

    return {
        "key_id": mk.id,
        "key": mk.key,
        "page_code": mk.page.code,
        "context_tag": mk.context_tag,
        "description": mk.description,
        "sample_data": json.loads(mk.sample_data or "{}"),
        "current_revision": mk.current_revision,
        "source_template": source_obj,
        "is_deleted": mk.is_deleted,
        "region_code": region_code,
        "mode": mode,
        "blank_approved": blank_approved,
        "blank_approved_by": state.blank_approved_by if state else None,
        "blank_approved_at": state.blank_approved_at.isoformat() if state and state.blank_approved_at else None,
        "updated_by": state.updated_by if state else None,
        "updated_at": state.updated_at.isoformat() if state and state.updated_at else None,
        "region_override": (
            {
                "id": ov.id,
                "status": ov.status,
                "target_template": _loads(ov.target_template) if ov.target_template else None,
                "source_revision": ov.source_revision,
                "current_revision": mk.current_revision,
                "stale": ov.source_revision != mk.current_revision,
                "needs_recheck": ov.needs_recheck,
                "last_translator": ov.last_translator,
                "last_reviewer": ov.last_reviewer,
                "updated_at": ov.updated_at.isoformat() if ov.updated_at else None,
            }
            if ov is not None
            else None
        ),
        "base": {
            "code": base_code,
            "name": base_name,
            "status": base_tr.status if base_tr else "missing",
            "target_template": base_template,
            "source_revision": base_tr.source_revision if base_tr else None,
            "current_revision": mk.current_revision,
            "stale": bool(base_tr and base_tr.source_revision != mk.current_revision),
            "approved_current": base_approved_current,
        },
        "resolution": {
            "provenance": provenance,
            "label": label,
            "effective_template": effective,
            "preview_text": preview_text,
            "preview_error": preview_error,
            "is_blank": blank,
        },
        "gate_issues": gate_issues,
    }


def list_region_keys(
    db: Session,
    region_code: str,
    page_code: str = REGION_PAGE_CODE,
    include_deleted: bool = False,
) -> list[dict[str, Any]]:
    _get_region(db, region_code)
    page = db.scalar(select(Page).where(Page.code == page_code))
    if not page:
        raise ServiceError(404, f"页面 {page_code} 不存在")
    stmt = select(MessageKey).where(MessageKey.page_id == page.id).order_by(MessageKey.key)
    if not include_deleted:
        stmt = stmt.where(MessageKey.is_deleted == False)  # noqa: E712
    keys = list(db.scalars(stmt))
    ids = [k.id for k in keys]
    states = _state_map(db, region_code, ids)
    ovs = _override_map(db, region_code, ids)
    return [
        resolve_region_key(db, region_code, mk, states.get(mk.id), ovs.get(mk.id))
        for mk in keys
    ]


# ---------- 三态决策与覆盖编辑/审核 ----------

def set_decision(db: Session, actor: User, region_code: str, key_id: int, mode: str) -> dict[str, Any]:
    _get_region(db, region_code)
    mk = _get_key(db, key_id)
    if mode not in REGION_MODES:
        raise ServiceError(422, f"mode 只能是 {sorted(REGION_MODES)}")
    st = db.scalar(
        select(RegionKeyState).where(
            RegionKeyState.region_code == region_code, RegionKeyState.key_id == key_id
        )
    )
    if st is None:
        st = RegionKeyState(region_code=region_code, key_id=key_id)
        db.add(st)
        db.flush()
    st.mode = mode
    st.updated_by = actor.username
    _log(
        db, actor.username, "region.decision", f"{region_code}/{mk.key}",
        f"mode={mode}" + ("（明确回原文，基础补译不覆盖）" if mode == MODE_FORCE_SOURCE
                          else "（恢复未覆盖，继承基础译文）" if mode == MODE_UNCOVERED else ""),
    )
    db.commit()
    db.refresh(st)
    return resolve_region_key(db, region_code, mk, st)


def save_override(db: Session, actor: User, region_code: str, key_id: int, target_raw: Any) -> dict[str, Any]:
    if not has_role(actor, "translator"):
        raise ServiceError(403, "只有译者账号可以编辑地区译文")
    _get_region(db, region_code)
    mk = _get_key(db, key_id)
    current_rev = db.scalar(
        select(KeyRevision).where(
            KeyRevision.key_id == mk.id, KeyRevision.revision == mk.current_revision
        )
    )
    source_obj = _loads(current_rev.source_template)
    try:
        tpl.validate_against_source(source_obj, target_raw)
        canonical = tpl.canonical_json(target_raw)
        parsed = tpl.parse_template(target_raw)
        is_blank = parsed["type"] == "plain" and parsed["text"] == ""
    except tpl.TemplateError as exc:
        raise ServiceError(422, f"地区译稿被阻断：{exc}") from exc

    st = db.scalar(
        select(RegionKeyState).where(
            RegionKeyState.region_code == region_code, RegionKeyState.key_id == key_id
        )
    )
    if st is None:
        st = RegionKeyState(region_code=region_code, key_id=key_id)
        db.add(st)
        db.flush()
    if is_blank and not st.blank_approved:
        raise ServiceError(
            422,
            "[BLANK_NOT_APPROVED] 空字符串不能当作删除：只有 PM 对该键批准“确实应空白”后，"
            "空串才是合法译文；请先由产品经理执行空白批准",
        )

    ov = db.scalar(
        select(RegionOverride).where(
            RegionOverride.region_code == region_code, RegionOverride.key_id == key_id
        )
    )
    if ov is None:
        ov = RegionOverride(
            state_id=st.id, key_id=mk.id, region_code=region_code, status=ST_DRAFT
        )
        db.add(ov)
    ov.target_template = canonical
    ov.status = ST_DRAFT
    ov.source_revision = mk.current_revision
    ov.needs_recheck = False  # 按当前原文重新录入/改写，重核标记清除，仍需审核
    ov.last_translator = actor.username
    st.mode = MODE_OVERRIDE
    st.updated_by = actor.username
    _log(
        db, actor.username, "region.override.save", f"{region_code}/{mk.key}",
        f"rev={mk.current_revision} blank={is_blank}",
    )
    db.commit()
    db.refresh(ov)
    return resolve_region_key(db, region_code, mk, st, ov)


def approve_blank(
    db: Session, actor: User, region_code: str, key_id: int, approved: bool, comment: str
) -> dict[str, Any]:
    if not has_role(actor, "pm"):
        raise ServiceError(403, "只有产品经理（pm）可以批准空白文案")
    _get_region(db, region_code)
    mk = _get_key(db, key_id)
    st = db.scalar(
        select(RegionKeyState).where(
            RegionKeyState.region_code == region_code, RegionKeyState.key_id == key_id
        )
    )
    if st is None:
        st = RegionKeyState(region_code=region_code, key_id=key_id)
        db.add(st)
        db.flush()
    st.blank_approved = approved
    st.blank_approved_by = actor.username if approved else None
    st.blank_approved_at = datetime.now(timezone.utc) if approved else None
    _log(
        db, actor.username, "region.blank.approval", f"{region_code}/{mk.key}",
        f"approved={approved} comment={comment!r}",
    )
    db.commit()
    db.refresh(st)
    return resolve_region_key(db, region_code, mk, st)


def _get_override(db: Session, override_id: int) -> RegionOverride:
    ov = db.get(RegionOverride, override_id)
    if not ov:
        raise ServiceError(404, "地区覆盖稿不存在")
    return ov


def submit_override(db: Session, actor: User, override_id: int) -> dict[str, Any]:
    if not has_role(actor, "translator"):
        raise ServiceError(403, "只有译者可以提交地区译文")
    ov = _get_override(db, override_id)
    mk = _get_key(db, ov.key_id)
    if ov.status != ST_DRAFT or not ov.target_template:
        raise ServiceError(409, "只有草稿状态且有内容的地区覆盖稿可以提交")
    source_obj = _loads(
        db.scalar(
            select(KeyRevision).where(
                KeyRevision.key_id == mk.id, KeyRevision.revision == mk.current_revision
            )
        ).source_template
    )
    try:
        tpl.validate_against_source(source_obj, _loads(ov.target_template))
    except tpl.TemplateError as exc:
        raise ServiceError(422, f"提交被阻断：{exc}") from exc
    ov.status = ST_SUBMITTED
    ov.source_revision = mk.current_revision
    ov.needs_recheck = False
    _log(db, actor.username, "region.override.submit", f"{ov.region_code}/{mk.key}", f"id={ov.id}")
    db.commit()
    return serialize_override_queue_item(db, ov)


def review_override(
    db: Session, actor: User, override_id: int, approve: bool, comment: str
) -> dict[str, Any]:
    if not has_role(actor, "reviewer"):
        raise ServiceError(403, "只有审核人账号可以审核地区译文")
    ov = _get_override(db, override_id)
    mk = _get_key(db, ov.key_id)
    if ov.status != ST_SUBMITTED:
        raise ServiceError(409, f"地区覆盖稿当前状态为 {ov.status}，只有待审稿可以审核")
    if ov.source_revision != mk.current_revision:
        raise ServiceError(
            409,
            f"原文已变更到 v{mk.current_revision}，该地区特译基于 v{ov.source_revision}，"
            "请译者按新原文更新后重新送审，并核对语义是否仍相符",
        )
    if approve and ov.last_translator and ov.last_translator == actor.username:
        raise ServiceError(
            409,
            f"职责分离冲突：审核人 {actor.username} 就是该地区译文的最后译者，必须由另一位审核人批准",
        )
    source_obj = _loads(
        db.scalar(
            select(KeyRevision).where(
                KeyRevision.key_id == mk.id, KeyRevision.revision == mk.current_revision
            )
        ).source_template
    )
    if approve:
        try:
            tpl.validate_against_source(source_obj, _loads(ov.target_template))
        except tpl.TemplateError as exc:
            raise ServiceError(422, f"批准被阻断：{exc}") from exc
        ov.status = ST_APPROVED
        ov.last_reviewer = actor.username
        ov.needs_recheck = False
        action = "approved"
    else:
        ov.status = ST_DRAFT
        action = "rejected"
    db.add(
        RegionReviewRecord(
            override_id=ov.id, key_id=mk.id, region_code=ov.region_code,
            action=action, source_revision=ov.source_revision,
            target_template=ov.target_template or "", reviewer=actor.username, comment=comment,
        )
    )
    _log(
        db, actor.username, f"region.override.review.{action}", f"{ov.region_code}/{mk.key}",
        f"comment={comment!r} needs_recheck_cleared={approve}",
    )
    db.commit()
    return serialize_override_queue_item(db, ov)


def serialize_override_queue_item(db: Session, ov: RegionOverride) -> dict[str, Any]:
    mk = db.get(MessageKey, ov.key_id)
    row = resolve_region_key(db, ov.region_code, mk) if mk else None
    return {
        "id": ov.id,
        "region_code": ov.region_code,
        "key_id": ov.key_id,
        "key": mk.key if mk else f"id={ov.key_id}",
        "page_code": mk.page.code if mk else None,
        "status": ov.status,
        "target_template": _loads(ov.target_template) if ov.target_template else None,
        "source_revision": ov.source_revision,
        "current_revision": mk.current_revision if mk else None,
        "stale": bool(mk and ov.source_revision != mk.current_revision),
        "needs_recheck": ov.needs_recheck,
        "last_translator": ov.last_translator,
        "last_reviewer": ov.last_reviewer,
        "updated_at": ov.updated_at.isoformat() if ov.updated_at else None,
        "resolution": row["resolution"] if row else None,
        "source_template": row["source_template"] if row else None,
        "sample_data": row["sample_data"] if row else {},
    }


def review_queue(db: Session, region_code: str | None = None) -> list[dict[str, Any]]:
    stmt = select(RegionOverride).order_by(RegionOverride.id.desc())
    if region_code:
        _get_region(db, region_code)
        stmt = stmt.where(RegionOverride.region_code == region_code)
    out = []
    for ov in db.scalars(stmt):
        if ov.status == ST_SUBMITTED or ov.needs_recheck:
            out.append(serialize_override_queue_item(db, ov))
    return out


def on_key_source_revised(db: Session, mk: MessageKey) -> list[str]:
    """原文改版钩子（由 services.update_key 在同一事务内调用）：

    地区特译全部打上“待语义重核”；已批准的地区覆盖重开为待审。
    地区状态三态本身不变——明确回原文仍是明确回原文，未覆盖仍走继承。
    返回受影响的地区/键描述，供主流程审计日志拼接。
    """
    affected: list[str] = []
    for ov in db.scalars(select(RegionOverride).where(RegionOverride.key_id == mk.id)):
        ov.needs_recheck = True
        if ov.status == ST_APPROVED:
            ov.status = ST_SUBMITTED
        affected.append(f"{ov.region_code}:{mk.key}:override(id={ov.id})->recheck")
    return affected


# ---------- 发布组合与包产物 ----------

def _region_name(db: Session, code: str) -> str:
    v = db.get(LanguageVariant, code)
    return v.name if v else code


def build_combo(
    db: Session,
    actor: User | str,
    page_code: str = REGION_PAGE_CODE,
    *,
    combo_no: str | None = None,
    version: str | None = None,
    fixed_package_nos: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """生成发布组合（本交付唯一生成器：overlay-v1）。

    固定数据集下产出 1 个基础包（100 条）+ 每地区 1 个覆盖包（仅差异决策）。
    内容门（未批准/待重核/空白未批）写入 gate_report 并把组合置为 blocked；
    依赖校验报告写入 validation_report。包产物始终快照落库，安装端据此拒绝 blocked。
    """
    actor_name = actor.username if isinstance(actor, User) else str(actor)
    base = get_base_variant(db)
    if not base:
        raise ServiceError(409, "尚未指定基础语言，无法生成地区发布组合")
    regions = list(
        db.scalars(
            select(LanguageVariant)
            .where(LanguageVariant.kind == "region", LanguageVariant.is_enabled == True)  # noqa: E712
            .order_by(LanguageVariant.sort_order)
        )
    )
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
    key_ids = [k.id for k in keys]
    states_by_region = {r.code: _state_map(db, r.code, key_ids) for r in regions}
    ovs_by_region = {r.code: _override_map(db, r.code, key_ids) for r in regions}

    existing_combos = db.scalar(select(func.count()).select_from(RegionCombo)) or 0
    combo_no = combo_no or (
        "COMBO-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        + "-" + uuid.uuid4().hex[:6]
    )
    version = version or f"1.{existing_combos}.0"
    now = utc_iso()
    fixed = fixed_package_nos or {}
    base_pkg_no = (fixed.get("base") or {}).get("package_no") or (
        f"LP-BASE-{base.code.replace('-', '').upper()}-{uuid.uuid4().hex[:8].upper()}"
    )

    # ---- 基础包：按主任务规则冻结基础语言完整最终文本 ----
    base_entries: list[dict[str, Any]] = []
    for mk in keys:
        rev = db.scalar(
            select(KeyRevision).where(
                KeyRevision.key_id == mk.id, KeyRevision.revision == mk.current_revision
            )
        )
        source_obj = _loads(rev.source_template)
        base_tr = next((t for t in mk.translations if t.language == base.code), None)
        usable = (
            base_tr
            and base_tr.status == ST_APPROVED
            and base_tr.source_revision == mk.current_revision
            and base_tr.target_template
        )
        if usable:
            base_template = _loads(base_tr.target_template)
            is_fallback = False
        else:
            base_template = source_obj  # 基础缺译按主任务规则回原文
            is_fallback = True
        base_entries.append(
            lp.make_base_entry(
                key=mk.key, key_id=mk.id, source_revision=mk.current_revision,
                source_template=source_obj, template=base_template, is_fallback=is_fallback,
            )
        )
    base_manifest = lp.build_base_manifest(
        combo_no=combo_no, package_no=base_pkg_no, version=version,
        language=base.code, language_name=base.name, entries=base_entries, created_at=now,
    )

    # ---- 地区覆盖包：只收明确差异决策 ----
    gate_issues: list[dict[str, Any]] = []
    cleanup_candidates: list[dict[str, Any]] = []
    overlay_manifests: list[dict[str, Any]] = []
    directive_counts: dict[str, int] = {}
    for region in regions:
        rcode = region.code
        rfixed = fixed.get(rcode) or {}
        ov_pkg_no = rfixed.get("package_no") or (
            f"LP-OV-{rcode.replace('-', '').upper()}-{uuid.uuid4().hex[:8].upper()}"
        )
        entries: list[dict[str, Any]] = []
        states = states_by_region[rcode]
        ovs = ovs_by_region[rcode]
        for mk in keys:
            st = states.get(mk.id)
            mode = st.mode if st else MODE_UNCOVERED
            if mode == MODE_UNCOVERED:
                continue
            source_obj = _loads(
                db.scalar(
                    select(KeyRevision).where(
                        KeyRevision.key_id == mk.id, KeyRevision.revision == mk.current_revision
                    )
                ).source_template
            )
            if mode == MODE_FORCE_SOURCE:
                entries.append(
                    lp.make_overlay_entry(
                        key=mk.key, key_id=mk.id, source_revision=mk.current_revision,
                        source_template=source_obj, decision=lp.DECISION_FORCE_SOURCE,
                        template=source_obj, provenance=lp.PROV_REGION_FORCE_SOURCE,
                    )
                )
                continue
            ov = ovs.get(mk.id)
            if ov is None or ov.target_template is None:
                gate_issues.append(
                    {"region": rcode, "key": mk.key, "code": "OVERRIDE_MISSING",
                     "message": f"状态为明确地区译文但找不到覆盖稿（{rcode}/{mk.key}）"}
                )
                continue
            tpl_obj = _loads(ov.target_template)
            is_blank = isinstance(tpl_obj, str) and tpl_obj == ""
            if is_blank and not (st and st.blank_approved):
                gate_issues.append(
                    {"region": rcode, "key": mk.key, "code": "BLANK_NOT_APPROVED",
                     "message": f"空串未经产品批准（{rcode}/{mk.key}）"}
                )
            if ov.status != ST_APPROVED:
                gate_issues.append(
                    {"region": rcode, "key": mk.key, "code": "REGION_OVERRIDE_NOT_APPROVED",
                     "message": f"{rcode}/{mk.key} 地区特译状态 {ov.status}，未批准不得进可安装组合"}
                )
            if ov.source_revision != mk.current_revision or ov.needs_recheck:
                gate_issues.append(
                    {"region": rcode, "key": mk.key, "code": "REGION_OVERRIDE_NEEDS_RECHECK",
                     "message": f"{rcode}/{mk.key} 地区特译基于 v{ov.source_revision}，"
                                f"原文当前 v{mk.current_revision}，语义未重核"}
                )
            entries.append(
                lp.make_overlay_entry(
                    key=mk.key, key_id=mk.id, source_revision=mk.current_revision,
                    source_template=source_obj, decision=lp.DECISION_OVERRIDE,
                    template=tpl_obj, provenance=lp.PROV_REGION_OVERRIDE,
                    review_status=ov.status, needs_recheck=ov.needs_recheck,
                    blank_approved=bool(st and st.blank_approved),
                )
            )
        directive_counts[rcode] = len(entries)
        overlay_manifests.append(
            lp.build_overlay_manifest(
                combo_no=combo_no, package_no=ov_pkg_no, version=version,
                region_code=rcode, region_name=region.name, base_language=base.code,
                base_package_no=base_pkg_no, base_version=version,
                entries=entries, created_at=now,
            )
        )

    # 已删键的地区覆盖：保留留待清理，且不进入新组合有效集合
    deleted_key_ids = [k.id for k in db.scalars(
        select(MessageKey).where(MessageKey.page_id == page.id, MessageKey.is_deleted == True)  # noqa: E712
    )]
    if deleted_key_ids:
        for ov in db.scalars(select(RegionOverride).where(RegionOverride.key_id.in_(deleted_key_ids))):
            dk = db.get(MessageKey, ov.key_id)
            cleanup_candidates.append(
                {"region": ov.region_code, "key": dk.key if dk else f"id={ov.key_id}",
                 "key_id": ov.key_id, "override_id": ov.id,
                 "reason": "源键已软删除：地区覆盖保留待清理，已从新包有效集合退出，不绑定同名新键"}
            )

    bundle = [base_manifest, *overlay_manifests]
    validation_report = lp.validate_bundle(bundle)
    accounting = lp.rework_accounting(
        key_count=len(keys), region_count=len(regions),
        overlay_directive_total=sum(directive_counts.values()),
    )
    accounting["directive_counts"] = directive_counts
    accounting["base_package_no"] = base_pkg_no
    accounting["overlay_package_nos"] = {m["language"]: m["package_no"] for m in overlay_manifests}
    accounting["dependency_refs"] = len(regions)
    accounting["identity_pins"] = sum(
        m["entry_count"] for m in bundle
    )

    status = "ready" if not gate_issues and validation_report["ok"] else "blocked"
    combo = RegionCombo(
        combo_no=combo_no, protocol=lp.FORMAT_OVERLAY, page_code=page_code, version=version,
        status=status, total_keys=len(keys), created_by=actor_name,
        gate_report=json.dumps({"issues": gate_issues, "cleanup_candidates": cleanup_candidates,
                                "ok": not gate_issues}, ensure_ascii=False),
        validation_report=json.dumps(validation_report, ensure_ascii=False),
        accounting=json.dumps(accounting, ensure_ascii=False),
    )
    db.add(combo)
    db.flush()
    for manifest in bundle:
        db.add(
            PackageArtifact(
                combo_id=combo.id, package_no=manifest["package_no"], format=manifest["format"],
                kind=manifest["kind"], language_code=manifest["language"], version=manifest["version"],
                base_package_no=(manifest["requires"][0]["package_no"] if manifest.get("requires") else None),
                base_version=(manifest["requires"][0]["version"] if manifest.get("requires") else None),
                entry_count=manifest["entry_count"], checksum=manifest["checksum"],
                manifest=json.dumps(manifest, ensure_ascii=False),
            )
        )
    _log(
        db, actor_name, "region.combo.build", combo_no,
        f"page={page_code} keys={len(keys)} status={status} "
        f"base_entries={len(base_entries)} directives={directive_counts} "
        f"gate_issues={len(gate_issues)} dep_errors={len(validation_report['errors'])}",
    )
    db.commit()
    db.refresh(combo)
    return serialize_combo(db, combo)


def serialize_combo(db: Session, combo: RegionCombo) -> dict[str, Any]:
    return {
        "id": combo.id,
        "combo_no": combo.combo_no,
        "protocol": combo.protocol,
        "page_code": combo.page_code,
        "version": combo.version,
        "status": combo.status,
        "total_keys": combo.total_keys,
        "created_by": combo.created_by,
        "created_at": combo.created_at.isoformat(),
        "gate_report": _loads(combo.gate_report) or {"issues": [], "cleanup_candidates": []},
        "validation_report": _loads(combo.validation_report) or {},
        "accounting": _loads(combo.accounting) or {},
        "packages": [
            {
                "id": p.id,
                "package_no": p.package_no,
                "format": p.format,
                "kind": p.kind,
                "language_code": p.language_code,
                "version": p.version,
                "base_package_no": p.base_package_no,
                "base_version": p.base_version,
                "entry_count": p.entry_count,
                "checksum": p.checksum,
            }
            for p in combo.packages
        ],
    }


def list_combos(db: Session) -> list[dict[str, Any]]:
    return [serialize_combo(db, c) for c in db.scalars(select(RegionCombo).order_by(RegionCombo.id.desc()))]


def get_combo(db: Session, combo_id: int) -> dict[str, Any]:
    combo = db.get(RegionCombo, combo_id)
    if not combo:
        raise ServiceError(404, "发布组合不存在")
    return serialize_combo(db, combo)


def get_package_manifest(db: Session, package_id: int) -> dict[str, Any]:
    p = db.get(PackageArtifact, package_id)
    if not p:
        raise ServiceError(404, "语言包产物不存在")
    return {"package": {
        "id": p.id, "package_no": p.package_no, "combo_id": p.combo_id,
        "format": p.format, "kind": p.kind, "language_code": p.language_code,
        "version": p.version, "entry_count": p.entry_count,
    }, "manifest": _loads(p.manifest)}


def combo_manifests(db: Session, combo_id: int, region_code: str) -> list[dict[str, Any]]:
    """取某地区安装所需的原子对：同组合基础包 + 该地区覆盖包。"""
    combo = db.get(RegionCombo, combo_id)
    if not combo:
        raise ServiceError(404, "发布组合不存在")
    pkgs = {p.language_code: p for p in combo.packages}
    base_pkg = next((p for p in combo.packages if p.kind == lp.KIND_BASE), None)
    region_pkg = pkgs.get(region_code)
    if not base_pkg or not region_pkg:
        raise ServiceError(404, f"组合 {combo.combo_no} 缺少 {region_code} 的基础/覆盖包配对")
    return [_loads(base_pkg.manifest), _loads(region_pkg.manifest)]
