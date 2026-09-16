"""钉钉 OA 纯文本规则解析器。

不依赖任何 AI API。核心入口是 parse_oa_text(raw_text)。
"""

from __future__ import annotations

import calendar
from collections import OrderedDict
from datetime import date
import json
import re

from src.pricing import find_fixed_price, identify_product_package
from src.utils import clean_text, parse_date, to_float


KNOWN_LABELS = {
    "审批详情", "模型及预算", "模型名称", "使用人", "岗位", "预算", "预算合计", "预算币种",
    "换算人民币", "金额（元）", "用途说明", "充值方式", "充值账号", "账号登录方式", "公司账号",
    "网站链接", "官网链接", "产品链接", "链接", "订阅会员规格及周期", "期望交付时间", "备注",
    "所在部门", "审批单号", "钉钉审批单号", "申请人", "需求方", "发起人", "非公司账号原因",
}


def normalize_lines(raw_text: str) -> list[str]:
    text = str(raw_text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\t", "\n").replace("\u3000", " ")
    lines: list[str] = []
    for line in text.split("\n"):
        cleaned = re.sub(r"\s+", " ", line).strip()
        if cleaned:
            lines.append(cleaned)
    return lines


def find_value(lines: list[str], *labels: str) -> str:
    label_set = set(labels)
    for index, line in enumerate(lines):
        for label in label_set:
            match = re.match(rf"^{re.escape(label)}\s*[：:]\s*(.+)$", line)
            if match:
                return match.group(1).strip()
        if line in label_set and index + 1 < len(lines):
            nxt = lines[index + 1]
            if nxt not in KNOWN_LABELS:
                return nxt
    return ""


def parse_model_rows(lines: list[str]) -> list[dict[str, str]]:
    try:
        start = lines.index("模型名称") + 1
    except ValueError:
        return []

    rows: list[dict[str, str]] = []
    index = start
    while index < len(lines):
        current = lines[index]
        if current in {"预算合计", "预算币种", "用途说明"} or current.startswith("【ChatGPT】"):
            break
        if not re.fullmatch(r"\d+", current):
            index += 1
            continue
        values = lines[index + 1:index + 5]
        if len(values) < 4:
            break
        if any(value in KNOWN_LABELS for value in values):
            break
        rows.append({
            "row_no": current,
            "model_name": values[0],
            "applicant": values[1],
            "job": values[2],
            "budget": values[3],
        })
        index += 5
    return rows


def extract_months(value: object) -> int | None:
    text = str(value or "").lower()
    match = re.search(r"(\d+)\s*(?:个月|月份|月)", text)
    if match:
        return int(match.group(1))
    word_map = {"一个月": 1, "两个月": 2, "二个月": 2, "三个月": 3, "半年": 6, "一年": 12, "1年": 12}
    for word, months in word_map.items():
        if word in text:
            return months
    return None


def normalize_currency(value: object) -> str:
    text = str(value or "").lower()
    if any(x in text for x in ["美元", "美金", "usd", "dollar"]):
        return "美元"
    if any(x in text for x in ["人民币", "rmb", "cny"]):
        return "人民币"
    return "待补充"


def normalize_product_display(name: str, product_package: tuple[str, str] | None) -> str:
    if product_package:
        product, package = product_package
        return f"{product} {package}".strip()
    known = {
        "cursor pro": "Cursor Pro",
        "cursor": "Cursor",
        "claude pro": "Claude Pro",
        "claude": "Claude",
        "runninghub": "runninghub",
    }
    key = re.sub(r"\s+", " ", name.strip()).lower()
    return known.get(key, name.strip())


def _add_months(start: date, months: int) -> date:
    index = start.month - 1 + months
    year = start.year + index // 12
    month = index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def build_subscription_items(model_rows: list[dict[str, str]], membership_text: str, currency: str, website: str) -> list[dict[str, object]]:
    groups: OrderedDict[str, dict[str, object]] = OrderedDict()
    common_months = extract_months(membership_text)
    common_duration = f"{common_months}个月" if common_months else ""

    for row in model_rows:
        raw_name = row["model_name"]
        package = identify_product_package(raw_name, row.get("budget"), common_months or 1)
        display_name = normalize_product_display(raw_name, package)
        key = display_name.lower()
        if key not in groups:
            groups[key] = {
                "item_name": display_name,
                "quantity": 0,
                "unit": "个账号",
                "duration": common_duration,
                "users": [],
                "budgets": [],
                "currency": currency,
                "purchase_link": website,
                "unit_price_original": "",
                "total_price_original": "",
                "unit_price_suffix": "/月/账号" if common_months == 1 else (f"/{common_months}个月/账号" if common_months else "/账号"),
                "product": package[0] if package else display_name.split(" ", 1)[0],
                "package": package[1] if package else (display_name.split(" ", 1)[1] if " " in display_name else ""),
            }
        group = groups[key]
        group["quantity"] = int(group["quantity"]) + 1
        group["users"].append(row["applicant"])
        group["budgets"].append(row["budget"])

    # 没有模型表时，用会员规格作为兜底。
    if not groups and membership_text:
        package = identify_product_package(membership_text, None, common_months or 1)
        name = normalize_product_display(membership_text, package)
        groups[name.lower()] = {
            "item_name": name,
            "quantity": 1,
            "unit": "个账号",
            "duration": common_duration,
            "users": [],
            "budgets": [],
            "currency": currency,
            "purchase_link": website,
            "unit_price_original": "",
            "total_price_original": "",
            "unit_price_suffix": "/月/账号" if common_months == 1 else "/账号",
            "product": package[0] if package else name.split(" ", 1)[0],
            "package": package[1] if package else "",
        }

    for group in groups.values():
        product = str(group["product"])
        package = str(group["package"])
        months = common_months or 1
        fixed = find_fixed_price(product, package, months) if package else None
        if fixed:
            group["currency"] = fixed.currency
            group["unit_price_original"] = fixed.price
            group["total_price_original"] = round(fixed.price * int(group["quantity"]), 2)
            if fixed.purchase_link:
                group["purchase_link"] = fixed.purchase_link
        else:
            budget_values = [to_float(x) for x in group["budgets"]]
            budget_values = [x for x in budget_values if x is not None]
            if budget_values:
                # 每一行预算代表该账号价格。
                group["unit_price_original"] = budget_values[0]
                group["total_price_original"] = round(sum(budget_values), 2)

        # 积分/点数充值：规格不是周期，拼到产品名，不显示期限。
        if not common_months and membership_text:
            if any(word in membership_text for word in ["充值", "积分", "点数", "额度"]):
                if membership_text.lower() not in str(group["item_name"]).lower():
                    group["item_name"] = f"{group['item_name']} {membership_text}".strip()
                group["duration"] = ""
                group["unit_price_suffix"] = "/账号"

    return list(groups.values())


def parse_oa_text(raw_text: str) -> dict[str, object]:
    lines = normalize_lines(raw_text)
    if not lines:
        raise ValueError("请先粘贴钉钉 OA 完整文本。")

    model_rows = parse_model_rows(lines)
    membership_text = find_value(lines, "订阅会员规格及周期")
    currency = normalize_currency(find_value(lines, "预算币种"))
    website = find_value(lines, "网站链接", "官网链接", "产品链接", "链接")
    account = find_value(lines, "充值账号", "账号", "订阅账号", "登录账号")
    company_account_raw = find_value(lines, "公司账号")
    company_account_text = str(company_account_raw or "").strip()
    if company_account_text in {"是", "否"}:
        company_account = company_account_text
    elif any(token in company_account_text.lower() for token in ["yes", "true", "公司"]):
        company_account = "是"
    elif any(token in company_account_text.lower() for token in ["no", "false", "个人"]):
        company_account = "否"
    else:
        company_account = "待确认"
    purpose = find_value(lines, "用途说明")
    department = find_value(lines, "所在部门")
    expected = find_value(lines, "期望交付时间")
    approval_no = find_value(lines, "钉钉审批单号", "审批单号")

    items = build_subscription_items(model_rows, membership_text, currency, website)

    explicit_applicant = find_value(lines, "需求方", "申请人", "发起人")
    if explicit_applicant:
        applicant = explicit_applicant
    elif len(model_rows) == 1:
        applicant = model_rows[0]["applicant"].split("-", 1)[0]
    else:
        applicant = ""

    total_quantity = sum(int(item.get("quantity") or 0) for item in items)
    item_names = [str(item.get("item_name") or "") for item in items]
    common_duration_values = {str(item.get("duration") or "") for item in items if str(item.get("duration") or "")}
    common_duration = next(iter(common_duration_values)) if len(common_duration_values) == 1 else ("多周期" if len(common_duration_values) > 1 else "")

    # 聚合金额：多套餐时总价相加，统一单价留空。
    total_original = 0.0
    has_total = False
    currencies = set()
    for item in items:
        amount = to_float(item.get("total_price_original"))
        if amount is not None:
            total_original += amount
            has_total = True
        if item.get("currency"):
            currencies.add(str(item["currency"]))

    final_currency = next(iter(currencies)) if len(currencies) == 1 else currency
    unit_original = items[0].get("unit_price_original", "") if len(items) == 1 else ""
    suffix = items[0].get("unit_price_suffix", "") if len(items) == 1 else ""

    # OA 给出的换算金额可反推汇率，否则默认 7.2。
    budget_total = to_float(find_value(lines, "预算合计"))
    converted = to_float(find_value(lines, "换算人民币", "金额（元）"))
    rate = 7.2
    if budget_total and converted and budget_total != 0 and currency == "美元":
        rate = round(converted / budget_total, 6)

    purchase_type = "C端会员订阅"
    recharge = find_value(lines, "充值方式")
    if "B端" in recharge or "API" in recharge.upper():
        purchase_type = "B端API按量"
    elif membership_text and any(x in membership_text for x in ["充值", "积分", "点数"]):
        purchase_type = "积分/点数充值"

    return {
        "approval_no": approval_no,
        "company_entity": "",  # 由用户人工确认/填写。
        "application_department": department,
        "applicant": applicant,
        "purpose": purpose,
        "purchase_category_1": "AI采购",
        "purchase_project": "、".join(item_names),
        "supplier_name": "",
        "item_name": " + ".join(item_names),
        "spec_model": "；".join(str(item.get("package") or "") for item in items if item.get("package")),
        "unit": "个账号",
        "quantity": str(total_quantity or 1),
        "duration": common_duration,
        "account": account or "待确认",
        "company_account": company_account,
        "purchase_link": website or (items[0].get("purchase_link", "") if len(items) == 1 else ""),
        "currency": final_currency or "待补充",
        "unit_price_original": unit_original,
        "total_price_original": total_original if has_total else "",
        "exchange_rate": rate,
        "unit_price_suffix": suffix,
        "remark": find_value(lines, "备注"),
        "purchaser": "",
        "purchase_method": "第三方订阅" if "第三方" in raw_text else "",
        "latest_completion_date": expected,
        "purchase_category_2": "软件及信息服务",
        "purchase_type": purchase_type,
        "order_execution": "未执行",
        "invoice_status": "待确认",
        "no_invoice_application": "待确认",
        "order_status": "待下单",
        "source_text": raw_text.strip(),
        "subscription_items_json": json.dumps(items, ensure_ascii=False),
        "model_rows_json": json.dumps(model_rows, ensure_ascii=False),
        "subscription_start_date": expected,
    }
