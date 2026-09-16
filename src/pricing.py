"""常用产品固定价格匹配。

价格不写死在页面里，最终以 SQLite 的 price_rules 表为准；
这里仅负责识别别名和查价格。
"""

from __future__ import annotations

from dataclasses import dataclass
import re

from src.database import fetch_price_rules
from src.utils import to_float


@dataclass
class PriceMatch:
    product_name: str
    package_name: str
    months: int
    currency: str
    price: float
    purchase_link: str


def _norm(value: object) -> str:
    text = str(value or "").lower()
    text = text.replace("×", "x").replace("*", "x").replace("倍", "x")
    return re.sub(r"[\s_\-]+", "", text)


def identify_product_package(value: object, budget: object = None, months: int = 1) -> tuple[str, str] | None:
    """识别常用产品和套餐。

    重要：Cursor Pro / Claude Pro 不能因为含有 Pro 被误识别为 ChatGPT。
    """
    raw = str(value or "").strip()
    norm = _norm(raw)

    if "cursor" in norm:
        if "pro" in norm:
            return "Cursor", "Pro"
        return "Cursor", ""

    if "claude" in norm:
        if "pro" in norm:
            return "Claude", "Pro"
        return "Claude", ""

    if "runninghub" in norm:
        return "runninghub", ""

    # ChatGPT 必须包含 chatgpt/gpt/openai，或字段本身是纯套餐别名。
    has_gpt = any(token in norm for token in ["chatgpt", "openai", "gpt"])
    bare = norm in {"plus", "plus会员", "pro", "pro会员", "pro5x", "pro20x", "5xpro", "20xpro"}
    if has_gpt or bare:
        if any(token in norm for token in ["pro20x", "20xpro", "pro20", "20x"]):
            return "ChatGPT", "Pro 20x"
        if any(token in norm for token in ["pro5x", "5xpro", "pro5", "5x"]):
            return "ChatGPT", "Pro 5x"
        if "plus" in norm:
            return "ChatGPT", "Plus"
        if "pro" in norm:
            return "ChatGPT", "Pro 5x"

        # 只有 ChatGPT/GPT 时，可用预算靠近固定价辅助判断。
        if norm in {"chatgpt", "gpt", "openai"}:
            budget_value = to_float(budget)
            if budget_value is not None:
                rules = fetch_price_rules()
                rules = rules[
                    (rules["product_name"].str.lower() == "chatgpt")
                    & (rules["months"] == int(months or 1))
                ]
                if not rules.empty:
                    idx = (rules["price"] - budget_value).abs().idxmin()
                    return "ChatGPT", str(rules.loc[idx, "package_name"])

    return None


def find_fixed_price(product: str, package: str, months: int = 1) -> PriceMatch | None:
    rules = fetch_price_rules()
    if rules.empty:
        return None

    target_product = str(product or "").strip().lower()
    target_package = str(package or "").strip().lower()
    subset = rules[
        (rules["product_name"].astype(str).str.lower() == target_product)
        & (rules["package_name"].astype(str).str.lower() == target_package)
        & (rules["months"].astype(int) == int(months or 1))
    ]
    if subset.empty:
        return None
    row = subset.iloc[0]
    return PriceMatch(
        product_name=str(row["product_name"]),
        package_name=str(row["package_name"]),
        months=int(row["months"]),
        currency=str(row["currency"]),
        price=float(row["price"]),
        purchase_link=str(row["purchase_link"] or ""),
    )
