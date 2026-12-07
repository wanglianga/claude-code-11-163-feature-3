"""地区变体与客户端安装 API 路由。"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from . import client_service as cs
from . import region_fixtures as rf
from . import region_services as rs
from .auth import get_current_user
from .database import get_db
from .models import User
from .schemas import (
    BlankApprovalIn,
    BaseVariantIn,
    ClientAttemptIn,
    ClientInstallIn,
    ClientWithdrawIn,
    ComboCreateIn,
    ParentIn,
    RegionDecisionIn,
    RegionOverrideIn,
    RegionReviewIn,
    ValidateBundleIn,
    VariantIn,
)
from .services import ServiceError

region_router = APIRouter(prefix="/api/regions", tags=["region-variants"])
client_router = APIRouter(prefix="/api/client", tags=["client-install"])


def _roles(user: User) -> list[str]:
    return (user.role or "").split(",")


def require_any(user: User, roles: list[str]) -> None:
    if not any(r in _roles(user) for r in roles):
        from fastapi import HTTPException

        raise HTTPException(403, f"需要以下角色之一：{', '.join(roles)}")


# ---------- 拓扑 ----------

@region_router.get("/topology")
def topology(db: Session = Depends(get_db), _user: User = Depends(get_current_user)) -> dict[str, Any]:
    return rs.get_topology(db)


@region_router.post("/base", status_code=201)
def set_base(
    payload: BaseVariantIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    require_any(user, ["pm"])
    return rs.set_base(db, user, payload.code, payload.name)


@region_router.post("/variants", status_code=201)
def add_variant(
    payload: VariantIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    require_any(user, ["pm"])
    return rs.add_region(db, user, payload.code, payload.name)


@region_router.put("/variants/{code}/parent")
def set_parent(
    code: str,
    payload: ParentIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    require_any(user, ["pm"])
    return rs.set_parent(db, user, code, payload.parent_code)


# ---------- 逐键工作区 / 来源预览 ----------

@region_router.get("/{region_code}/keys")
def region_keys(
    region_code: str,
    page_code: str = "region",
    include_deleted: bool = False,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return rs.list_region_keys(db, region_code, page_code, include_deleted)


@region_router.put("/{region_code}/keys/{key_id}/decision")
def set_decision(
    region_code: str,
    key_id: int,
    payload: RegionDecisionIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    # 地区审核人可决定“明确回原文 / 恢复未覆盖”；译者也可在编辑中切换。
    require_any(user, ["pm", "translator", "reviewer"])
    return rs.set_decision(db, user, region_code, key_id, payload.mode)


@region_router.put("/{region_code}/keys/{key_id}/override")
def save_override(
    region_code: str,
    key_id: int,
    payload: RegionOverrideIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return rs.save_override(db, user, region_code, key_id, payload.target_template)


@region_router.post("/{region_code}/keys/{key_id}/blank-approval")
def approve_blank(
    region_code: str,
    key_id: int,
    payload: BlankApprovalIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return rs.approve_blank(db, user, region_code, key_id, payload.approved, payload.comment)


# ---------- 地区覆盖稿审核 ----------

@region_router.get("/review-queue/list")
def review_queue(
    region_code: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return rs.review_queue(db, region_code)


@region_router.post("/overrides/{override_id}/submit")
def submit_override(
    override_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return rs.submit_override(db, user, override_id)


@region_router.post("/overrides/{override_id}/review")
def review_override(
    override_id: int,
    approve: bool = Query(...),
    payload: RegionReviewIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    comment = payload.comment if payload else ""
    return rs.review_override(db, user, override_id, approve, comment)


# ---------- 发布组合 ----------

@region_router.post("/combos", status_code=201)
def create_combo(
    payload: ComboCreateIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    require_any(user, ["pm"])
    return rs.build_combo(db, user, payload.page_code)


@region_router.get("/combos/list")
def list_combos(
    db: Session = Depends(get_db), _user: User = Depends(get_current_user)
) -> list[dict[str, Any]]:
    return rs.list_combos(db)


@region_router.get("/combos/{combo_id}")
def get_combo(
    combo_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return rs.get_combo(db, combo_id)


@region_router.get("/packages/{package_id}/manifest")
def package_manifest(
    package_id: int,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return rs.get_package_manifest(db, package_id)


# ---------- 客户端模拟 ----------

@client_router.get("/state")
def client_state(
    client_id: str = "web-demo",
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return cs.client_state(db, client_id)


@client_router.post("/install")
def client_install(
    payload: ClientInstallIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    manifests = payload.manifests
    combo_id = payload.combo_id
    if manifests is None:
        if combo_id is None:
            raise ServiceError(422, "install 需要 combo_id 或 manifests 二选一")
        combo = rs.get_combo(db, combo_id)
        if combo["status"] != "ready":
            issue_codes = sorted({i["code"] for i in combo["gate_report"].get("issues", [])})
            raise ServiceError(
                409,
                f"发布组合 {combo['combo_no']} 状态为 {combo['status']}，内容门未通过"
                f"（{', '.join(issue_codes) or '存在未决问题'}），客户端拒绝安装；"
                "请先完成地区审核/语义重核并重新发布。旧的最后可用安装不受影响",
            )
        manifests = rs.combo_manifests(db, combo_id, payload.region_code)
    return cs.stage_install(
        db,
        client_id=payload.client_id,
        region=payload.region_code,
        manifests=manifests,
        actor=user.username,
        combo_id=combo_id,
        fault=payload.fault,
    )


@client_router.post("/attempts/{attempt_id}/commit")
def commit_attempt(
    attempt_id: str,
    payload: ClientAttemptIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    client_id = payload.client_id if payload else "web-demo"
    return cs.commit_staged(db, client_id=client_id, attempt_id=attempt_id, actor=user.username)


@client_router.post("/attempts/{attempt_id}/abort")
def abort_attempt(
    attempt_id: str,
    payload: ClientAttemptIn | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    client_id = payload.client_id if payload else "web-demo"
    return cs.abort_staged(db, client_id=client_id, attempt_id=attempt_id, actor=user.username)


@client_router.post("/withdraw")
def client_withdraw(
    payload: ClientWithdrawIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return cs.withdraw_region(
        db, client_id=payload.client_id, region=payload.region_code, actor=user.username
    )


@client_router.post("/validate-bundle")
def validate_bundle(
    payload: ValidateBundleIn, _user: User = Depends(get_current_user)
) -> dict[str, Any]:
    from . import language_packages as lp

    try:
        return lp.validate_bundle(payload.manifests)
    except Exception as exc:  # 结构级错误也要以报告形式返回给实验室
        return {"ok": False, "errors": [{"code": "PARSE_ERROR", "message": str(exc)}],
                "quarantined_entries": [], "packages": [], "dependency_graph": {}}


@client_router.get("/fixtures")
def client_fixtures(_user: User = Depends(get_current_user)) -> list[dict[str, Any]]:
    return rf.catalog()


@client_router.get("/sample/{page_code}")
def client_sample(
    page_code: str,
    region_code: str = Query(...),
    client_id: str = "web-demo",
    variables: str | None = None,
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        vars_dict = json.loads(variables) if variables else {}
    except json.JSONDecodeError:
        raise ServiceError(422, "variables 必须是 JSON 对象字符串")
    return cs.sample_from_installed(
        db, client_id=client_id, region=region_code, page_code=page_code, variables=vars_dict
    )
