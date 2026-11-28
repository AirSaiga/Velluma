# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""故事画布层：StoryGraph / StoryNode / StoryEdge / StoryTextCandidate / StoryWorkspaceSnapshot。

设计稿：docs/next-phase/21-story-canvas/（主文 + 分册三 §3）；契约唯一权威
docs/agent/story-graph.md。

不变量（模型层只承载，校验在 services/story_graph/）：
- Chapter.content_text 仍是作者正式正文的唯一事实源；节点只存剧情结构，
  候选只存未采纳文字——二者都不复制「当前正文」。
- 场景正文归属 = Chapter HTML 里的 `<section data-story-node-id="节点 UUID">`
  （稳定身份；作者改字不改标识，节点表不存 accepted HTML）。
- `StoryGraph.current_node_id` 是软引用（不建与 story_nodes 的双表循环外键）；
  由服务层校验存在性与同图归属。
- 五张表全部书籍级（带 book_id 走 direct 圈行），已进 book_archive 注册表；
  story_nodes.parent_id 自引用 → 备份还原两阶段回填；原 ID 直复是硬依赖
  （正文 HTML 里的 story_node_id 与节点 UUID 互相引用，不得重映射）。
- 候选 status：generating / pending / failed / interrupted / cancelled /
  applied / discarded（services/story_graph/candidates.py 为状态机唯一权威）。
"""
from sqlalchemy import Column, String, Text, Integer, DateTime, Float, ForeignKey
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from backend.database import Base

from ._common import generate_uuid, utc_now


class StoryGraph(Base):
    """一本书的创作图（MVP 一书一图；节点经 chapter_id 归属不同章）。

    revision 是图结构乐观并发版本：节点/边/方向/正文归属等结构变化递增；
    纯视野变化（选中、平移、缩放、折叠、面板）只写 view_state 不递增。
    chapter_flags 按章记录图侧旗标（如局部修订后「本章检查需重新运行」、
    旧短篇导入时未分配正文的来源 run）。
    """

    __tablename__ = "story_graphs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    book_id = Column(
        UUID(as_uuid=True), ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False, unique=True, index=True,
    )
    revision = Column(Integer, default=1, nullable=False)
    # 当前工作位置软引用（与 view_state.current_node_id 同步；不建 FK）
    current_node_id = Column(UUID(as_uuid=True), nullable=True)
    # 起点念头（作者从一个念头开始；可空）
    premise = Column(Text, nullable=True)
    view_state = Column(JSONB, nullable=True)
    chapter_flags = Column(JSONB, default=dict)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    # uow 依赖边：同 flush 新建书+图时插入序由 relationship 决定（AGENTS 纪律）
    book = relationship("Book")


class StoryNode(Base):
    """图节点：作品层场景（kind=scene，无 parent）或场景层内部节点（kind=beat，
    必须挂在同图同章的 scene 下，beat 不可再嵌套）。

    direction_state：proposed / approved / discarded / superseded；
    content_state：empty / draft / accepted / needs_review —— 由真实场景块、
    保存结果与候选采纳事务驱动，通用图编辑不得直接写 accepted；
    needs_review_reason：需复核原因（作者可读）；ownership_lost 由此区分。
    """

    __tablename__ = "story_nodes"

    id = Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    book_id = Column(
        UUID(as_uuid=True), ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    graph_id = Column(
        UUID(as_uuid=True), ForeignKey("story_graphs.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    chapter_id = Column(
        UUID(as_uuid=True), ForeignKey("chapters.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )
    parent_id = Column(
        UUID(as_uuid=True), ForeignKey("story_nodes.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )
    kind = Column(String(16), default="scene", nullable=False)
    # beat 四类作者语言：plot 推进 / reaction 反应 / atmosphere 氛围 / transition 过渡
    beat_kind = Column(String(16), nullable=True)
    title = Column(String(300), default="", nullable=False)
    summary = Column(Text, default="", nullable=False)   # 一句话事件
    change = Column(Text, nullable=True)                 # 一句话变化
    goal = Column(Text, nullable=True)                   # 当下目标
    entry_state = Column(Text, nullable=True)            # 入场状态
    reason = Column(Text, nullable=True)                 # 为什么此时发生
    participants = Column(JSONB, default=list)           # [{name, action?}]
    preserve = Column(JSONB, default=list)               # 保留点
    withhold = Column(JSONB, default=list)               # 暂不写出
    # 画面信息：{location, visible_action, focus, emotion?}（可空，不编造）
    visual = Column(JSONB, nullable=True)
    target_chars = Column(Integer, nullable=True)        # 正文预算
    origin = Column(String(16), default="author", nullable=False)   # author / ai
    direction_state = Column(String(16), default="proposed", nullable=False)
    content_state = Column(String(16), default="empty", nullable=False)
    needs_review_reason = Column(Text, nullable=True)
    revision = Column(Integer, default=1, nullable=False)
    # 阅读顺序（同章 scene 间；beat 在 scene 内）——与画布摆放（pos_x/pos_y）分开
    position = Column(Integer, default=0, nullable=False)
    pos_x = Column(Float, nullable=True)
    pos_y = Column(Float, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    graph = relationship("StoryGraph")
    chapter = relationship("Chapter")
    parent = relationship("StoryNode", remote_side=[id], back_populates="children")
    children = relationship(
        "StoryNode", back_populates="parent", cascade="all, delete-orphan",
        foreign_keys=[parent_id],
    )


class StoryEdge(Base):
    """图边：sequence（接着发生，构成正式路径）/ parallel（与此同时，需明确章内
    顺序）/ reference（呼应·伏笔·出处，默认隐藏）。候选分支 = proposed 节点 +
    proposed sequence 边，不另造视觉专用边。正式路径要求边与两端节点均 approved。
    """

    __tablename__ = "story_edges"

    id = Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    book_id = Column(
        UUID(as_uuid=True), ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    graph_id = Column(
        UUID(as_uuid=True), ForeignKey("story_graphs.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    source_node_id = Column(
        UUID(as_uuid=True), ForeignKey("story_nodes.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    target_node_id = Column(
        UUID(as_uuid=True), ForeignKey("story_nodes.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    kind = Column(String(16), default="sequence", nullable=False)
    direction_state = Column(String(16), default="proposed", nullable=False)
    revision = Column(Integer, default=1, nullable=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    # uow 依赖边（AGENTS 纪律：flush 跨表排序按 relationship 而非裸 FK）：
    # 改接边（UPDATE）必须排在删端点节点（DELETE，DB 侧 CASCADE 会连带删边）
    # 之前，否则 UPDATE 命中 0 行报 StaleDataError。passive_deletes=True：
    # 删节点时交给 DB 的 ON DELETE CASCADE，不在 ORM 侧把 NOT NULL 外键置空。
    graph = relationship("StoryGraph")
    source_node = relationship("StoryNode", foreign_keys=[source_node_id], passive_deletes=True)
    target_node = relationship("StoryNode", foreign_keys=[target_node_id], passive_deletes=True)


class StoryTextCandidate(Base):
    """当前场正文候选（未采纳的 AI 文字或作者候选草稿——物理隔离于 Chapter）。

    候选/请求 ID 在模型调用前分配；request_id 同时用于双击与网络重试幂等。
    base_* 三元基准 + structure_snapshot（当前场内部展开/保留点/路径边界精确
    快照）：采纳时逐一重验，任一变化即 409（这份候选基于旧稿）。
    reconcile：写后对账结果 {status: checked|degraded, summary, changes[], hints[],
    quality[]}——模型提示带原文证据，不冒充确定事实检查。
    """

    __tablename__ = "story_text_candidates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    request_id = Column(String(64), nullable=False, unique=True, index=True)
    book_id = Column(
        UUID(as_uuid=True), ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    graph_id = Column(
        UUID(as_uuid=True), ForeignKey("story_graphs.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    node_id = Column(
        UUID(as_uuid=True), ForeignKey("story_nodes.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    chapter_id = Column(
        UUID(as_uuid=True), ForeignKey("chapters.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    mode = Column(String(16), nullable=False)            # write / tighten / expand / rewrite
    instruction = Column(Text, nullable=True)
    base_node_revision = Column(Integer, nullable=False)
    base_graph_revision = Column(Integer, nullable=False)
    base_content_hash = Column(String(64), nullable=False)
    structure_snapshot = Column(JSONB, nullable=True)
    candidate_html = Column(Text, nullable=True)
    author_edited_html = Column(Text, nullable=True)
    revision = Column(Integer, default=1, nullable=False)
    status = Column(String(16), default="generating", nullable=False, index=True)
    style_snapshot = Column(JSONB, nullable=True)
    reconcile = Column(JSONB, nullable=True)
    error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    applied_at = Column(DateTime, nullable=True)

    graph = relationship("StoryGraph")


class StoryWorkspaceSnapshot(Base):
    """高风险结构操作前的有限操作快照（中间插入/重排/删除已写场/改向重写）。

    不是全功能版本系统：只存操作前相关图结构与相关 Chapter 正文；恢复本身
    也先保护当前状态。命名快照（label 非空）不得被静默清理。
    """

    __tablename__ = "story_workspace_snapshots"

    id = Column(UUID(as_uuid=True), primary_key=True, default=generate_uuid)
    book_id = Column(
        UUID(as_uuid=True), ForeignKey("books.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    graph_id = Column(
        UUID(as_uuid=True), ForeignKey("story_graphs.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    chapter_id = Column(
        UUID(as_uuid=True), ForeignKey("chapters.id", ondelete="CASCADE"),
        nullable=True, index=True,
    )
    reason = Column(String(32), nullable=False)
    label = Column(Text, nullable=True)
    graph_payload = Column(JSONB, nullable=False)
    chapter_content = Column(Text, nullable=True)
    related_node_ids = Column(JSONB, default=list)
    restored_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    graph = relationship("StoryGraph")
