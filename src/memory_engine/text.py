from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

CATEGORY_ALIASES = {
    "profile": "profile",
    "用户画像": "profile",
    "画像": "profile",
    "goal": "goal",
    "goals": "goal",
    "目标": "goal",
    "长期目标": "goal",
    "state": "state",
    "状态": "state",
    "当前状态": "state",
    "episodic": "episodic",
    "episode": "episodic",
    "事件": "episodic",
    "事件记忆": "episodic",
}


def canonical_category(value: str) -> str:
    key = value.strip().lower()
    if key not in CATEGORY_ALIASES:
        allowed = "profile, goal, state, episodic"
        raise ValueError(f"invalid category {value!r}; expected one of: {allowed}")
    return CATEGORY_ALIASES[key]


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value)
    return re.sub(r"\s+", " ", value).strip().casefold()


def content_terms(value: str) -> set[str]:
    """Return English words plus CJK unigrams/bigrams suitable for local matching."""
    normalized = normalize_text(value)
    terms = {term for term in re.findall(r"[a-z0-9_+#.-]{2,}", normalized)}
    for segment in re.findall(r"[\u3400-\u9fff]+", normalized):
        terms.update(segment)
        terms.update(segment[i : i + 2] for i in range(max(0, len(segment) - 1)))
    return terms


def jaccard_similarity(left: str, right: str) -> float:
    left_terms = content_terms(left)
    right_terms = content_terms(right)
    if not left_terms or not right_terms:
        return 0.0
    return len(left_terms & right_terms) / len(left_terms | right_terms)


_CLAIM_SYNONYMS = {
    "prefers": "prefer",
    "preferred": "prefer",
    "preference": "prefer",
    "preferences": "prefer",
    "favorite": "prefer",
    "favourite": "prefer",
    "like": "prefer",
    "likes": "prefer",
    "love": "prefer",
    "loves": "prefer",
    "goal": "goal",
    "goals": "goal",
    "objective": "goal",
    "objectives": "goal",
    "aim": "goal",
    "learn": "learn",
    "learning": "learn",
    "learned": "learn",
    "study": "learn",
    "studying": "learn",
    "studied": "learn",
    "use": "use",
    "uses": "use",
    "using": "use",
    "used": "use",
    "job": "career",
    "profession": "career",
    "brief": "concise",
    "short": "concise",
    "answer": "explanation",
    "answers": "explanation",
    "explanation": "explanation",
    "explanations": "explanation",
    "wording": "explanation",
    "example-driven": "example",
    "example-based": "example",
    "examples": "example",
}

_CLAIM_STOPWORDS = {
    "the",
    "a",
    "an",
    "i",
    "me",
    "my",
    "we",
    "our",
    "is",
    "am",
    "are",
    "was",
    "were",
    "be",
    "been",
    "to",
    "for",
    "in",
    "on",
    "of",
    "and",
    "or",
    "that",
    "this",
    "with",
    "as",
    "have",
    "has",
    "had",
    "really",
    "very",
    "just",
    "currently",
    "today",
    "about",
    "user",
    "users",
}

_CN_CLAIM_REPLACEMENTS = (
    ("更喜欢", " prefer "),
    ("喜欢", " prefer "),
    ("偏好", " prefer "),
    ("倾向于", " prefer "),
    ("长期目标", " goal "),
    ("目标", " goal "),
    ("正在学习", " learn "),
    ("学习", " learn "),
    ("正在使用", " use "),
    ("使用", " use "),
    ("简洁", " concise "),
    ("简短", " concise "),
    ("解释", " explanation "),
    ("回答", " explanation "),
)


def claim_terms(value: str) -> set[str]:
    """Canonical terms for same-fact matching across paraphrases.

    This is intentionally lightweight and local. It normalizes common preference,
    goal, learning and usage synonyms rather than relying on an embedding model.
    """
    normalized = normalize_text(value)
    for source, target in _CN_CLAIM_REPLACEMENTS:
        normalized = normalized.replace(source, target)
    terms: set[str] = set()
    for raw in re.findall(r"[a-z0-9_+#.-]{2,}", normalized):
        term = raw.strip(".-")
        if not term or term in _CLAIM_STOPWORDS:
            continue
        terms.add(_CLAIM_SYNONYMS.get(term, term))
    for segment in re.findall(r"[\u3400-\u9fff]+", normalized):
        terms.update(segment[i : i + 2] for i in range(max(0, len(segment) - 1)))
    return terms


def claim_similarity(left: str, right: str) -> float:
    left_terms = claim_terms(left)
    right_terms = claim_terms(right)
    if not left_terms or not right_terms:
        return 0.0
    return len(left_terms & right_terms) / len(left_terms | right_terms)


def infer_subject(
    *,
    category: str,
    assertion_type: str,
    content: str,
    tags: list[str],
    explicit_subject: str | None = None,
    project: str | None = None,
) -> str | None:
    subject = extract_subject(explicit_subject, tags, project)
    if subject:
        return subject

    normalized = normalize_text(content)
    topic_match = re.search(
        r"(?:learning|studying|学习|正在学习)\s*([a-z0-9_+#.-]{2,}|[\u3400-\u9fff]{2,12})",
        normalized,
    )
    topic = topic_match.group(1).strip(" .。,") if topic_match else None
    if assertion_type == "user_state" and topic:
        return f"learning:{topic}"[:160]
    if assertion_type == "user_plan":
        tags_text = " ".join(tags)
        for key in ("career", "research", "learning", "health", "project"):
            if key in tags_text or key in normalized:
                return f"goal:{key}"[:160]
        return "current-goal"
    if assertion_type == "user_preference":
        terms = sorted(term for term in claim_terms(content) if term != "prefer")
        if terms:
            return ("preference:" + "-".join(terms[:4]))[:160]
    if category == "profile":
        return "profile:background"
    return None


def clean_tags(tags: Iterable[str] | None, *, limit: int = 30) -> list[str]:
    if not tags:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for tag in tags:
        cleaned = re.sub(r"\s+", "-", str(tag).strip().lower()).strip("-#,")
        if not cleaned or cleaned in seen:
            continue
        seen.add(cleaned)
        result.append(cleaned[:64])
        if len(result) >= limit:
            break
    return result


def extract_subject(subject: str | None, tags: list[str], project: str | None = None) -> str | None:
    if subject and subject.strip():
        return subject.strip()[:160]
    if project and project.strip():
        return project.strip()[:160]
    for tag in tags:
        for prefix in ("subject:", "topic:", "project:", "learning:"):
            if tag.startswith(prefix) and tag[len(prefix) :].strip():
                return tag[len(prefix) :].strip()[:160]
    return None


def slugify(value: str) -> str:
    import hashlib

    ascii_slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if ascii_slug:
        return ascii_slug[:64]
    digest = hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]
    return f"item-{digest}"


def canonical_fragment(value: str) -> str:
    """Remove punctuation/whitespace for strict evidence containment checks."""
    return "".join(re.findall(r"[a-z0-9\u3400-\u9fff]+", normalize_text(value)))
