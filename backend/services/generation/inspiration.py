# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""
Velluma - AI Novel Writing Assistant
Copyright (C) 2026 Velluma Project Contributors

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as published by
the Free Software Foundation, either version 3 of the License, or
(at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""

"""
灵感服务模块。

职责：加载灵感生成上下文，并调用 LLM 产出章节灵感条目。

主要功能：
- load_inspiration_context: 装配书籍/章节/角色/伏笔上下文
- generate_inspirations: 生成结构化灵感条目

使用场景：
- routes/inspiration.py: 灵感路由调用
"""

import json
from typing import Optional, List, Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.models import Book, Chapter, Character, PlotLedger
from backend.services.llm import call_llm


class InspirationContext:
    """灵感生成上下文"""

    def __init__(
        self,
        book: Book,
        current_chapter: Optional[Chapter],
        previous_chapter: Optional[Chapter],
        characters: List[Character],
        open_hooks: List[Any],
    ):
        self.book = book
        self.current_chapter = current_chapter
        self.previous_chapter = previous_chapter
        self.characters = characters
        self.open_hooks = open_hooks


class InspirationItem:
    """灵感项"""

    def __init__(
        self,
        idea_type: str,
        title: str,
        description: str,
        impact: str,
    ):
        self.idea_type = idea_type
        self.title = title
        self.description = description
        self.impact = impact

    def to_dict(self) -> dict:
        return {
            "idea_type": self.idea_type,
            "title": self.title,
            "description": self.description,
            "impact": self.impact,
        }


async def load_inspiration_context(
    db: AsyncSession,
    book_id: str,
    chapter_id: Optional[str] = None,
    active_character_ids: Optional[List[str]] = None,
) -> Optional[InspirationContext]:
    """
    加载灵感生成的上下文。

    Args:
        db: 数据库会话
        book_id: 书籍 ID
        chapter_id: 章节 ID（可选）
        active_character_ids: 活跃角色 ID 列表

    Returns:
        灵感上下文或 None
    """
    book_result = await db.execute(select(Book).where(Book.id == book_id))
    book = book_result.scalar_one_or_none()
    if not book:
        return None

    current_chapter = None
    previous_chapter = None
    if chapter_id:
        chapter_result = await db.execute(
            select(Chapter)
            .options(selectinload(Chapter.story_beats))
            .where(Chapter.id == chapter_id)
        )
        current_chapter = chapter_result.scalar_one_or_none()

        if current_chapter and current_chapter.chapter_number > 1:
            prev_result = await db.execute(
                select(Chapter)
                .where(
                    Chapter.book_id == book_id,
                    Chapter.chapter_number == current_chapter.chapter_number - 1
                )
            )
            previous_chapter = prev_result.scalar_one_or_none()

    characters = []
    if active_character_ids:
        char_result = await db.execute(
            select(Character).where(Character.id.in_(active_character_ids))
        )
        characters = list(char_result.scalars().all())
    else:
        char_result = await db.execute(select(Character).where(Character.book_id == book_id))
        characters = list(char_result.scalars().all())

    hooks_result = await db.execute(
        select(PlotLedger)
        .where(
            PlotLedger.book_id == book_id,
            PlotLedger.status == "open"
        )
    )
    open_hooks = list(hooks_result.scalars().all())

    return InspirationContext(
        book=book,
        current_chapter=current_chapter,
        previous_chapter=previous_chapter,
        characters=characters,
        open_hooks=open_hooks,
    )


async def generate_inspirations(
    context: InspirationContext,
    chapter_title: str,
    temperature: float = 0.9,
    global_taboos: Optional[str] = None,
    author_intent: Optional[str] = None,
) -> List[InspirationItem]:
    """
    生成灵感列表。

    Args:
        context: 灵感上下文
        chapter_title: 章节标题
        api_key: API Key
        base_url: Base URL
        model: 模型名称
        temperature: 温度参数
        global_taboos: 全局禁忌
        author_intent: 作者意图

    Returns:
        灵感列表
    """
    characters_text = "\n".join(
        [f"- {c.name}: {c.static_prompt or '暂无设定'}" for c in context.characters[:5]]
    )

    hooks_text = ""
    if context.open_hooks:
        hooks_text = "【开放伏笔】\n" + "\n".join(
            [f"- {h.content}" for h in context.open_hooks[:5]]
        )

    summary_text = ""
    if context.previous_chapter:
        summary_text = context.previous_chapter.summary or context.previous_chapter.content_text or ""
        if len(summary_text) > 500:
            summary_text = summary_text[:500] + "..."

    system_prompt = """你是一个专业的小说创作灵感助手。你的任务是基于给定的上下文，生成4个创意性的后续剧情灵感。

请严格以 JSON 格式返回，格式如下：
{
  "inspirations": [
    {
      "idea_type": "plot_twist",  // 点子类型：剧情转折(plot_twist) / 关键冲突(key_conflict) / 新设伏笔(new_hook) / 平稳叙事(smooth_narrative)
      "title": "简短标题",
      "description": "百字左右的具体事件描述",
      "impact": "这步棋对后续格局的影响/好处"
    }
  ]
}

请确保灵感：
- 必须正好生成4个灵感
- 具有创意性和戏剧性
- 与前文逻辑连贯
- 不违反全局禁忌
- 能够推动剧情发展"""

    user_prompt = f"""【书籍信息】
书名：{context.book.title or '未命名'}
类型：{context.book.genre or '未知'}

【世界观设定】
{context.book.worldview_settings or '暂无世界观设定'}

【全局禁忌】
{global_taboos or '暂无禁忌'}

【作者意图】
{author_intent or '暂无特定意图'}

【前情提要】
{summary_text or '暂无前情提要'}

【核心角色】
{characters_text or '暂无角色信息'}

{hooks_text if hooks_text else ''}

【当前章节】
{chapter_title or '未命名'}

请生成4个创意性的后续剧情灵感：
"""

    try:
        response = await call_llm(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            # 灵感生成是文学创意产出（2026-09-15 槽位归位），归写作槽
            model_type="creative",
            temperature=temperature,
            max_tokens=3000,
            response_format={"type": "json_object"},
        )

        if not response:
            return []

        data = json.loads(response)
        inspirations = data.get("inspirations", [])

        VALID_TYPES = {"plot_twist", "key_conflict", "new_hook", "smooth_narrative"}
        
        valid_inspirations = []
        for item in inspirations:
            if not item.get("description"):
                continue
                
            idea_type = item.get("idea_type", "plot_twist")
            if idea_type not in VALID_TYPES:
                idea_type = "plot_twist"
                
            valid_inspirations.append(
                InspirationItem(
                    idea_type=idea_type,
                    title=item.get("title", "无标题"),
                    description=item.get("description", ""),
                    impact=item.get("impact", ""),
                )
            )
            
        return valid_inspirations
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"Failed to generate inspirations: {e}")
        return []
