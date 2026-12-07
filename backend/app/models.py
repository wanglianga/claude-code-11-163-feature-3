"""数据模型：用户、消息键（含历史版本）、语境、译稿、审核结论、预填建议、事件日志、发布批次。

地区变体迭代新增：
- LanguageVariant  项目语言拓扑（一个基础语言 + 多个地区变体，地区单指一个基础，父链禁止成环）；
- RegionKeyState   每地区每键的三态决策（uncovered / override / force_source）与空串产品批准；
- RegionOverride   地区明确译文的草稿/送审/批准状态机与“原文变更后待语义重核”标记；
- RegionReviewRecord 地区覆盖稿审核流水；
- RegionCombo / PackageArtifact 发布组合与其生成的语言包产物（本交付生成 overlay-v1）；
- ClientInstallRecord / ClientActiveInstall 本地客户端模拟的安装流水与每地区当前生效组合。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(128))
    # 虚构平台，密码仅作演示，不做真实鉴权强度承诺。
    password: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(16))  # pm / translator / reviewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Page(Base):
    """虚构产品页面（文件页 / 促销页）。"""

    __tablename__ = "pages"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    context_tag: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, default="")


class MessageKey(Base):
    """消息键。键在项目内唯一；原文改字不换键，历史版本保留在 KeyRevision。"""

    __tablename__ = "message_keys"
    __table_args__ = (UniqueConstraint("key", name="uq_message_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(128), index=True)
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id"))
    # 当前语境标签；键移到新语境后旧批次仍保留快照里的旧标签。
    context_tag: Mapped[str] = mapped_column(String(64), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    sample_data: Mapped[str] = mapped_column(Text, default="{}")  # JSON 字符串
    current_revision: Mapped[int] = mapped_column(Integer, default=1)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    page: Mapped[Page] = relationship()
    revisions: Mapped[list["KeyRevision"]] = relationship(
        back_populates="message_key", cascade="all, delete-orphan"
    )
    translations: Mapped[list["Translation"]] = relationship(
        back_populates="message_key", cascade="all, delete-orphan"
    )


class KeyRevision(Base):
    """原文版本快照。每次原文/语境变化新增一行，译稿与发布批次引用具体版本号。"""

    __tablename__ = "key_revisions"
    __table_args__ = (
        UniqueConstraint("key_id", "revision", name="uq_key_revision"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    source_template: Mapped[str] = mapped_column(Text)  # 规范 JSON
    context_tag: Mapped[str] = mapped_column(String(64))
    page_id: Mapped[int] = mapped_column(ForeignKey("pages.id"))
    change_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    message_key: Mapped[MessageKey] = relationship(back_populates="revisions")


class Translation(Base):
    """某键某目标语言的译稿与审核状态。

    状态机：empty -> draft -> submitted -> approved；退回回到 draft；
    源文版本变化时若曾批准则回到 submitted（重开审核），草稿保持 draft 并标记过期。
    """

    __tablename__ = "translations"
    __table_args__ = (
        UniqueConstraint("key_id", "language", name="uq_translation_key_language"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    language: Mapped[str] = mapped_column(String(16), index=True)
    target_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="empty", index=True)
    source_revision: Mapped[int] = mapped_column(Integer, default=1)
    suggested: Mapped[bool] = mapped_column(Boolean, default=False)  # 当前译文是否来自预填建议
    last_translator: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_reviewer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    message_key: Mapped[MessageKey] = relationship(back_populates="translations")


class ReviewRecord(Base):
    """审核结论流水：批准/退回都留痕，可追到具体原文版本与发布批次之外的历史。"""

    __tablename__ = "review_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    translation_id: Mapped[int] = mapped_column(ForeignKey("translations.id"), index=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    language: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(16))  # approved / rejected
    source_revision: Mapped[int] = mapped_column(Integer)
    target_template: Mapped[str] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(String(64))
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PrefillSuggestion(Base):
    """预填建议记录（建议永不自动通过，只生成待审 draft）。"""

    __tablename__ = "prefill_suggestions"

    id: Mapped[int] = mapped_column(primary_key=True)
    target_key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    source_key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"))
    language: Mapped[str] = mapped_column(String(16), index=True)
    strategy: Mapped[str] = mapped_column(String(32))  # cross_context / context_bound
    target_template: Mapped[str] = mapped_column(Text)
    applied: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EventLog(Base):
    """平台操作审计日志。"""

    __tablename__ = "event_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str] = mapped_column(String(256), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ReleaseBatch(Base):
    """发布批次：按目标语言冻结快照，未审稿不得进包，缺译按固定规则回退原文并标识。"""

    __tablename__ = "release_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_no: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    language: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default="published")  # published
    total_keys: Mapped[int] = mapped_column(Integer, default=0)
    translated_count: Mapped[int] = mapped_column(Integer, default=0)
    fallback_count: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    items: Mapped[list["ReleaseItem"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )


class ReleaseItem(Base):
    """批次内逐键快照：当时原文、语境、译文、版本号、是否回退，保证新旧原文不混入同一批次。"""

    __tablename__ = "release_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("release_batches.id"), index=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"))
    key: Mapped[str] = mapped_column(String(128))
    page_code: Mapped[str] = mapped_column(String(64))
    context_tag: Mapped[str] = mapped_column(String(64))
    source_revision: Mapped[int] = mapped_column(Integer)
    source_template: Mapped[str] = mapped_column(Text)
    target_template: Mapped[str] = mapped_column(Text)
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewer: Mapped[str | None] = mapped_column(String(64), nullable=True)

    batch: Mapped[ReleaseBatch] = relationship(back_populates="items")


# ---------- 地区语言变体 ----------

class LanguageVariant(Base):
    """项目语言拓扑节点。

    kind=base：项目唯一基础语言（parent_code 为空）；
    kind=region：地区变体，parent_code 单指其基础语言（业务上必须指向 base）；
    kind=plain：不属于地区树的独立语言（如既有 fr-FR）。
    父链在服务层做环检测；包依赖图的环由协议内核校验。
    """

    __tablename__ = "language_variants"

    code: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(16), default="region")  # base / region / plain
    parent_code: Mapped[str | None] = mapped_column(
        String(16), ForeignKey("language_variants.code"), nullable=True, index=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RegionKeyState(Base):
    """某地区对某键的明确状态（三态互斥）。

    - uncovered：未覆盖，解析时取当前配对基础译文，基础缺译再回原文；
    - override：明确地区译文（文本在 RegionOverride，空串须 blank_approved）；
    - force_source：明确回原文（地区审核人的决定，基础后来补译也不改变）。
    切换状态不删除 RegionOverride 工作稿，便于来回操作与留痕。
    """

    __tablename__ = "region_key_states"
    __table_args__ = (
        UniqueConstraint("region_code", "key_id", name="uq_region_key_state"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    region_code: Mapped[str] = mapped_column(String(16), index=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    mode: Mapped[str] = mapped_column(String(16), default="uncovered")
    # 空字符串只有经产品（PM）批准确实应空白才合法；空串永远不是删除。
    blank_approved: Mapped[bool] = mapped_column(Boolean, default=False)
    blank_approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    blank_approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    override: Mapped["RegionOverride | None"] = relationship(
        back_populates="state", cascade="all, delete-orphan", uselist=False
    )


class RegionOverride(Base):
    """地区明确译文工作稿与审核状态机（empty/draft/submitted/approved）。

    原文版本变化后，已批准覆盖稿重开为 submitted 并置 needs_recheck=True，
    要求地区审核人核对语义是否仍相符；重新批准后清除标记并对齐新版本。
    """

    __tablename__ = "region_overrides"
    __table_args__ = (
        UniqueConstraint("region_code", "key_id", name="uq_region_override_key"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    state_id: Mapped[int] = mapped_column(
        ForeignKey("region_key_states.id"), unique=True, index=True
    )
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    region_code: Mapped[str] = mapped_column(String(16), index=True)
    target_template: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="empty", index=True)
    source_revision: Mapped[int] = mapped_column(Integer, default=1)
    needs_recheck: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    last_translator: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_reviewer: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    state: Mapped[RegionKeyState] = relationship(back_populates="override")


class RegionReviewRecord(Base):
    """地区覆盖稿审核流水（批准/退回，含所依据原文版本）。"""

    __tablename__ = "region_review_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    override_id: Mapped[int] = mapped_column(ForeignKey("region_overrides.id"), index=True)
    key_id: Mapped[int] = mapped_column(ForeignKey("message_keys.id"), index=True)
    region_code: Mapped[str] = mapped_column(String(16), index=True)
    action: Mapped[str] = mapped_column(String(16))  # approved / rejected
    source_revision: Mapped[int] = mapped_column(Integer)
    target_template: Mapped[str] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(String(64))
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class RegionCombo(Base):
    """发布组合：一次发布产出的基础包 + 各地区覆盖包（本交付生成 overlay-v1）。

    status=ready 表示依赖校验通过且无未清审核门；blocked 表示存在
    “地区特译未重核/未批准”等内容门问题，包产物已快照但客户端拒绝安装。
    """

    __tablename__ = "region_combos"

    id: Mapped[int] = mapped_column(primary_key=True)
    combo_no: Mapped[str] = mapped_column(String(48), unique=True, index=True)
    protocol: Mapped[str] = mapped_column(String(16), default="overlay-v1")
    page_code: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[str] = mapped_column(String(16), default="1.0.0")
    status: Mapped[str] = mapped_column(String(16), default="ready", index=True)
    total_keys: Mapped[int] = mapped_column(Integer, default=0)
    gate_report: Mapped[str] = mapped_column(Text, default="{}")
    validation_report: Mapped[str] = mapped_column(Text, default="{}")
    accounting: Mapped[str] = mapped_column(Text, default="{}")
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    packages: Mapped[list["PackageArtifact"]] = relationship(
        back_populates="combo", cascade="all, delete-orphan", order_by="PackageArtifact.id"
    )


class PackageArtifact(Base):
    """语言包产物：完整清单 JSON 落库（含校验和），客户端按包号/版本精确配对。"""

    __tablename__ = "package_artifacts"

    id: Mapped[int] = mapped_column(primary_key=True)
    combo_id: Mapped[int] = mapped_column(ForeignKey("region_combos.id"), index=True)
    package_no: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    format: Mapped[str] = mapped_column(String(16))  # overlay-v1
    kind: Mapped[str] = mapped_column(String(24))  # base / region-overlay
    language_code: Mapped[str] = mapped_column(String(16), index=True)
    version: Mapped[str] = mapped_column(String(16))
    base_package_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    base_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    entry_count: Mapped[int] = mapped_column(Integer, default=0)
    checksum: Mapped[str] = mapped_column(String(80), default="")
    manifest: Mapped[str] = mapped_column(Text)  # 完整包清单 JSON
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    combo: Mapped[RegionCombo] = relationship(back_populates="packages")


class ClientInstallRecord(Base):
    """客户端模拟安装流水（追加式）：暂存、提交、撤回都留痕。

    提交成功记录实际包号与地区，并保存当时解析出的完整有效集合快照；
    样例产品直接从该快照渲染——真正加载已安装组合，而非只改后台状态。
    """

    __tablename__ = "client_install_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), index=True)
    region_code: Mapped[str] = mapped_column(String(16), index=True)
    action: Mapped[str] = mapped_column(String(16))  # install / withdraw / stage
    status: Mapped[str] = mapped_column(String(16), default="staging")  # staging/committed/aborted/withdrawn
    combo_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    attempt_id: Mapped[str | None] = mapped_column(String(48), nullable=True, index=True)
    package_nos: Mapped[str] = mapped_column(Text, default="{}")  # {"base": ..., "region": ...}
    versions: Mapped[str] = mapped_column(Text, default="{}")
    effective_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True)
    fault: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor: Mapped[str] = mapped_column(String(64), default="web-demo")
    detail: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ClientActiveInstall(Base):
    """每个客户端×地区当前生效的安装记录指针（原子切换；撤回后回指上一次可用安装）。"""

    __tablename__ = "client_active_installs"
    __table_args__ = (
        UniqueConstraint("client_id", "region_code", name="uq_client_region_active"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    client_id: Mapped[str] = mapped_column(String(64), index=True)
    region_code: Mapped[str] = mapped_column(String(16), index=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("client_install_records.id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
