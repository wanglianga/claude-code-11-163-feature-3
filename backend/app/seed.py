"""种子数据：账号、两个虚构页面、40 个 Save/Reset 核心键、模板演示键，
以及地区变体迭代的固定演示数据集（region 页 100 键 / 1 基础 / 3 地区各 10 覆盖 /
种子发布组合 COMBO-SEED-0001 / 三地区客户端最后可用安装）。

核心布局（题目固定）：
- 文件页 file / 促销页 promo，每页 10 个 Save 键 + 10 个 Reset 键，同页语境标签一致。
- file.save.01 译“保存”、file.reset.01 译“重置”，二者 zh-CN 已审；其余 38 键为空。
- 促销 Save 的正确含义是“节省”，两页 Reset 都是“重置”——这些结论留给译审流程产出，种子不写死。

地区布局（本题迭代固定）：
- region 页 100 键（10 地区术语 + 80 共享短语 + 10 模板键）；
- 基础 zh-CN 100 条全部已批；zh-TW / zh-HK / zh-SG 各 10 条明确覆盖（已批），其余 90 继承。
"""

from __future__ import annotations

import json

from sqlalchemy import select

from .database import Base, SessionLocal, engine
from .models import (
    EventLog,
    KeyRevision,
    LanguageVariant,
    MessageKey,
    Page,
    RegionKeyState,
    RegionOverride,
    RegionReviewRecord,
    ReviewRecord,
    Translation,
    User,
)
from .region_data import (
    BASE_CODE,
    BASE_NAME,
    GLOSSARY,
    REGION_PAGE_CODE,
    REGION_PAGE_CONTEXT,
    REGION_PAGE_DESC,
    REGION_PAGE_NAME,
    REGIONS,
    build_dataset,
)

USERS = [
    ("pm", "PM 产品经理", "pm123", "pm"),
    ("trans", "小译（译者）", "trans123", "translator"),
    ("rev", "小审（审核人）", "rev123", "reviewer"),
    # 同时具备译者与审核人角色，用于验证“审核人与译者同一账号”必须被阻断。
    ("dual", "双职账号（译+审）", "dual123", "translator,reviewer"),
]

PAGES = [
    ("file", "文件工作台", "file-page", "文档管理产品里的文件操作页面"),
    ("promo", "促销活动页", "promo-page", "营销促销产品里的折扣活动页面"),
]


def _j(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


DEMO_KEYS = [
    # (key, page, context, 描述, 示例数据, 原文模板)
    (
        "file.welcome",
        "file",
        "file-page",
        "页面欢迎语，含具名占位符 {name}",
        {"name": "Ada"},
        "Welcome back, {name}",
    ),
    (
        "file.item_count",
        "file",
        "file-page",
        "文件数量复数消息，countVar=count，含 {count} 与 {name}",
        {"count": 3, "name": "Ada"},
        {
            "countVar": "count",
            "one": "You have 1 file, {name}",
            "other": "You have {count} files, {name}",
        },
    ),
    (
        "promo.offer",
        "promo",
        "promo-page",
        "促销省钱文案，含 {amount} 与 {name}（这里的 Save 是节省）",
        {"amount": "¥20", "name": "Ada"},
        "Save {amount} today, {name}!",
    ),
    (
        "promo.bonus_count",
        "promo",
        "promo-page",
        "剩余奖励复数消息，countVar=count",
        {"count": 1},
        {"countVar": "count", "one": "Only 1 bonus left", "other": "Only {count} bonuses left"},
    ),
]


def _seed_core(db) -> None:
    for username, display, pwd, role in USERS:
        db.add(User(username=username, display_name=display, password=pwd, role=role))

    page_map: dict[str, Page] = {}
    for code, name, ctx, desc in PAGES:
        p = Page(code=code, name=name, context_tag=ctx, description=desc)
        db.add(p)
        db.flush()
        page_map[code] = p

    def add_key(key: str, page_code: str, ctx: str, desc: str, sample: dict, source) -> MessageKey:
        mk = MessageKey(
            key=key,
            page_id=page_map[page_code].id,
            context_tag=ctx,
            description=desc,
            sample_data=_j(sample),
            current_revision=1,
        )
        db.add(mk)
        db.flush()
        db.add(
            KeyRevision(
                key_id=mk.id,
                revision=1,
                source_template=_j(source),
                context_tag=ctx,
                page_id=page_map[page_code].id,
                change_note="初始录入",
            )
        )
        for lang in ("zh-CN", "fr-FR"):
            db.add(Translation(key_id=mk.id, language=lang, status="empty", source_revision=1))
        return mk

    # 40 个核心键
    for page_code, ctx, save_meaning in (
        ("file", "file-page", "保存文件动作"),
        ("promo", "promo-page", "节省费用动作"),
    ):
        for i in range(1, 11):
            suffix = f"{i:02d}"
            add_key(
                f"{page_code}.save.{suffix}",
                page_code,
                ctx,
                f"{page_code} 页面 Save（{save_meaning}）第 {i} 个键",
                {},
                "Save",
            )
            add_key(
                f"{page_code}.reset.{suffix}",
                page_code,
                ctx,
                f"{page_code} 页面 Reset（重置）第 {i} 个键",
                {},
                "Reset",
            )

    for key, page_code, ctx, desc, sample, source in DEMO_KEYS:
        add_key(key, page_code, ctx, desc, sample, source)

    # 两条已审译文：file.save.01=保存，file.reset.01=重置（zh-CN）
    approved = [("file.save.01", "保存"), ("file.reset.01", "重置")]
    for key, text in approved:
        mk = db.scalar(select(MessageKey).where(MessageKey.key == key))
        tr = db.scalar(
            select(Translation).where(
                Translation.key_id == mk.id, Translation.language == "zh-CN"
            )
        )
        tr.target_template = _j(text)
        tr.status = "approved"
        tr.source_revision = 1
        tr.last_translator = "trans"
        tr.last_reviewer = "rev"
        db.add(
            ReviewRecord(
                translation_id=tr.id,
                key_id=mk.id,
                language="zh-CN",
                action="approved",
                source_revision=1,
                target_template=_j(text),
                reviewer="rev",
                comment="种子数据：页面样例确认通过",
            )
        )

    db.add(
        EventLog(
            actor="system",
            action="seed",
            target="init",
            detail="40 个 Save/Reset 核心键 + 4 个模板演示键；2 条 zh-CN 已审，其余为空",
        )
    )
    db.commit()
    print("seed: 核心数据完成（44 键 / 4 用户 / 2 页面）")


def _seed_regions(db) -> None:
    if db.get(LanguageVariant, BASE_CODE):
        print("seed: 地区拓扑已存在，跳过地区种子（幂等）")
        return

    page = Page(
        code=REGION_PAGE_CODE, name=REGION_PAGE_NAME, context_tag=REGION_PAGE_CONTEXT,
        description=REGION_PAGE_DESC,
    )
    db.add(page)
    db.flush()

    db.add(LanguageVariant(code=BASE_CODE, name=BASE_NAME, kind="base", parent_code=None, sort_order=0))
    for code, name, sort in REGIONS:
        db.add(
            LanguageVariant(code=code, name=name, kind="region", parent_code=BASE_CODE, sort_order=sort)
        )
    # 既有法语语言作为独立 plain 节点保留在拓扑表中（不参与基础-地区树）。
    db.add(LanguageVariant(code="fr-FR", name="Français", kind="plain", parent_code=None, sort_order=9))
    db.flush()

    key_id_by_key: dict[str, int] = {}
    for row in build_dataset():
        mk = MessageKey(
            key=row["key"],
            page_id=page.id,
            context_tag=REGION_PAGE_CONTEXT,
            description=row["description"],
            sample_data=_j(row["sample_data"]),
            current_revision=1,
        )
        db.add(mk)
        db.flush()
        key_id_by_key[row["key"]] = mk.id
        db.add(
            KeyRevision(
                key_id=mk.id, revision=1, source_template=_j(row["source"]),
                context_tag=REGION_PAGE_CONTEXT, page_id=page.id, change_note="地区演示初始录入",
            )
        )
        base_tr = Translation(
            key_id=mk.id, language=BASE_CODE, target_template=_j(row["base_template"]),
            status="approved", source_revision=1, last_translator="trans", last_reviewer="rev",
        )
        db.add(base_tr)
        db.flush()
        db.add(
            ReviewRecord(
                translation_id=base_tr.id, key_id=mk.id, language=BASE_CODE,
                action="approved", source_revision=1, target_template=_j(row["base_template"]),
                reviewer="rev", comment="种子数据：地区样例产品基础译文已确认",
            )
        )
        # 法语空稿，保持译者工作区对全部键可见。
        db.add(Translation(key_id=mk.id, language="fr-FR", status="empty", source_revision=1))

    # 每地区 10 条明确覆盖（共 30），三态为 override 且已批准。
    for code, _name, _sort in REGIONS:
        for gkey, _source, _base, texts in GLOSSARY:
            text = texts[code]
            kid = key_id_by_key[gkey]
            st = RegionKeyState(region_code=code, key_id=kid, mode="override", updated_by="seed")
            db.add(st)
            db.flush()
            ov = RegionOverride(
                state_id=st.id, key_id=kid, region_code=code, target_template=_j(text),
                status="approved", source_revision=1, needs_recheck=False,
                last_translator="trans", last_reviewer="rev",
            )
            db.add(ov)
            db.flush()
            db.add(
                RegionReviewRecord(
                    override_id=ov.id, key_id=kid, region_code=code, action="approved",
                    source_revision=1, target_template=_j(text), reviewer="rev",
                    comment="种子数据：地区特有译法经地区审核确认",
                )
            )

    db.add(
        EventLog(
            actor="system", action="seed.regions", target="region-topology",
            detail="zh-CN 基础 + zh-TW/zh-HK/zh-SG；region 页 100 键；每地区 10 覆盖（共 30）",
        )
    )
    db.flush()

    # 固定种子发布组合（overlay-v1：基础 100 + 三地区覆盖 30 = 130 条目）。
    from . import client_service as cs
    from . import region_services as rs

    fixed = {"base": {"package_no": "LP-BASE-ZHCN-SEED1"}}
    for code, _n, _s in REGIONS:
        fixed[code] = {"package_no": f"LP-OV-{code.replace('-', '').upper()}-SEED1"}
    combo = rs.build_combo(
        db, "system", REGION_PAGE_CODE,
        combo_no="COMBO-SEED-0001", version="1.0.0", fixed_package_nos=fixed,
    )
    # 三个地区各安装原子对，并建立“最后一次可用安装”指针（含文件快照）。
    for code, _n, _s in REGIONS:
        manifests = rs.combo_manifests(db, combo["id"], code)
        cs.stage_install(
            db, client_id=cs.DEFAULT_CLIENT, region=code, manifests=manifests,
            actor="system", combo_id=combo["id"],
        )
    db.commit()
    print("seed: 地区数据完成（1 基础 + 3 地区 / 100 键 / 30 覆盖 / COMBO-SEED-0001 与三地区初始安装）")


def seed() -> None:
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        if db.scalar(select(User).where(User.username == "pm")):
            print("seed: 核心数据已存在，跳过核心种子")
        else:
            _seed_core(db)
        _seed_regions(db)
    finally:
        db.close()


if __name__ == "__main__":
    seed()
