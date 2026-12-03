"""Extensible Korean spellcheck and web-novel style checker service.

Architecture:
- `BaseSpellChecker` defines a clean provider-agnostic interface (`check(text)`).
- `RuleBasedKoreanSpellChecker` is the Phase-1 local deterministic checker (zero external
  dependencies, no fragile scraping libraries).
- Phase-2 Upgrade Guide:
    Implement a subclass (e.g., `GeminiSpellChecker(BaseSpellChecker)` or
    `ExternalSpellAPIChecker(BaseSpellChecker)`) and pass it to `SpellCheckService(checker=...)`
    or select it via an environment variable (`SPELLCHECK_PROVIDER=gemini`).
    No route or frontend changes are required because the output schema is identical.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from typing import Callable


@dataclass(frozen=True)
class SpellCheckIssue:
    """Single spellcheck or style suggestion returned to the editor."""

    rule_id: str
    category: str  # "맞춤법" | "띄어쓰기" | "문체/표기"
    original: str
    suggestion: str
    message: str
    start: int
    end: int
    line: int
    column: int
    context: str

    def to_dict(self) -> dict:
        return asdict(self)


class BaseSpellChecker(ABC):
    """Abstract interface for Korean spellcheck/style providers."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable identifier of the active spellcheck backend."""

    @abstractmethod
    def check(self, text: str) -> list[SpellCheckIssue]:
        """Inspect `text` and return a sorted list of `SpellCheckIssue` items."""


@dataclass(frozen=True)
class _RegexRule:
    rule_id: str
    category: str
    pattern: re.Pattern[str]
    replacement: str | Callable[[re.Match[str]], str]
    message: str


def _line_col_and_context(text: str, start: int, end: int, radius: int = 16) -> tuple[int, int, str]:
    line = text.count("\n", 0, start) + 1
    last_nl = text.rfind("\n", 0, start)
    column = start - last_nl
    ctx_start = max(0, start - radius)
    ctx_end = min(len(text), end + radius)
    snippet = text[ctx_start:ctx_end].replace("\n", " ")
    if ctx_start > 0:
        snippet = "…" + snippet
    if ctx_end < len(text):
        snippet = snippet + "…"
    return line, column, snippet


class RuleBasedKoreanSpellChecker(BaseSpellChecker):
    """Phase-1 deterministic Korean spellcheck & web-novel style checker."""

    _RULES: tuple[_RegexRule, ...] = (
        # --- 1) 되 / 돼 혼동 ---
        _RegexRule(
            rule_id="kor_doe_yo",
            category="맞춤법",
            pattern=re.compile(r"되요"),
            replacement="돼요",
            message="'되어요'의 준말은 '돼요'가 맞습니다.",
        ),
        _RegexRule(
            rule_id="kor_doet",
            category="맞춤법",
            pattern=re.compile(r"됬"),
            replacement="됐",
            message="'되었'의 준말은 '됐'입니다 ('됬'은 없는 표기입니다).",
        ),
        _RegexRule(
            rule_id="kor_doe_seo",
            category="맞춤법",
            pattern=re.compile(r"(?<![가-힣])되서|(?<=[가-힣])되서"),
            replacement="돼서",
            message="'되어서'의 준말은 '돼서'입니다.",
        ),
        _RegexRule(
            rule_id="kor_doe_ya",
            category="맞춤법",
            pattern=re.compile(r"되야"),
            replacement="돼야",
            message="'되어야'의 준말은 '돼야'입니다.",
        ),
        _RegexRule(
            rule_id="kor_an_doe_end",
            category="맞춤법",
            pattern=re.compile(r"안\s*되(?=[.!?\"'\s]|$)"),
            replacement="안 돼",
            message="문장 끝이나 종결에서는 '되어'의 준말인 '안 돼'를 사용합니다.",
        ),
        _RegexRule(
            rule_id="kor_dwae_neun",
            category="맞춤법",
            pattern=re.compile(r"돼(는|고|면|니|지)"),
            replacement=lambda m: f"되{m.group(1)}",
            message="어간 '되-' 뒤에 자음 어미가 올 때는 '되는/되고/되면'처럼 '되'를 씁니다.",
        ),
        # --- 2) 안 / 않 혼동 ---
        _RegexRule(
            rule_id="kor_anh_before_verb",
            category="맞춤법",
            pattern=re.compile(r"않\s+(먹|가|하|되|보|오|쓰|알|듣|읽|웃|울|자|주|받|잡)"),
            replacement=lambda m: f"안 {m.group(1)}",
            message="용언 앞에서 부정을 나타낼 때는 부사 '안'('아니'의 준말)을 씁니다.",
        ),
        _RegexRule(
            rule_id="kor_ji_an",
            category="맞춤법",
            pattern=re.compile(r"지\s+안(아|았|으|고|는|다|네|니)"),
            replacement=lambda m: f"지 않{m.group(1)}",
            message="'-지 아니하다'의 준말은 '-지 않다'입니다.",
        ),
        # --- 3) 왠 / 웬 혼동 ---
        _RegexRule(
            rule_id="kor_wenji",
            category="맞춤법",
            pattern=re.compile(r"웬지"),
            replacement="왠지",
            message="'왜인지'의 준말은 '왠지'입니다.",
        ),
        _RegexRule(
            rule_id="kor_waenil",
            category="맞춤법",
            pattern=re.compile(r"왠\s*일"),
            replacement="웬일",
            message="'어찌 된 일'이라는 뜻은 '웬일'이 맞습니다.",
        ),
        _RegexRule(
            rule_id="kor_waenman",
            category="맞춤법",
            pattern=re.compile(r"왠만"),
            replacement="웬만",
            message="'어지간하다'의 뜻은 '웬만하다'가 맞습니다.",
        ),
        # --- 4) -던지 / -든지 혼동 ---
        _RegexRule(
            rule_id="kor_deonji_choice",
            category="맞춤법",
            pattern=re.compile(r"([가-힣])던지\s+말던지"),
            replacement=lambda m: f"{m.group(1)}든지 말든지",
            message="선택을 나타낼 때는 '-던지'가 아니라 '-든지'를 사용합니다.",
        ),
        # --- 5) 연재글 다빈도 오탈자 ---
        _RegexRule(
            rule_id="kor_myeochil",
            category="맞춤법",
            pattern=re.compile(r"몇일"),
            replacement="며칠",
            message="날짜나 기간을 뜻할 때는 항상 '며칠'로 적습니다.",
        ),
        _RegexRule(
            rule_id="kor_geumsae",
            category="맞춤법",
            pattern=re.compile(r"금새"),
            replacement="금세",
            message="'금시에'의 준말은 '금세'입니다.",
        ),
        _RegexRule(
            rule_id="kor_eouieop",
            category="맞춤법",
            pattern=re.compile(r"어의없"),
            replacement="어이없",
            message="'어이없다'가 표준어입니다.",
        ),
        _RegexRule(
            rule_id="kor_seollei",
            category="맞춤법",
            pattern=re.compile(r"설레이(는|고|며|었|어|다)"),
            replacement=lambda m: f"설레{m.group(1)}",
            message="기본형은 '설레다'입니다 ('설레는/설레고').",
        ),
        _RegexRule(
            rule_id="kor_eotteohhae",
            category="맞춤법",
            pattern=re.compile(r"어떻해"),
            replacement="어떡해",
            message="'어떻게 해'의 준말은 '어떡해'입니다.",
        ),
        _RegexRule(
            rule_id="kor_yeokhwal",
            category="맞춤법",
            pattern=re.compile(r"역활"),
            replacement="역할",
            message="'역할'이 올바른 표기입니다.",
        ),
        _RegexRule(
            rule_id="kor_oraetmane",
            category="맞춤법",
            pattern=re.compile(r"오랫만에"),
            replacement="오랜만에",
            message="'오래간만에'의 준말은 '오랜만에'입니다.",
        ),
        _RegexRule(
            rule_id="kor_kke_ending",
            category="맞춤법",
            pattern=re.compile(r"(할|갈|볼|먹을|줄|올|쓸|낼)께(요)?"),
            replacement=lambda m: f"{m.group(1)}게{m.group(2) or ''}",
            message="의지/약속 종결어미는 '-(으)ㄹ께'가 아니라 '-(으)ㄹ게'로 적습니다.",
        ),
        # --- 6) 띄어쓰기 / 문체 / 표기 통일 ---
        _RegexRule(
            rule_id="space_double",
            category="띄어쓰기",
            pattern=re.compile(r"(?<=\S)[ \t]{2,}(?=\S)"),
            replacement=" ",
            message="불필요한 중복 공백이 있습니다.",
        ),
        _RegexRule(
            rule_id="space_before_punct",
            category="띄어쓰기",
            pattern=re.compile(r"[ \t]+([,.!?])"),
            replacement=lambda m: m.group(1),
            message="문장부호 앞의 불필요한 공백을 제거하세요.",
        ),
        _RegexRule(
            rule_id="style_ellipsis_dots",
            category="문체/표기",
            pattern=re.compile(r"(?<!\.)\.\.(?!\.)|\.{4,}|(?<!…)…(?!…)"),
            replacement="...",
            message="말줄임표 표기를 '...'으로 통일하는 것을 권장합니다.",
        ),
    )

    @property
    def provider_name(self) -> str:
        return "rule-based-ko-v1"

    def check(self, text: str) -> list[SpellCheckIssue]:
        if not text:
            return []

        issues: list[SpellCheckIssue] = []
        for rule in self._RULES:
            for match in rule.pattern.finditer(text):
                original = match.group(0)
                suggestion = (
                    rule.replacement(match)
                    if callable(rule.replacement)
                    else rule.replacement
                )
                if original == suggestion:
                    continue
                start, end = match.span()
                line, col, context = _line_col_and_context(text, start, end)
                issues.append(
                    SpellCheckIssue(
                        rule_id=rule.rule_id,
                        category=rule.category,
                        original=original,
                        suggestion=suggestion,
                        message=rule.message,
                        start=start,
                        end=end,
                        line=line,
                        column=col,
                        context=context,
                    )
                )

        issues.sort(key=lambda item: (item.start, item.end))
        return issues


class SpellCheckService:
    """Facade used by Flask API routes. Swap `checker` to upgrade to Gemini/external API."""

    def __init__(self, checker: BaseSpellChecker | None = None) -> None:
        self._checker: BaseSpellChecker = checker or RuleBasedKoreanSpellChecker()

    @property
    def provider_name(self) -> str:
        return self._checker.provider_name

    def inspect(self, text: str) -> dict:
        issues = self._checker.check(text)
        return {
            "provider": self.provider_name,
            "issue_count": len(issues),
            "issues": [issue.to_dict() for issue in issues],
        }
