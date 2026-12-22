"""Workspace-neutral, reproducible demand assessment. Nothing here authorizes contact."""

import hashlib
import re
import unicodedata
from datetime import date, datetime, time, timedelta
from typing import Annotated, Any, Self
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)

from marketing_platform.security import BEIJING, local_time


def checked(value: str) -> str:
    if not value or "\x00" in value or any(0xD800 <= ord(c) <= 0xDFFF for c in value):
        raise ValueError("Invalid text")
    return value


type Term = Annotated[str, Field(max_length=60), AfterValidator(checked)]
type Terms = Annotated[list[Term], Field(max_length=40)]
type Percent = Annotated[StrictInt, Field(ge=0, le=100)]
type Size = Annotated[StrictInt, Field(ge=1, le=1_000_000_000)]
type SafeText = Annotated[str, Field(max_length=300), AfterValidator(checked)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class Fact(Input):
    text: Annotated[str, Field(max_length=250), AfterValidator(checked)]
    source: SafeText
    expires_on: date | None = None


class Product(Input):
    name: Term
    description: str = Field(default="", max_length=1000, pattern=r"^[^\x00]*$")
    terms: Terms = Field(min_length=1)
    facts: list[Fact] = Field(default_factory=list, max_length=12)
    industries: Terms = Field(default_factory=list)
    roles: Terms = Field(default_factory=list)
    regions: Terms = Field(default_factory=list)
    excluded: Terms = Field(default_factory=list)
    minimum: Size | None = None
    maximum: Size | None = None
    size_required: StrictBool = False
    size_unit: str = Field(
        default="", pattern=r"^(?:台|件|套|家|间|个门店|座|所|人|名|个账号|辆|箱|吨|只|个)?$"
    )
    weights: list[Percent] = Field(
        default_factory=lambda: [30, 25, 15, 10, 10, 10], min_length=6, max_length=6
    )
    thresholds: list[Percent] = Field(
        default_factory=lambda: [90, 75, 60, 40], min_length=4, max_length=4
    )

    @model_validator(mode="after")
    def coherent(self) -> Self:
        if self.minimum and self.maximum and self.minimum > self.maximum:
            raise ValueError("Invalid size interval")
        if (
            sum(self.weights) != 100
            or sorted(set(self.thresholds), reverse=True) != self.thresholds
        ):
            raise ValueError("Invalid scoring template")
        return self

    def available_facts(self, now: datetime) -> dict[str, str]:
        return {
            f"f{idx}": f.text
            for idx, f in enumerate(self.facts, 1)
            if f.expires_on is None or now.astimezone(BEIJING).date() <= f.expires_on
        }


CHANNELS = {
    "小红书": "xiaohongshu",
    "抖音": "douyin",
    "快手": "kuaishou",
    "AI 问答": "qa",
    "知乎": "zhihu",
    "网站表单": "website",
    "手动录入": "manual",
}


def canonical_channel(value: str) -> str:
    normalized = value.casefold().strip()
    aliases = {"xhs": "小红书", "ai问答": "AI 问答", "问答": "AI 问答", "ai 问答": "AI 问答"}
    aliases.update({key: name for name, key in CHANNELS.items()})
    return aliases.get(normalized, value)


def channel_key(value: str) -> str:
    if value in CHANNELS:
        return CHANNELS[value]
    if re.fullmatch(r"[a-zA-Z0-9_.:-]{1,96}", value):
        return value
    return "custom-" + hashlib.sha256(value.encode()).hexdigest()[:16]


class Signal(Input):
    channel: Term
    account: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.:-]{1,96}$")
    external_id: Annotated[str, Field(max_length=160), AfterValidator(checked)]
    revision: StrictInt = Field(default=1, ge=1, le=2147483647)
    text: Annotated[str, Field(max_length=3000), AfterValidator(checked)]
    author: SafeText | None = None
    customer: SafeText | None = None
    url: str | None = Field(default=None, max_length=1000)
    published_at: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None
    withdrawn: StrictBool = False
    industry: Term | None = None
    role: Term | None = None
    region: Term | None = None
    size: Size | None = None

    @field_validator("channel")
    @classmethod
    def canonical(cls, v: str) -> str:
        return canonical_channel(v)

    @field_validator("url")
    @classmethod
    def source_link(cls, v: str | None) -> str | None:
        if v is not None:
            link = urlsplit(checked(v))
            if (
                link.scheme not in ("https", "http")
                or not link.hostname
                or link.username is not None
                or any(c.isspace() for c in v)
            ):
                raise ValueError("Invalid source URL")
        return v

    @field_validator("published_at", "expires_at", mode="before")
    @classmethod
    def local_date(cls, value: Any, info: Any) -> Any:
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            day = date.fromisoformat(value)
            if info.field_name == "expires_at":
                if day == date.max:
                    raise ValueError("Invalid deadline")
                day += timedelta(days=1)
            return datetime.combine(day, time(), BEIJING)
        if value is not None and not isinstance(value, (str, datetime)):
            raise ValueError("Date or offset timestamp required")
        return value

    @field_validator("published_at", "expires_at")
    @classmethod
    def beijing(cls, value: datetime | None) -> datetime | None:
        try:
            return value.astimezone(BEIJING) if value else None
        except OverflowError as exc:
            raise ValueError("Invalid instant") from exc


def normalized(text: str) -> str:
    return unicodedata.normalize("NFKC", text).casefold()


def matches(terms: list[str], text: str) -> list[str]:
    value = normalized(text)
    return [term for term in terms if normalized(term) in value]


def extract_size(text: str, unit: str = "") -> int | None:
    # Only explicit quantities with a nearby unit. “多家” has no numeric evidence.
    units = re.escape(unit) if unit else "家|间|个门店|套|台|件|座|所|人|名|个账号|辆|箱|吨"
    value = normalized(text)
    found = list(
        re.finditer(
            r"(?<!\d,)(?<![\d.\-一二两三四五六七八九十百千万])([1-9]\d{0,8}|[一二两三四五六七八九]?十[一二三四五六七八九]?|[一二两三四五六七八九])\s*(?:"
            + units
            + ")",
            value,
        )
    )
    if len(found) != 1 or re.search(
        r"[\d一二两三四五六七八九十]\s*(?:至|到|~|-|—|–)\s*$",
        value[: found[0].start()],
    ):
        return None
    token = found[0].group(1).replace("两", "二")
    if token.isascii():
        return int(token)
    digits = "零一二三四五六七八九"
    if "十" in token:
        left, right = token.split("十")
        return 10 * (digits.index(left) if left else 1) + digits.index(right)
    return digits.index(token)


SELLING = re.compile(
    r"我们(?:专门)?(?:卖|是厂家|供应|提供|主营|研发)|我司(?:提供|主营|销售)|厂家直销|专业供应|欢迎(?:咨询|询价|选购)|私信下单|代理加盟"
)
GUIDE = re.compile(r"教程|教学分享|教你|攻略分享|免费模板|干货分享")
REFUSAL = re.compile(
    r"(?:不|无)(?:再)?需(?:要|求)?|不考虑|停止采购|取消采购|请勿推销|谢绝推销|没有采购计划"
)
INTENT = (
    ("quote", r"询价|报价|多少钱|价格多少|求价|预算多少|怎么收费|什么价"),
    ("demo", r"演示|试用|看样|体验一下"),
    ("sample", r"打样|样品|寄样"),
    ("compare", r"求推荐|推荐一下|选型|比较|对比|哪家好|有没有|想选|选购|怎么选"),
)
NEED = re.compile(r"需要|求购|需求|采购|想要|想买|正在找|计划购买|有意向|招标|求助")


def classify(text: str) -> tuple[str, str, str]:
    for pattern, role in ((REFUSAL, "negative"), (SELLING, "seller"), (GUIDE, "tutorial")):
        if hit := pattern.search(text):
            return role, "none", hit.group()
    for intent, pattern_text in INTENT:
        if hit := re.search(pattern_text, text):
            return "buyer", intent, hit.group()
    if hit := NEED.search(text):
        return "buyer", "none", hit.group()
    return "unknown", "none", ""


def evaluate(
    product: Product,
    signal: Signal,
    now: datetime,
    *,
    scoring: bool = True,
    autopool: bool = True,
    role_detection: bool = True,
    matching: bool = True,
    filters: bool = True,
    use_facts: bool = True,
    use_profile: bool = True,
    suggestion: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One rules version. A model cannot lift exclusions or authorize a CRM action."""
    if now.utcoffset() is None:
        raise ValueError("An aware clock is required")
    today = now.astimezone(BEIJING).date()
    raw = signal.text
    role, intent, quote = classify(raw) if role_detection else ("unknown", "none", "")
    terms = matches(product.terms, raw) if matching else []
    facts = product.available_facts(now) if use_facts else {}
    supporting = [key for key, text in facts.items() if matches(terms, text)]
    size = signal.size or extract_size(raw, product.size_unit)
    region = matches(product.regions, signal.region or raw)
    industry = matches(product.industries, signal.industry or raw) if use_profile else []
    buyer_role = matches(product.roles, signal.role or raw) if use_profile else []
    unknown = []
    if not buyer_role:
        unknown.append("决策角色")
    if not industry:
        unknown.append("行业")
    if not size:
        unknown.append("需求规模")
    if not signal.published_at:
        unknown.append("发布时间")
    if not supporting:
        unknown.append("产品事实")
    excluded = matches(product.excluded, raw)
    result: dict[str, Any] = {
        "rule": "demand-v1",
        "evaluated_at": local_time(now),
        "role": role,
        "intent": intent,
        "quote": quote,
        "terms": terms,
        "fact_ids": supporting,
        "size": size,
        "unknown": unknown,
        "score": None,
        "grade": None,
        "dimensions": [],
        "suggestion": suggestion,
    }

    def stop(status: str, reason: str) -> dict[str, Any]:
        return result | {"status": status, "reason": reason}

    if signal.withdrawn or (signal.expires_at and signal.expires_at <= now):
        return stop("expired", "来源已撤销" if signal.withdrawn else "已过截止时间")
    if role in ("seller", "tutorial", "negative"):
        return stop(
            "excluded",
            {"seller": "供给方信息", "tutorial": "教程或内容分享", "negative": "明确表示没有需求"}[
                role
            ],
        )
    if not role_detection or not matching:
        return stop("pending", "等待开启买卖方判定和产品匹配")
    if not filters and (
        product.excluded
        or product.regions
        or product.minimum
        or product.maximum
        or product.size_required
    ):
        return stop("pending", "产品有筛选条件，请开启条件筛选后重新分析")
    if not use_profile and (
        product.industries
        or product.roles
        or product.regions
        or product.excluded
        or product.minimum
        or product.maximum
        or product.size_required
    ):
        return stop("pending", "目标客户画像已关闭，请开启后重新分析")
    if excluded:
        return stop("excluded", "命中排除词 " + "、".join(excluded))
    if not terms:
        return stop("excluded", "原文未匹配产品关键词")
    if product.regions and not region:
        if signal.region:
            return stop("excluded", "不在服务地区")
        return stop("missing", "请确认客户所在地区")
    if size and (
        (product.minimum and size < product.minimum) or (product.maximum and size > product.maximum)
    ):
        return stop("excluded", "需求规模超出产品范围")
    if product.size_required and not size:
        return stop("missing", "请确认具体需求规模")
    if role != "buyer":
        return stop("pending", "买方身份待核实")
    if signal.published_at and signal.published_at > now:
        return stop("pending", "发布时间在未来，请核对")
    if scoring:
        age = (
            (today - signal.published_at.astimezone(BEIJING).date()).days
            if signal.published_at
            else None
        )
        quality = bool(supporting)
        profile = len([hit for hit in (industry, buyer_role) if hit])
        criteria = [
            ("产品匹配", 1 if quality else 0.5, "、".join(terms)),
            (
                "购买意向",
                0.6 if intent == "compare" else 0 if intent == "none" else 1,
                quote or "意向未明确",
            ),
            ("目标画像", profile / 2, "、".join(industry + buyer_role) or "无画像证据"),
            ("需求规模", 1 if size else 0, str(size) if size else "规模未知"),
            (
                "信息时效",
                0 if age is None or age > 30 else 1 if age <= 7 else 0.5,
                f"{age} 天前" if age is not None else "未标明日期",
            ),
            (
                "证据质量",
                1 if quality else 0.5,
                "原文和事实 " + "、".join(supporting) if quality else "仅有原文",
            ),
        ]
        parts: list[dict[str, Any]] = [
            {
                "title": label,
                "points": int(weight * ratio + 0.5),
                "max": weight,
                "evidence": evidence,
            }
            for (label, ratio, evidence), weight in zip(criteria, product.weights, strict=True)
        ]
        score = sum(int(item["points"]) for item in parts)
        grade = next(
            (
                label
                for label, minimum in zip("SABC", product.thresholds, strict=True)
                if score >= minimum
            ),
            "D",
        )
        result.update(dimensions=parts, score=score, grade=grade)
    if not autopool or not scoring:
        return stop("pending", "等待人工复核" if scoring else "评分已关闭，可人工复核")
    if not supporting or (suggestion and suggestion.get("role") in ("seller", "tutorial")):
        return stop("pending", "请核实产品事实或买方身份")
    return stop(
        "valid" if result["grade"] in ("S", "A", "B") else "pending",
        "产品和需求均有依据" if result["grade"] in ("S", "A", "B") else "优先级较低，等待复核",
    )
