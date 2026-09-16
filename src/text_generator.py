"""标准采购文本生成。"""

from __future__ import annotations

import json
import re

from src.utils import format_number, to_decimal


PENDING_TEXT = "待补充"


def pending(value: object) -> str:
    text = str(value or "").strip()
    return text if text and text.lower() not in {"none", "nan", "nat"} else PENDING_TEXT


def split_accounts(value: object) -> list[str]:
    text = str(value or "").strip()
    if not text or text in {"个人账号", "详情见附件", "待补充"}:
        return []
    return [x.strip() for x in re.split(r"[；;，,\n]+", text) if x.strip()]


def _unit_price(currency: str, amount: object, suffix: object) -> str:
    number = to_decimal(amount)
    if number is None:
        return PENDING_TEXT
    suffix_text = str(suffix or "")
    if currency == "美元":
        return f"${format_number(number, 2, keep_trailing=True)}{suffix_text}"
    if currency == "人民币":
        return f"￥{format_number(number)}{suffix_text}"
    return PENDING_TEXT


def _total(currency: str, amount: object, exchange_rate: object) -> str:
    number = to_decimal(amount)
    if number is None:
        return PENDING_TEXT
    if currency == "人民币":
        return f"￥{format_number(number)}"
    if currency == "美元":
        rate = to_decimal(exchange_rate)
        if rate is None:
            return f"${format_number(number)}（人民币金额待补充）"
        rmb = number * rate
        # 至少两位，若第三位有值则保留三位。
        rmb3 = format_number(rmb, 3, keep_trailing=True)
        if rmb3.endswith("0"):
            rmb3 = format_number(rmb, 2, keep_trailing=True)
        return f"${format_number(number)}（≈￥{rmb3}）"
    return PENDING_TEXT


def _load_items(value: object) -> list[dict[str, object]]:
    try:
        parsed = json.loads(str(value or "[]"))
    except json.JSONDecodeError:
        return []
    return [dict(x) for x in parsed if isinstance(x, dict)] if isinstance(parsed, list) else []


def generate_procurement_text(data: dict[str, object]) -> str:
    header = (
        "1、【采购背景】\n"
        f"需求方：{pending(data.get('applicant'))}；部门：{pending(data.get('application_department'))}\n"
        f"用途：{pending(data.get('purpose'))}"
    )

    items = _load_items(data.get("subscription_items_json"))
    if not items:
        items = [{
            "item_name": data.get("item_name"),
            "quantity": data.get("quantity"),
            "unit": data.get("unit"),
            "duration": data.get("duration"),
            "currency": data.get("currency"),
            "unit_price_original": data.get("unit_price_original"),
            "total_price_original": data.get("total_price_original"),
            "unit_price_suffix": data.get("unit_price_suffix"),
            "purchase_link": data.get("purchase_link"),
        }]

    all_accounts = split_accounts(data.get("account"))
    cursor = 0
    blocks: list[str] = []
    for item in items:
        quantity = int(float(item.get("quantity") or 1))
        item_accounts = all_accounts[cursor:cursor + quantity]
        cursor += quantity
        account_text = "；".join(item_accounts) if item_accounts else PENDING_TEXT
        duration = str(item.get("duration") or "").strip()
        currency = str(item.get("currency") or data.get("currency") or "待补充")
        link = str(item.get("purchase_link") or data.get("purchase_link") or "").strip()

        lines = [
            "【采购方案】",
            f"产品：{pending(item.get('item_name'))}",
            f"数量：{quantity}{item.get('unit') or '个账号'}",
        ]
        # 积分充值等没有周期时，不强行显示“期限：待补充”。
        if duration:
            lines.append(f"期限：{duration}")
        lines.extend([
            f"账号：{account_text}",
            f"链接：{link or PENDING_TEXT}",
            f"单价：{_unit_price(currency, item.get('unit_price_original'), item.get('unit_price_suffix'))}",
            f"总价：{_total(currency, item.get('total_price_original'), data.get('exchange_rate'))}",
        ])
        blocks.append("\n".join(lines))

    return header + "\n\n" + "\n\n".join(blocks)
