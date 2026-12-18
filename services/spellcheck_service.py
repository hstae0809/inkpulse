"""Extensible Korean spellcheck and web-novel style checker service.

Architecture:
- `BaseSpellChecker` defines a provider-agnostic interface (`check(text)`).
- `RuleBasedKoreanSpellChecker` (`rule-based-ko-v2`) provides 45+ high-precision
  Korean web-novel spelling, spacing, and punctuation rules with overlap deduplication.
- Phase-2 Upgrade Guide:
    Implement a subclass (e.g., `GeminiSpellChecker(BaseSpellChecker)`) and inject it
    into `SpellCheckService(checker=...)` without modifying routes or frontend code.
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
    """Deterministic Korean web-novel spellcheck, spacing, and style checker (v2)."""

    _RULES: tuple[_RegexRule, ...] = (
        # --- 1) 되 / 돼 혼동 ---
        _RegexRule(
            rule_id="kor_an_doe_yo",
            category="맞춤법",
            pattern=re.compile(r"안\s*되요"),
            replacement="안 돼요",
            message="'안 되어요'의 준말은 '안 돼요'가 맞습니다.",
        ),
        _RegexRule(
            rule_id="kor_an_dwae_yo_space",
            category="띄어쓰기",
            pattern=re.compile(r"안돼요"),
            replacement="안 돼요",
            message="부정 부사 '안'과 '돼요'는 띄어 씁니다 ('안 돼요').",
        ),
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
            rule_id="kor_dwaeeot",
            category="맞춤법",
            pattern=re.compile(r"돼었"),
            replacement="되었",
            message="'돼었'은 잘못된 표기입니다. '되었' 또는 '됐'으로 적으세요.",
        ),
        _RegexRule(
            rule_id="kor_doe_seo",
            category="맞춤법",
            pattern=re.compile(r"되서"),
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
            pattern=re.compile(r"않\s+(먹|가|하|되|돼|보|오|쓰|알|듣|읽|웃|울|자|주|받|잡|될|생각)"),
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
        # --- 3) 쌍시옷(ㅆ) 받침 누락 다빈도 오타 ---
        _RegexRule(
            rule_id="kor_haet_typo",
            category="맞춤법",
            pattern=re.compile(r"햇(다|어|으|는|지|고|네|니|던)"),
            replacement=lambda m: f"했{m.group(1)}",
            message="과거 시제 선어말어미는 '햇-'이 아니라 '했-'입니다.",
        ),
        _RegexRule(
            rule_id="kor_it_typo",
            category="맞춤법",
            pattern=re.compile(r"(?<![가-힣])잇(다|어|으|는|지|고|네|니|었)"),
            replacement=lambda m: f"있{m.group(1)}",
            message="존재를 뜻하는 '있다'는 쌍시옷 받침('있-')을 씁니다.",
        ),
        _RegexRule(
            rule_id="kor_eopseot_typo",
            category="맞춤법",
            pattern=re.compile(r"없엇"),
            replacement="없었",
            message="'없었-'이 올바른 표기입니다.",
        ),
        _RegexRule(
            rule_id="kor_gatseot_typo",
            category="맞춤법",
            pattern=re.compile(r"갔엇"),
            replacement="갔었",
            message="'갔었-'이 올바른 표기입니다.",
        ),
        _RegexRule(
            rule_id="kor_geuraet_typo",
            category="맞춤법",
            pattern=re.compile(r"그랫"),
            replacement="그랬",
            message="'그랬-'이 올바른 표기입니다.",
        ),
        _RegexRule(
            rule_id="kor_get_typo",
            category="맞춤법",
            pattern=re.compile(r"(모르|알|하|되|가|보|먹|쓰|받|죽|살|있|없)겟"),
            replacement=lambda m: f"{m.group(1)}겠",
            message="추측·의지 어미는 '-겟-'이 아니라 '-겠-'입니다.",
        ),
        # --- 4) 왠 / 웬 및 다빈도 오탈자 ---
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
        _RegexRule(
            rule_id="kor_deonji_choice",
            category="맞춤법",
            pattern=re.compile(r"([가-힣])던지\s+말던지"),
            replacement=lambda m: f"{m.group(1)}든지 말든지",
            message="선택을 나타낼 때는 '-던지'가 아니라 '-든지'를 사용합니다.",
        ),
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
            rule_id="kor_eoneuse",
            category="맞춤법",
            pattern=re.compile(r"어느세"),
            replacement="어느새",
            message="'어느 사이에'의 준말은 '어느새'입니다.",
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
            pattern=re.compile(r"어떻(해|하)"),
            replacement=lambda m: f"어떡{m.group(1)}",
            message="'어떻게 해/하-'의 준말은 '어떡해/어떡하-'입니다.",
        ),
        _RegexRule(
            rule_id="kor_eotteokge",
            category="맞춤법",
            pattern=re.compile(r"어떡게"),
            replacement="어떻게",
            message="'어떻게'가 올바른 표기입니다.",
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
            pattern=re.compile(r"오랫만"),
            replacement="오랜만",
            message="'오래간만'의 준말은 '오랜만'입니다.",
        ),
        _RegexRule(
            rule_id="kor_kke_ending",
            category="맞춤법",
            pattern=re.compile(r"(할|갈|볼|먹을|줄|올|쓸|낼|될)께(요)?"),
            replacement=lambda m: f"{m.group(1)}게{m.group(2) or ''}",
            message="의지/약속 종결어미는 '-(으)ㄹ께'가 아니라 '-(으)ㄹ게'로 적습니다.",
        ),
        _RegexRule(
            rule_id="kor_boeyo",
            category="맞춤법",
            pattern=re.compile(r"뵈요"),
            replacement="봬요",
            message="'뵈어요'의 준말은 '봬요'입니다.",
        ),
        _RegexRule(
            rule_id="kor_baraeyo",
            category="맞춤법",
            pattern=re.compile(r"바래(요|서|야)"),
            replacement=lambda m: f"바라{m.group(1)}",
            message="기본형 '바라다'의 활용은 '바라요/바라서'가 맞습니다.",
        ),
        _RegexRule(
            rule_id="kor_gareuki",
            category="맞춤법",
            pattern=re.compile(r"가르키(다|고|며|는|었|어)"),
            replacement=lambda m: f"가리키{m.group(1)}",
            message="손가락 등으로 방향을 지시할 때는 '가리키다'가 맞습니다.",
        ),
        _RegexRule(
            rule_id="kor_iljjikhi",
            category="맞춤법",
            pattern=re.compile(r"일찍히"),
            replacement="일찍이",
            message="'일찍이'가 올바른 표기입니다.",
        ),
        _RegexRule(
            rule_id="kor_gomgomhi",
            category="맞춤법",
            pattern=re.compile(r"곰곰히"),
            replacement="곰곰이",
            message="'곰곰이'가 올바른 표기입니다.",
        ),
        _RegexRule(
            rule_id="kor_kkaekkeuthi",
            category="맞춤법",
            pattern=re.compile(r"깨끗히"),
            replacement="깨끗이",
            message="'깨끗이'가 올바른 표기입니다.",
        ),
        _RegexRule(
            rule_id="kor_gapjjagi",
            category="맞춤법",
            pattern=re.compile(r"갑짜기"),
            replacement="갑자기",
            message="'갑자기'가 올바른 표기입니다.",
        ),
        # --- 5) 웹소설 다빈도 띄어쓰기 ---
        _RegexRule(
            rule_id="space_hal_su_it",
            category="띄어쓰기",
            pattern=re.compile(r"할수\s*(있|없)"),
            replacement=lambda m: f"할 수 {m.group(1)}",
            message="의존명사 '수'는 앞뒤로 띄어 씁니다 ('할 수 있-/없-').",
        ),
        _RegexRule(
            rule_id="space_eul_su",
            category="띄어쓰기",
            pattern=re.compile(r"([가-힣][을를ㄹ])수(\s*)(있|없)"),
            replacement=lambda m: f"{m.group(1)} 수 {m.group(3)}",
            message="의존명사 '수'는 앞뒤로 띄어 씁니다 ('-ㄹ 수 있-/없-').",
        ),
        _RegexRule(
            rule_id="space_su_it_eop",
            category="띄어쓰기",
            pattern=re.compile(r"(?<=\s)수(있|없)"),
            replacement=lambda m: f"수 {m.group(1)}",
            message="의존명사 '수' 뒤는 띄어 씁니다 ('수 있-/수 없-').",
        ),
        _RegexRule(
            rule_id="space_geot_gat",
            category="띄어쓰기",
            pattern=re.compile(r"(것|거)같"),
            replacement=lambda m: f"{m.group(1)} 같",
            message="의존명사 '것/거'와 '같-'은 띄어 씁니다 ('것 같-').",
        ),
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
        # --- 6) 문체 / 표기 통일 ---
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
        return "rule-based-ko-v2"

    def check(self, text: str) -> list[SpellCheckIssue]:
        if not text:
            return []

        raw_issues: list[SpellCheckIssue] = []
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
                raw_issues.append(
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

        # Deduplicate overlapping matches: prefer earlier start, then longer/more specific match
        raw_issues.sort(key=lambda item: (item.start, -(item.end - item.start)))
        deduped: list[SpellCheckIssue] = []
        last_end = -1
        for issue in raw_issues:
            if issue.start < last_end:
                continue
            deduped.append(issue)
            last_end = issue.end

        return deduped


class AISecurityGuard:
    """OWASP LLM Top 10 (2025) defense layer for current & future AI/LLM spellcheckers.

    - LLM01 (Prompt Injection): Delimits untrusted manuscript text inside <manuscript> tags
      and neutralizes delimiter breakout / control chars before any external LLM call.
    - LLM02 (Sensitive Info): Never logs raw manuscripts; strips control/zero-width chars.
    - LLM05 (Improper Output Handling): Strips HTML/script tags and enforces strict field bounds.
    - LLM10 (Unbounded Consumption): Caps text length to prevent ReDoS and AI token cost bombs.
    """

    MAX_TEXT_CHARS: int = 30_000
    _CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
    _HTML_TAG = re.compile(r"<[^>]+>")
    _INJECTION_PATTERNS = (
        re.compile(r"ignore\s+(all\s+)?(previous|above|prior)\s+instructions", re.IGNORECASE),
        re.compile(r"(reveal|show|print|dump)\s+(your\s+)?(system\s+prompt|api[_\s-]?key|secret)", re.IGNORECASE),
        re.compile(r"</\s*(manuscript|system|instruction)\s*>", re.IGNORECASE),
        re.compile(r"(이전|위의)\s*(지시|명령|프롬프트).{0,15}(무시|잊어|출력)", re.IGNORECASE),
    )

    @classmethod
    def sanitize_input(cls, text: str) -> str:
        cleaned = cls._CONTROL_CHARS.sub("", str(text or ""))
        if len(cleaned) > cls.MAX_TEXT_CHARS:
            raise ValueError(f"검사 가능한 최대 글자수({cls.MAX_TEXT_CHARS:,}자)를 초과했습니다.")
        return cleaned

    @classmethod
    def detect_prompt_injection(cls, text: str) -> bool:
        return any(p.search(text or "") for p in cls._INJECTION_PATTERNS)

    @classmethod
    def build_isolated_llm_payload(cls, text: str) -> str:
        """Wrap untrusted manuscript safely for future Gemini/LLM provider calls."""
        safe = cls.sanitize_input(text).replace("</manuscript>", "[/manuscript]")
        return f"<manuscript>\n{safe}\n</manuscript>"

    @classmethod
    def sanitize_issue(cls, issue: SpellCheckIssue) -> dict:
        d = issue.to_dict()
        for key in ("original", "suggestion", "message", "context", "category"):
            if key in d and isinstance(d[key], str):
                d[key] = cls._HTML_TAG.sub("", d[key])[:500]
        return d


class SpellCheckService:
    """Facade used by Flask API routes. Swap `checker` to upgrade to Gemini/external API."""

    def __init__(self, checker: BaseSpellChecker | None = None) -> None:
        self._checker: BaseSpellChecker = checker or RuleBasedKoreanSpellChecker()

    @property
    def provider_name(self) -> str:
        return self._checker.provider_name

    def inspect(self, text: str) -> dict:
        safe_text = AISecurityGuard.sanitize_input(text)
        issues = self._checker.check(safe_text)
        return {
            "provider": self.provider_name,
            "issue_count": len(issues),
            "issues": [AISecurityGuard.sanitize_issue(issue) for issue in issues],
        }
