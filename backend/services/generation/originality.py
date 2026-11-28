# SPDX-License-Identifier: PolyForm-Shield-1.0.0
# Copyright (C) 2026 Velluma Contributors
"""题材构思对本次检索来源的确定性查重（纯函数，无网络/LLM）。

判定刻意保守：只比较规范化后的可见字符，不猜测语义相似。
- 书名：至少 3 个规范化字符，且不是常见题材标签；完整连续出现在来源标题或正文中才命中。
- 连续文本：四个故事字段与任一来源标题/正文的最长公共连续子串达到 24 字即拒绝。
- ngram：8 字 shingles；构思字段至少 32 字、共享至少 4 个且构思侧覆盖率至少 35% 时拒绝，
  用于补足有少量插入/删改、尚未形成 24 字连续重合的照抄。
- 单源细节簇：至少 3 个来源才启用；jieba 名词/专名类词元经过通用词过滤后，
  至少 3 个不同词同时只命中同一个来源即拒绝。这是词面集中复用证据，不是语义相似判断。

``longest_match`` 始终只表示四个故事字段的最长连续重合，不把书名命中混入长度。
``matched_source_ids`` 只记录达到上述拒绝证据阈值的来源，避免把常见词或偶然短重合包装成问题。
"""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any, Dict, List, Mapping, Sequence, Tuple
import unicodedata

TEXT_FIELDS = ("premise", "protagonist", "core_conflict", "opening_hook")
MIN_TITLE_CHARS = 3
LONGEST_MATCH_LIMIT = 24
NGRAM_SIZE = 8
NGRAM_MIN_IDEA_CHARS = 32
NGRAM_MIN_SHARED = 4
NGRAM_MIN_COVERAGE = 0.35
DETAIL_CLUSTER_MIN_SOURCES = 3
DETAIL_CLUSTER_MIN_TERMS = 3

# 短通用标签不是书名证据；长书名仍按完整连续命中处理。
_GENERIC_TITLE_LABELS = {
    "小说", "网文", "网络文学", "故事", "作品", "题材", "原创", "热门", "新书",
    "短篇", "长篇", "短篇小说", "长篇小说", "短篇故事", "长篇故事",
    "悬疑", "都市", "言情", "玄幻", "奇幻", "科幻", "历史", "现实", "青春",
    "武侠", "仙侠", "灵异", "军事", "游戏", "体育", "轻小说", "系统流",
    "悬疑短篇", "悬疑小说", "都市小说", "言情小说", "玄幻小说", "科幻小说",
    "小说推荐", "热门小说", "原创小说", "新书榜", "阅读榜", "排行榜",
}
_DETAIL_COMMON_WORDS = {
    "主角", "配角", "人物", "角色", "情节", "剧情", "设定", "背景", "内容", "来源",
    "材料", "网页", "标题", "正文", "摘要", "榜单", "阅读", "推荐", "平台", "番茄",
    "创作", "写作", "方向", "构思", "灵感", "类型", "标签", "元素", "风格", "信号",
    "趋势", "市场", "连载", "完本", "排名", "在读", "统计", "时间", "官方", "公开",
    "参考", "谨慎", "抽象", "具体", "持续", "推动", "核心", "冲突", "开篇", "钩子",
    "身份", "目标", "特点", "理由", "名字", "名称", "世界", "生活", "未来", "过去",
    "家人", "朋友", "敌人", "少年", "少女", "男人", "女人", "青年", "侦探", "警察",
    "医生", "教师", "律师", "作家", "记者", "学生", "老板", "员工", "真相", "秘密",
    "记忆", "失踪", "死亡", "案件", "事件", "资料", "地点", "器物", "港口", "城市",
}


def normalize_chinese_text(value: Any) -> str:
    """NFKC + 小写归一，只保留 Unicode 字母/数字；标点、空白和控制符不参与匹配。"""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return "".join(char for char in text if char.isalnum())


_GENERIC_TITLES = {normalize_chinese_text(label) for label in _GENERIC_TITLE_LABELS}
_DETAIL_STOPWORDS = {
    normalize_chinese_text(label)
    for label in (_GENERIC_TITLE_LABELS | _DETAIL_COMMON_WORDS)
}


def _longest_common_substring(left: str, right: str) -> int:
    """返回字符级最长公共连续子串长度；禁用 difflib 的常用字符自动忽略。"""
    if not left or not right:
        return 0
    return SequenceMatcher(None, left, right, autojunk=False).find_longest_match().size


def _ngrams(text: str) -> set[str]:
    if len(text) < NGRAM_SIZE:
        return set()
    return {text[index:index + NGRAM_SIZE] for index in range(len(text) - NGRAM_SIZE + 1)}


def _has_substantial_ngram_overlap(idea_text: str, idea_grams: set[str], source_grams: set[str]) -> bool:
    if len(idea_text) < NGRAM_MIN_IDEA_CHARS or not idea_grams or not source_grams:
        return False
    shared = len(idea_grams & source_grams)
    return shared >= NGRAM_MIN_SHARED and shared / len(idea_grams) >= NGRAM_MIN_COVERAGE


def _content_terms(values: Sequence[Any]) -> set[str]:
    """jieba 名词/专名类词元；惰性导入，缺库时仅禁用细节簇规则。"""
    try:
        import jieba.posseg as pseg
    except Exception:
        return set()
    terms: set[str] = set()
    for value in values:
        for word, flag in pseg.cut(str(value or "")):
            term = normalize_chinese_text(word)
            if (
                len(term) >= 2
                and term not in _DETAIL_STOPWORDS
                and (flag.startswith("n") or flag == "eng")
            ):
                terms.add(term)
    return terms


def _single_source_detail_clusters(
    idea_terms: set[str],
    source_terms: Sequence[set[str]],
) -> List[bool]:
    """只接受词面证据：同一词元出现在其他任一来源，就不再是单源专有细节。"""
    term_source_counts: Dict[str, int] = {}
    for terms in source_terms:
        for term in terms:
            term_source_counts[term] = term_source_counts.get(term, 0) + 1
    return [
        len({
            term for term in idea_terms & terms
            if term_source_counts[term] == 1
        }) >= DETAIL_CLUSTER_MIN_TERMS
        for terms in source_terms
    ]


def check_idea_originality(
    idea: Mapping[str, Any],
    sources: Sequence[Mapping[str, Any]],
) -> Tuple[bool, Dict[str, Any]]:
    """返回 ``(是否通过, 响应报告)``；无副作用，亦不修改 idea/sources。

    任一来源出现同书名、长连续重合、达到阈值的 ngram 重合或单源细节簇，即判定不通过。
    未通过项由调用方剔除；报告本身不含“绝对原创”之类无法由检索证明的结论。
    """
    normalized_title = normalize_chinese_text(idea.get("title"))
    title_is_checkable = (
        len(normalized_title) >= MIN_TITLE_CHARS and normalized_title not in _GENERIC_TITLES
    )
    normalized_fields = {
        field: normalize_chinese_text(idea.get(field))
        for field in TEXT_FIELDS
    }
    field_grams = {field: _ngrams(text) for field, text in normalized_fields.items()}
    detail_cluster_matches = [False] * len(sources)
    if len(sources) >= DETAIL_CLUSTER_MIN_SOURCES:
        idea_terms = _content_terms([idea.get(field) for field in TEXT_FIELDS])
        source_terms = [
            _content_terms([source.get("title"), source.get("snippet")])
            for source in sources
        ]
        detail_cluster_matches = _single_source_detail_clusters(idea_terms, source_terms)

    longest_match = 0
    rejected = False
    matched_source_ids: List[str] = []
    for source_index, source in enumerate(sources):
        source_id = str(source.get("id") or "")
        source_texts = (
            normalize_chinese_text(source.get("title")),
            normalize_chinese_text(source.get("snippet")),
        )
        title_matched = title_is_checkable and any(
            normalized_title in source_text for source_text in source_texts if source_text
        )
        source_longest = 0
        ngram_matched = False
        for source_text in source_texts:
            if not source_text:
                continue
            source_grams = _ngrams(source_text)
            for field in TEXT_FIELDS:
                idea_text = normalized_fields[field]
                source_longest = max(
                    source_longest,
                    _longest_common_substring(idea_text, source_text),
                )
                if _has_substantial_ngram_overlap(idea_text, field_grams[field], source_grams):
                    ngram_matched = True
        longest_match = max(longest_match, source_longest)
        if (
            title_matched
            or source_longest >= LONGEST_MATCH_LIMIT
            or ngram_matched
            or detail_cluster_matches[source_index]
        ):
            rejected = True
            if source_id:
                matched_source_ids.append(source_id)

    report = {
        "status": "checked",
        "checked_sources": len(sources),
        "longest_match": longest_match,
        "matched_source_ids": matched_source_ids,
    }
    return not rejected, report
