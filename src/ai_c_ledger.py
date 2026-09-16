"""AI台账C端逐人拆分规则。

V2.3：只要用户在 OA 页面确认“保存台账并创建任务”，就登记 AI台账C端。
- 多人：仍按使用人逐人拆分；
- 单人：生成 1 条；
- OA 未提供模型使用人表时：使用 OA 主字段生成 1 条兜底记录。
"""

from __future__ import annotations

import calendar
from datetime import date
import json
import re

from src.constants import AI_C_COLUMNS
from src.utils import parse_date, to_float


COMPANY_MAP = {
    "深圳迭代如风": "深圳迭代如风网络科技有限公司",
}


def _add_months(start: date, months: int) -> date:
    index = start.month - 1 + months
    year = start.year + index // 12
    month = index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _split_name_group(value: str) -> tuple[str, str]:
    parts = re.split(r"[-—–－]", str(value or ""), maxsplit=1)
    return (parts[0].strip(), parts[1].strip() if len(parts) > 1 else "")


def _department_group(full: str) -> tuple[str, str, str]:
    segments = [x.strip() for x in re.split(r"[-—–/\\>|｜]+", str(full or "")) if x.strip()]
    if not segments:
        return "", "", ""
    company_path = segments[0]
    studio_indexes = [i for i, x in enumerate(segments) if "工作室" in x]
    department_indexes = [i for i, x in enumerate(segments) if x.endswith("部")]
    center_indexes = [i for i, x in enumerate(segments) if x.endswith("中心")]
    if studio_indexes:
        target = studio_indexes[-1]
    elif department_indexes:
        target = department_indexes[-1]
    elif center_indexes:
        target = center_indexes[-1]
    else:
        target = min(1, len(segments) - 1)
    dept_parts = segments[:target + 1]
    # 用户确认格式：公司-产品中心工作室；申请组单独放“端游/手游/小游戏”等。
    application_department = dept_parts[0] if len(dept_parts) == 1 else dept_parts[0] + "-" + "".join(dept_parts[1:])
    fallback_group = segments[target + 1] if target + 1 < len(segments) else ""
    return company_path, application_department, fallback_group


def _software_package(item_name: str) -> tuple[str, str]:
    lowered = item_name.lower()
    if lowered.startswith("chatgpt"):
        if "plus" in lowered:
            return "ChatGPT", "plus"
        if "pro" in lowered:
            return "ChatGPT", "pro"
        return "ChatGPT", ""
    if lowered.startswith("cursor"):
        return "Cursor", "pro" if "pro" in lowered else ""
    if lowered.startswith("claude"):
        return "Claude", "pro" if "pro" in lowered else ""
    pieces = item_name.split(" ", 1)
    return pieces[0], pieces[1] if len(pieces) > 1 else ""


def build_purchase_detail(
    item_name: object,
    duration: object,
    start_text: object,
    quantity: object = 1,
) -> str:
    """生成采购台账“物品名称”和 AI C“采购详情”的固定模板。"""
    raw_item = str(item_name or "").strip() or "待补充产品"
    product = raw_item if "会员" in raw_item else f"{raw_item}会员"
    try:
        qty = max(1, int(float(quantity or 1)))
    except (TypeError, ValueError):
        qty = 1
    first_line = f"产品：{product} {qty}个账号"

    duration_text = str(duration or "").strip()
    if not duration_text:
        return first_line

    start = parse_date(start_text)
    months_match = re.search(r"(\d+)\s*(?:个月|月)", duration_text)
    if start and months_match:
        end = _add_months(start, int(months_match.group(1)))
        return (
            f"{first_line}\n"
            f"期限：{duration_text}（{start.year}-{start.month}-{start.day}至{end.year}-{end.month}-{end.day}）"
        )
    return f"{first_line}\n期限：{duration_text}"


def build_ledger_item_detail(parsed: dict[str, object]) -> str:
    """采购台账“物品名称”固定格式；多方案时按方案逐段展示。"""
    try:
        items = json.loads(str(parsed.get("subscription_items_json") or "[]"))
    except json.JSONDecodeError:
        items = []
    start_date = str(
        parsed.get("subscription_start_date")
        or parsed.get("latest_completion_date")
        or ""
    )
    if isinstance(items, list) and items:
        details: list[str] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("item_name") or "").strip()
            if not name:
                continue
            details.append(
                build_purchase_detail(
                    name,
                    item.get("duration") or parsed.get("duration") or "",
                    start_date,
                    item.get("quantity") or 1,
                )
            )
        if details:
            return "\n\n".join(details)
    return build_purchase_detail(
        parsed.get("item_name") or "待补充产品",
        parsed.get("duration") or "",
        start_date,
        parsed.get("quantity") or 1,
    )


def _match_item(raw_name: str, items: list[dict[str, object]]) -> dict[str, object]:
    raw_norm = re.sub(r"\s+", "", str(raw_name or "").lower())
    for item in items:
        name_norm = re.sub(r"\s+", "", str(item.get("item_name") or "").lower())
        if raw_norm and name_norm and (raw_norm in name_norm or name_norm in raw_norm):
            return item
    return items[0] if items else {}




def _split_accounts(value: object) -> list[str]:
    raw = str(value or "").strip()
    if not raw or raw == "待确认":
        return []
    values: list[str] = []
    for item in re.split(r"[；;,，\n\r]+", raw):
        item = item.strip()
        if item and item not in values:
            values.append(item)
    return values

def _single_fallback_model(parsed: dict[str, object]) -> dict[str, object]:
    return {
        "model_name": parsed.get("item_name") or parsed.get("purchase_project") or "",
        "applicant": parsed.get("applicant") or "",
        "job": "",
        "budget": parsed.get("unit_price_original") or parsed.get("total_price_original"),
    }


def build_ai_c_rows(parsed: dict[str, object]) -> list[dict[str, object]]:
    """每次确认创建采购任务都生成 AI台账C端记录。"""
    try:
        model_rows_raw = json.loads(str(parsed.get("model_rows_json") or "[]"))
    except json.JSONDecodeError:
        model_rows_raw = []
    try:
        items_raw = json.loads(str(parsed.get("subscription_items_json") or "[]"))
    except json.JSONDecodeError:
        items_raw = []

    model_rows = [dict(x) for x in model_rows_raw if isinstance(x, dict)] if isinstance(model_rows_raw, list) else []
    items = [dict(x) for x in items_raw if isinstance(x, dict)] if isinstance(items_raw, list) else []

    # 只要用户确认创建任务，就必须至少登记 1 条。
    if not model_rows:
        model_rows = [_single_fallback_model(parsed)]

    company_path, department, fallback_group = _department_group(str(parsed.get("application_department") or ""))
    company_entity = str(parsed.get("company_entity") or "").strip() or COMPANY_MAP.get(company_path, company_path)
    start_date = str(
        parsed.get("subscription_start_date")
        or parsed.get("latest_completion_date")
        or ""
    )

    result: list[dict[str, object]] = []
    accounts = _split_accounts(parsed.get("account"))
    company_account = str(parsed.get("company_account") or "待确认").strip() or "待确认"
    for index, model in enumerate(model_rows, start=1):
        raw_name = str(model.get("model_name") or parsed.get("item_name") or "")
        matched = _match_item(raw_name, items)

        person, suffix_group = _split_name_group(str(model.get("applicant") or parsed.get("applicant") or ""))
        group = suffix_group or fallback_group
        item_name = str(matched.get("item_name") or raw_name or parsed.get("item_name") or "待补充产品")
        software, package = _software_package(item_name)
        duration = str(matched.get("duration") or parsed.get("duration") or "")
        unit_price = matched.get("unit_price_original")
        if to_float(unit_price) is None:
            unit_price = model.get("budget")
        if to_float(unit_price) is None:
            unit_price = parsed.get("unit_price_original")

        quantity = 1
        # 兜底单人记录没有模型明细时，使用 OA 主数量。
        if len(model_rows) == 1 and not model_rows_raw:
            try:
                quantity = max(1, int(float(parsed.get("quantity") or 1)))
            except (TypeError, ValueError):
                quantity = 1

        if not accounts:
            account_value = "待确认"
        elif len(accounts) == 1:
            account_value = accounts[0]
        elif index <= len(accounts):
            account_value = accounts[index - 1]
        else:
            account_value = "待确认"

        result.append({
            "序号": index,
            "审批流": "",
            "公司主体": company_entity,
            "申请部门": department,
            "申请组": group,
            "岗位": str(model.get("job") or ""),
            "申请人": person,
            "采购详情": build_purchase_detail(item_name, duration, start_date, quantity),
            "AI软件/模型名称": software,
            "套餐/会员类型": package.lower(),
            "账号数量": quantity,
            "订阅/充值类型": duration,
            "账号": account_value,
            "公司账号（是/否）": company_account,
            "币种": str(matched.get("currency") or parsed.get("currency") or ""),
            "单价（元）": to_float(unit_price),
            "总价（元）": to_float(unit_price) * quantity if to_float(unit_price) is not None else None,
            "付款日期": "",
            "备注": "",
            "采购人": "",
            "开票情况": "无票",
        })
    return result


def ai_c_frame_to_db_rows(frame) -> list[dict[str, object]]:
    rows = []
    for _, row in frame.iterrows():
        item = {column: row.get(column, "") for column in AI_C_COLUMNS}
        rows.append(item)
    return rows
