r"""采购执行工作台 V2.8（本地 Streamlit + SQLite）。

运行：
    .venv\Scripts\python.exe -m streamlit run app.py
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
import json
from pathlib import Path
import os
import re

import pandas as pd
import streamlit as st

from src.ai_c_ledger import build_ai_c_rows, build_ledger_item_detail
from src.clipboard_component import clipboard_image
from src.constants import (
    AI_C_COLUMNS, COMPANY_ACCOUNT_OPTIONS, CURRENCY_OPTIONS, FORM_DEFAULTS, LEDGER_COLUMNS,
    ORDER_STATUS_OPTIONS, PURCHASE_TYPE_OPTIONS, TASK_STATUS_OPTIONS,
    TODO_PRIORITY_OPTIONS, TODO_STATUS_OPTIONS, YES_NO_PENDING_OPTIONS,
)
from src.database import (
    DB_PATH, add_task_file, create_procurement_task, create_todo, delete_ai_c_row,
    delete_record, delete_task, delete_task_file, delete_todo, fetch_ai_c_rows, fetch_price_rules,
    fetch_records, fetch_task_files, fetch_tasks, fetch_todos, find_record_by_approval_no,
    find_task_by_ledger_record, get_record, get_setting, get_task, init_database, insert_ai_c_rows, insert_record,
    next_task_no, replace_price_rules, save_setting, update_ai_c_rows, update_record_generated_text,
    update_records, update_task, update_task_file, update_task_number, update_todo,
    ensure_task_purchase_items, fetch_task_purchase_items, update_task_purchase_items,
    bulk_update_task_purchase_items, task_purchase_items_complete, task_purchase_summary,
)
from src.excel_exporter import export_ai_c_excel, export_records_to_excel
from src.oa_parser import parse_oa_text
from src.task_archive import (
    FILE_CATEGORIES, cleanup_legacy_layout, decode_clipboard_image, delete_attachment,
    ensure_task_folder, open_folder, rename_attachment, rename_task_folder, replace_attachment,
    save_attachment, suggested_folder_name,
)
from src.text_generator import generate_procurement_text
from src.utils import calculate_rmb, clean_text, to_float
from src.weekly_report import build_weekly_report_text, report_text_to_pdf


PROJECT_ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="采购执行工作台", page_icon="✎", layout="wide")
init_database()


# ---------------------------- 视觉 ----------------------------
st.markdown(
    """
<style>
.stApp{background:#fbf8f5;color:#4b4542}.block-container{padding-top:1.4rem;max-width:1500px}
[data-testid="stSidebar"]{background:#fffdfb;border-right:1px solid #eee4df}
[data-testid="stMetric"]{background:#fff;border:1px solid #efe5df;border-radius:18px;padding:14px 16px;box-shadow:0 3px 14px rgba(80,55,45,.04)}
div[data-testid="stVerticalBlockBorderWrapper"]{border-radius:18px!important;border-color:#eee4df!important;background:#fffdfb}
.stButton>button{border-radius:12px;border:1px solid #dfc8be;font-weight:600}
.stButton>button[kind="primary"]{background:#d98672;border-color:#d98672;color:#fff}
.stTextInput input,.stTextArea textarea,.stSelectbox div[data-baseweb="select"]>div{border-radius:12px!important}
h1,h2,h3{color:#4b4542}.soft-note{background:#fff3ee;border:1px solid #f0d4c9;padding:12px 14px;border-radius:14px;color:#6d5c55}
.hero{padding:18px 22px;border-radius:22px;background:linear-gradient(135deg,#fffdfb,#fff0e9);border:1px solid #efd9cf;margin-bottom:16px}
.hero h1{margin:0;font-size:30px}.hero p{margin:8px 0 0;color:#806f68}.tiny{color:#8f817b;font-size:13px}
</style>
""",
    unsafe_allow_html=True,
)


NAV_ITEMS = [
    "🏠 工作台首页",
    "📝 OA填写生成",
    "✅ 采购任务",
    "📅 待办日历",
    "👤 AI台账C端",
    "📒 采购台账",
    "📈 数据看板",
    "📄 周报",
    "⚙️ 系统设置",
]


def render_sidebar_nav() -> str:
    """渲染左侧按钮式导航，不再使用 radio 圆点菜单。"""

    if "sidebar_page" not in st.session_state:
        st.session_state["sidebar_page"] = "📝 OA填写生成"
    elif st.session_state["sidebar_page"] == "📅 每日待办":
        st.session_state["sidebar_page"] = "📅 待办日历"

    st.sidebar.markdown("## 采购工作台")

    st.sidebar.markdown(
        """
        <style>
        section[data-testid="stSidebar"] .nav-wrap {
            margin-top: 6px;
            margin-bottom: 6px;
        }

        section[data-testid="stSidebar"] div.stButton > button {
            width: 100%;
            border-radius: 14px;
            min-height: 46px;
            margin-bottom: 8px;
            text-align: left;
            justify-content: flex-start;
            font-size: 16px;
            font-weight: 600;
            border: 1px solid #ead6cf;
            background: #fffaf8;
            color: #4b403d;
            box-shadow: none;
        }

        section[data-testid="stSidebar"] div.stButton > button:hover {
            border-color: #de8f7a;
            color: #8e5b4d;
            background: #fff3ef;
        }

        section[data-testid="stSidebar"] div.stButton > button[kind="primary"] {
            background: #e48c78 !important;
            color: white !important;
            border: 1px solid #e48c78 !important;
            font-weight: 700;
        }

        section[data-testid="stSidebar"] div.stButton > button[kind="primary"]:hover {
            background: #d97c67 !important;
            border-color: #d97c67 !important;
        }

        section[data-testid="stSidebar"] .sidebar-footer {
            color: #8b817d;
            font-size: 15px;
            line-height: 1.8;
            margin-top: 20px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    for item in NAV_ITEMS:
        button_type = (
            "primary"
            if st.session_state["sidebar_page"] == item
            else "secondary"
        )
        if st.sidebar.button(
            item,
            key=f"nav_{item}",
            type=button_type,
            width="stretch",
        ):
            st.session_state["sidebar_page"] = item
            st.rerun()

    st.sidebar.markdown(
        """
        <div class="sidebar-footer">
            本地 Streamlit + SQLite<br>
            V2.8
        </div>
        """,
        unsafe_allow_html=True,
    )

    return st.session_state["sidebar_page"]


def today_text() -> str:
    return date.today().isoformat()


def week_bounds(anchor: date) -> tuple[date, date]:
    start = anchor - timedelta(days=anchor.weekday())
    return start, start + timedelta(days=6)


def initialize_form() -> None:
    for key, default in FORM_DEFAULTS.items():
        state_key = f"oa_{key}"
        if state_key not in st.session_state:
            if key == "exchange_rate":
                default = get_setting("default_exchange_rate", "7.2")
            elif key == "purchaser":
                default = get_setting("default_purchaser", "")
            st.session_state[state_key] = default
    st.session_state.setdefault("generated_text", "")
    st.session_state.setdefault("oa_items_revision", 0)


def _widget_text(value: object) -> str:
    """Convert parsed numeric values into strings before feeding Streamlit text widgets.

    Newer Streamlit/protobuf versions reject float/int values stored in the
    session state of st.text_input/st.text_area. OA parsing legitimately
    produces prices and exchange rates as numbers, so normalize them here.
    """
    if value is None:
        return ""
    if isinstance(value, float):
        # Avoid displaying 20.0 as 20.0 only when the value is an integer;
        # keep decimal precision for prices such as 105.99 / 7.2.
        return str(int(value)) if value.is_integer() else str(value)
    return str(value)


def normalize_oa_widget_state() -> None:
    """Ensure all OA text widgets hold strings before they are rendered."""
    select_fields = {"currency", "order_status", "purchase_type"}
    for key, default in FORM_DEFAULTS.items():
        if key in select_fields:
            continue
        state_key = f"oa_{key}"
        if state_key in st.session_state:
            st.session_state[state_key] = _widget_text(st.session_state[state_key])
        else:
            st.session_state[state_key] = _widget_text(default)


def collect_form() -> dict[str, object]:
    return {key: st.session_state.get(f"oa_{key}", default) for key, default in FORM_DEFAULTS.items()}


def load_subscription_items(value: object | None = None) -> list[dict[str, object]]:
    """读取当前 OA 的多采购方案 JSON；解析失败时安全返回空列表。"""
    raw = value if value is not None else st.session_state.get("oa_subscription_items_json", "[]")
    try:
        parsed = json.loads(str(raw or "[]"))
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [dict(item) for item in parsed if isinstance(item, dict)]


def sync_form_from_subscription_items(items: list[dict[str, object]]) -> None:
    """把人工修改后的方案明细同步回 OA 主表字段和采购文本。"""
    st.session_state["oa_subscription_items_json"] = json.dumps(items, ensure_ascii=False)
    if not items:
        st.session_state["oa_item_name"] = ""
        st.session_state["oa_purchase_project"] = ""
        st.session_state["oa_quantity"] = "0"
        st.session_state["oa_unit_price_original"] = ""
        st.session_state["oa_total_price_original"] = ""
        return

    names = [clean_text(item.get("item_name")) for item in items if clean_text(item.get("item_name"))]
    st.session_state["oa_item_name"] = " + ".join(names)
    st.session_state["oa_purchase_project"] = "、".join(names)

    total_quantity = 0
    total_original = 0.0
    has_total = False
    durations: set[str] = set()
    currencies: set[str] = set()
    packages: list[str] = []
    for item in items:
        try:
            total_quantity += max(1, int(float(item.get("quantity") or 1)))
        except (TypeError, ValueError):
            total_quantity += 1
        duration = clean_text(item.get("duration"))
        if duration:
            durations.add(duration)
        currency = clean_text(item.get("currency"))
        if currency:
            currencies.add(currency)
        package = clean_text(item.get("package"))
        if package:
            packages.append(package)
        total = to_float(item.get("total_price_original"))
        unit = to_float(item.get("unit_price_original"))
        if total is None and unit is not None:
            try:
                qty = max(1, int(float(item.get("quantity") or 1)))
            except (TypeError, ValueError):
                qty = 1
            total = round(unit * qty, 2)
            item["total_price_original"] = total
        if total is not None:
            total_original += total
            has_total = True

    st.session_state["oa_quantity"] = str(total_quantity)
    st.session_state["oa_duration"] = (
        next(iter(durations)) if len(durations) == 1 else ("多周期" if len(durations) > 1 else "")
    )
    if len(currencies) == 1:
        st.session_state["oa_currency"] = next(iter(currencies))
    st.session_state["oa_spec_model"] = "；".join(dict.fromkeys(packages))
    st.session_state["oa_total_price_original"] = _widget_text(total_original) if has_total else ""

    if len(items) == 1:
        first = items[0]
        st.session_state["oa_unit_price_original"] = _widget_text(first.get("unit_price_original", ""))
        st.session_state["oa_unit_price_suffix"] = _widget_text(first.get("unit_price_suffix", ""))
        st.session_state["oa_purchase_link"] = first.get("purchase_link", "") or st.session_state.get("oa_purchase_link", "")
    else:
        st.session_state["oa_unit_price_original"] = ""

    # 上面的同步过程可能补算总价，因此最后再写回一次 JSON。
    st.session_state["oa_subscription_items_json"] = json.dumps(items, ensure_ascii=False)


def build_export_filename(prefix: str, dates: list[str]) -> str:
    """按多选录入日期生成清晰的导出文件名。"""
    values = sorted({str(value) for value in dates if str(value).strip()})
    if not values:
        return f"{prefix}_全部日期.xlsx"
    if len(values) == 1:
        return f"{prefix}_{values[0]}.xlsx"
    if len(values) <= 3:
        return f"{prefix}_{'_'.join(values)}.xlsx"
    return f"{prefix}_{values[0]}等{len(values)}个日期.xlsx"


def apply_parsed(parsed: dict[str, object]) -> None:
    for key in FORM_DEFAULTS:
           # OA原文输入框已经创建后，不能再直接修改同名session_state。
        # 解析时保留用户当前粘贴的OA原文，不重新覆盖。
        if key == "source_text":
            continue
        if key in parsed:
            value = parsed[key]
            if key == "currency" and value not in CURRENCY_OPTIONS:
                value = "待补充"
            if key == "order_status" and value not in ORDER_STATUS_OPTIONS:
                value = "待下单"
            if key == "purchase_type" and value not in PURCHASE_TYPE_OPTIONS:
                value = "其他"
            if key not in {"currency", "order_status", "purchase_type"}:
                value = _widget_text(value)
            st.session_state[f"oa_{key}"] = value


def reset_form() -> None:
    for key, default in FORM_DEFAULTS.items():
        if key == "exchange_rate": default = get_setting("default_exchange_rate", "7.2")
        if key == "purchaser": default = get_setting("default_purchaser", "")
        st.session_state[f"oa_{key}"] = default
    st.session_state["generated_text"] = ""


def clear_oa_form() -> None:
    """清空整个OA填写页面。

    必须通过button的on_click回调执行，
    避免新版Streamlit禁止在widget创建后修改session_state。
    """
    reset_form()

    st.session_state["oa_source_text"] = ""
    st.session_state["generated_text"] = ""

    st.session_state["oa_items_revision"] = (
        st.session_state.get(
            "oa_items_revision",
            0,
        )
        + 1
    )

    # 如果之前修改过多产品采购方案，也一起清掉。
    st.session_state.pop(
        "_pending_subscription_items",
        None,
    )


def simplify_department(value: object) -> str:
    parts = [x.strip() for x in str(value or "").replace("/", "-").split("-") if x.strip()]
    for token in ["工作室", "部", "中心"]:
        matches = [x for x in parts if token in x and (token != "部" or x.endswith("部"))]
        if matches: return matches[-1]
    return parts[-1] if parts else "未填写"


# ---------------------------- 首页 ----------------------------
def page_home() -> None:
    st.markdown('<div class="hero"><h1>采购执行工作台</h1><p>今天的事情，一件一件做完就好。 · 本地数据 · 自动归档 · 周报沉淀</p></div>', unsafe_allow_html=True)
    records = fetch_records(); tasks = fetch_tasks(); todos = fetch_todos()
    today = today_text()
    today_records = records[records.get("record_date", "").astype(str) == today] if not records.empty else records
    today_tasks = tasks[tasks["task_date"].astype(str) == today] if not tasks.empty else tasks
    if todos.empty:
        today_todos = todos
    else:
        todo_starts = todos.get("start_date", todos["todo_date"]).fillna(todos["todo_date"]).astype(str).str[:10]
        todo_ends = todos.get("end_date", todo_starts).fillna(todo_starts).astype(str).str[:10]
        today_todos = todos[(todo_starts <= today) & (todo_ends >= today)]
    amount = pd.to_numeric(today_records.get("total_price_rmb", pd.Series(dtype=float)), errors="coerce").fillna(0).sum() if not today_records.empty else 0

    c1,c2,c3,c4 = st.columns(4)
    c1.metric("今日新增采购", len(today_records)); c2.metric("今日待办", int((today_todos["completed"]==0).sum()) if not today_todos.empty else 0)
    c3.metric("今日完成采购", int((today_tasks["completed"]==1).sum()) if not today_tasks.empty else 0); c4.metric("今日OA采购金额", f"￥{amount:,.2f}")

    left,right = st.columns([1.4,1], gap="large")
    with left:
        st.subheader("今日采购任务")
        if today_tasks.empty: st.info("今天还没有采购任务。保存 OA 到采购台账后会自动出现。")
        else:
            for _, row in today_tasks.iterrows():
                with st.container(border=True):
                    a,b = st.columns([4,1])
                    a.markdown(f"**{row['task_no']}｜{row['product_name'] or '待补充产品'}**  \n<span class='tiny'>{row['applicant'] or '待补充需求人'} · {row['status']}</span>", unsafe_allow_html=True)
                    task_done = bool(row["completed"]) or str(row.get("status") or "") == "已完成"
                    status_text = "✅ 已完成" if task_done else str(row.get("status") or "待采购")
                    b.markdown(f"**{status_text}**")
    with right:
        st.subheader("今日待办")
        if today_todos.empty: st.info("今天没有待办，挺好。")
        else:
            for _, row in today_todos.iterrows():
                done = st.checkbox(str(row["title"]), value=bool(row["completed"]), key=f"home_todo_{int(row['id'])}")
                if done != bool(row["completed"]): update_todo(int(row["id"]), completed=done); st.rerun()
        start,end = week_bounds(date.today())
        week_tasks = fetch_tasks(start.isoformat(), end.isoformat()); week_todos = fetch_todos(start.isoformat(), end.isoformat())
        total = len(week_tasks)+len(week_todos); completed = int(week_tasks["completed"].sum()) if not week_tasks.empty else 0; completed += int(week_todos["completed"].sum()) if not week_todos.empty else 0
        st.markdown(f"<div class='soft-note'>本周进度：<b>{completed}/{total}</b><br>把重复动作交给工作台，把判断留给自己。</div>", unsafe_allow_html=True)


# -------------------------- OA填写生成 --------------------------
def page_oa() -> None:
    initialize_form()
    # 兼容新版 Streamlit：text_input/text_area 的 session_state 必须为字符串。
    # 即使用户浏览器里还保留着上一版解析出的 float，也会在控件创建前修正。
    normalize_oa_widget_state()
    # data_editor 位于多个 OA 输入控件之后。为避免 Streamlit 禁止在
    # widget 实例化后直接改同名 session_state，明细修改先暂存，
    # 下一次 rerun 在任何 OA widget 创建前统一应用。
    pending_items = st.session_state.pop("_pending_subscription_items", None)
    if pending_items is not None:
        sync_form_from_subscription_items(pending_items)
        normalize_oa_widget_state()
        st.session_state["generated_text"] = generate_procurement_text(collect_form())

    st.title("OA 填写生成"); st.caption("粘贴钉钉 OA → 本地规则解析 → 人工核对 → 生成文本 → 保存台账 + 自动生成采购任务")
    left,right = st.columns([1,1.45], gap="large")
    with left:
        st.subheader("① 粘贴 OA")
        st.text_area("钉钉 OA 完整文本", key="oa_source_text", height=420, placeholder="把钉钉审批详情完整复制到这里……")
        a,b = st.columns(2)
        with a:
            if st.button("解析并填写字段", type="primary", width="stretch",):
                try:
                    parsed = parse_oa_text(st.session_state.get("oa_source_text", ""))
                    apply_parsed(parsed)
                    st.session_state["oa_items_revision"] = st.session_state.get("oa_items_revision", 0) + 1
                    st.session_state["generated_text"] = generate_procurement_text(parsed)
                    st.success("解析完成，请核对右侧字段和采购方案明细。")
                    st.rerun()
                except Exception as exc: st.error(f"解析失败：{exc}")
        with b:
             st.button(
        "清空",
        width="stretch",
        on_click=clear_oa_form,
    )
        st.info("公司主体由你人工填写；固定价格只对已配置的产品套餐生效，其他产品使用 OA 预算。")
    with right:
        st.subheader("② 核对字段")
        c1,c2 = st.columns(2)
        with c1:
            st.text_input("钉钉审批单号", key="oa_approval_no"); st.text_input("申请人／需求方", key="oa_applicant"); st.text_input("公司主体（人工填写）", key="oa_company_entity")
        with c2:
            st.text_input("申请部门", key="oa_application_department"); st.selectbox("订单状态", ORDER_STATUS_OPTIONS, key="oa_order_status"); st.text_input("采购人", key="oa_purchaser")
        st.text_area("用途", key="oa_purpose", height=80)
        p1,p2 = st.columns(2)
        with p1:
            st.text_input("产品／物品名称", key="oa_item_name"); st.text_input("采购项目", key="oa_purchase_project"); st.text_input("供应商名称", key="oa_supplier_name")
        with p2:
            st.text_input("规格型号", key="oa_spec_model"); st.text_input("期限", key="oa_duration"); st.selectbox("采购类型", PURCHASE_TYPE_OPTIONS, key="oa_purchase_type")
        q1,q2 = st.columns(2)
        q1.text_input("数量", key="oa_quantity"); q2.text_input("单位", key="oa_unit")
        ac1, ac2 = st.columns([1.6, 1])
        ac1.text_area("账号（多个账号用分号/逗号/换行）", key="oa_account", height=70)
        company_current = str(st.session_state.get("oa_company_account", "待确认") or "待确认")
        if company_current not in COMPANY_ACCOUNT_OPTIONS:
            st.session_state["oa_company_account"] = "待确认"
        ac2.selectbox("是否公司账号", COMPANY_ACCOUNT_OPTIONS, key="oa_company_account")
        st.text_input("链接", key="oa_purchase_link")

        items = load_subscription_items()
        if items:
            st.markdown("**识别到的采购方案（可修改、增加或删除行）**")
            display_rows = []
            for item in items:
                display_rows.append({
                    "产品/套餐": item.get("item_name", ""),
                    "数量": item.get("quantity", 1),
                    "期限": item.get("duration", ""),
                    "币种": item.get("currency", ""),
                    "单价（原币）": item.get("unit_price_original", ""),
                    "总价（原币）": item.get("total_price_original", ""),
                    "链接": item.get("purchase_link", ""),
                    "单价后缀": item.get("unit_price_suffix", ""),
                    "单位": item.get("unit", "个账号"),
                    "使用人": "；".join(item.get("users", []) or []),
                    "产品大类": item.get("product", ""),
                    "套餐": item.get("package", ""),
                })
            plan_frame = pd.DataFrame(display_rows)
            edited_plans = st.data_editor(
                plan_frame,
                use_container_width=True,
                hide_index=True,
                num_rows="dynamic",
                disabled=["使用人"],
                key=f"oa_plan_editor_{st.session_state.get('oa_items_revision', 0)}",
            )
            if st.button("应用采购方案明细修改", use_container_width=True):
                rebuilt = []
                for row in edited_plans.to_dict(orient="records"):
                    item_name = clean_text(row.get("产品/套餐"))
                    if not item_name:
                        continue
                    quantity_value = to_float(row.get("数量"))
                    quantity_value = max(1, int(quantity_value or 1))
                    unit_price_value = to_float(row.get("单价（原币）"))
                    total_price_value = to_float(row.get("总价（原币）"))
                    if total_price_value is None and unit_price_value is not None:
                        total_price_value = round(unit_price_value * quantity_value, 2)
                    rebuilt.append({
                        "item_name": item_name,
                        "quantity": quantity_value,
                        "unit": clean_text(row.get("单位")) or "个账号",
                        "duration": clean_text(row.get("期限")),
                        "currency": clean_text(row.get("币种")) or st.session_state.get("oa_currency", "待补充"),
                        "unit_price_original": unit_price_value if unit_price_value is not None else "",
                        "total_price_original": total_price_value if total_price_value is not None else "",
                        "purchase_link": clean_text(row.get("链接")),
                        "unit_price_suffix": clean_text(row.get("单价后缀")),
                        "users": [x for x in clean_text(row.get("使用人")).split("；") if x],
                        "product": clean_text(row.get("产品大类")),
                        "package": clean_text(row.get("套餐")),
                    })
                st.session_state["_pending_subscription_items"] = rebuilt
                st.session_state["oa_items_revision"] = st.session_state.get("oa_items_revision", 0) + 1
                st.rerun()

        m1,m2,m3 = st.columns(3)
        m1.selectbox("币种", CURRENCY_OPTIONS, key="oa_currency"); m2.text_input("单价（原币）", key="oa_unit_price_original"); m3.text_input("总价（原币）", key="oa_total_price_original")
        m4,m5 = st.columns(2); m4.text_input("美元汇率", key="oa_exchange_rate"); m5.text_input("单价后缀", key="oa_unit_price_suffix")
        st.text_input("最迟完成时间", key="oa_latest_completion_date"); st.text_input("备注", key="oa_remark")
        a,b = st.columns(2)
        with a:
            if st.button("生成采购文本", type="primary", use_container_width=True): st.session_state["generated_text"] = generate_procurement_text(collect_form())
        with b:
            save_clicked = st.button("保存到采购台账并创建任务", use_container_width=True)
        if save_clicked:
            data = collect_form(); data["source_text"] = st.session_state.get("oa_source_text", data.get("source_text", "")); generated = generate_procurement_text(data); st.session_state["generated_text"] = generated
            unit_rmb = calculate_rmb(data.get("unit_price_original"), str(data.get("currency")), data.get("exchange_rate")); total_rmb = calculate_rmb(data.get("total_price_original"), str(data.get("currency")), data.get("exchange_rate"))
            # 采购台账“物品名称”固定使用采购详情模板，不再只保存产品短名称。
            ledger_item_detail = build_ledger_item_detail(data)
            record = {**data, "item_name": ledger_item_detail, "record_date": today_text(), "quantity": to_float(data.get("quantity")), "unit_price_original": to_float(data.get("unit_price_original")), "total_price_original": to_float(data.get("total_price_original")), "exchange_rate": to_float(data.get("exchange_rate")), "unit_price_rmb": unit_rmb, "other_costs_rmb": None, "total_price_rmb": total_rmb, "generated_text": generated}
            try:
                existing_record = find_record_by_approval_no(data.get("approval_no"))
                if existing_record is not None:
                    existing_task = find_task_by_ledger_record(int(existing_record["id"]))
                    task_label = existing_task.get("task_no") if existing_task else "已有采购记录"
                    raise ValueError(
                        f"这个钉钉审批单号已经保存过：{task_label}。"
                        "请到采购台账/采购任务中修改原记录，不再重复创建。"
                    )

                record_id, seq = insert_record(record)
                task_no = next_task_no(today_text())
                archive_root = get_setting("archive_root_today", "")

                # 先拆 AI台账C端人员。采购任务顶部的需求人直接使用
                # AI C 已识别出的实际使用人，支持一个 OA 多个需求人。
                ai_rows = build_ai_c_rows(data)
                ai_applicants: list[str] = []
                for ai_row in ai_rows:
                    name = str(ai_row.get("申请人") or "").strip()
                    if name and name not in ai_applicants:
                        ai_applicants.append(name)
                task_applicant = "、".join(ai_applicants) or str(data.get("applicant") or "")

                task_payload = {
                    "task_no": task_no,
                    "task_date": today_text(),
                    "ledger_record_id": record_id,
                    "approval_no": data.get("approval_no"),
                    "company_entity": data.get("company_entity"),
                    "applicant": task_applicant,
                    "application_department": data.get("application_department"),
                    "product_name": data.get("item_name"),
                    "spec_model": data.get("spec_model"),
                    "quantity": to_float(data.get("quantity")),
                    "duration": data.get("duration"),
                    "account": data.get("account") or "待确认",
                    "company_account": data.get("company_account") or "待确认",
                    "generated_text": generated,
                    "archive_root": archive_root,
                }
                folder_name = suggested_folder_name(task_payload)
                task_payload["folder_name"] = folder_name
                folder_warning = ""
                try:
                    if archive_root:
                        folder = ensure_task_folder(task_payload, archive_root, folder_name)
                        task_payload["folder_path"] = str(folder)
                    else:
                        folder_warning = "归档目录未设置，任务已创建但还没建立本地文件夹。"
                except Exception as exc:
                    folder_warning = f"任务已创建，但文件夹创建失败：{exc}"

                task_id = create_procurement_task(task_payload)
                # 每次确认创建采购任务，都登记 AI台账C端。
                insert_ai_c_rows(ai_rows, today_text(), record_id)
                # V2.4：用 AI C 的逐人结果生成“实际采购明细”。
                # AI C 的金额字段在真正确认实际采购价前保持为空；
                # 任务明细里仍保留 OA/固定价作为填写建议。
                ensure_task_purchase_items(task_id, clear_ai_amounts=True)
                st.success(f"保存成功｜记录ID {seq}｜已创建任务 {task_no}")
                if folder_warning: st.warning(folder_warning)
            except Exception as exc: st.error(f"保存失败：{exc}")
    st.divider(); st.subheader("③ 生成结果")
    if st.session_state.get("generated_text"): st.code(st.session_state["generated_text"], language=None)
    else: st.info("解析或点击“生成采购文本”后会显示在这里。")


# --------------------------- 采购任务 ---------------------------
def page_tasks() -> None:
    st.title("采购任务")
    st.caption("按日期查看任务｜展开后优先处理本地归档与实际采购信息")

    st.markdown(
        """
        <style>
        .task-mini-summary {
            display:flex;
            gap:10px;
            flex-wrap:wrap;
            align-items:center;
            padding:2px 2px 10px 2px;
            color:#746b66;
            font-size:13px;
        }
        .task-mini-summary .pill {
            display:inline-flex;
            align-items:center;
            min-height:25px;
            padding:3px 9px;
            border-radius:999px;
            background:#f5f1ee;
            color:#665d58;
            border:1px solid #eee6e1;
        }
        .task-mini-summary .done {
            background:#eef3ee;
            color:#60705f;
            border-color:#e1e9e0;
        }
        .task-section-title {
            font-size:17px;
            font-weight:700;
            color:#453f3b;
            margin:5px 0 3px 0;
        }
        .task-section-note {
            color:#918984;
            font-size:12px;
            line-height:1.6;
            margin-bottom:10px;
        }
        .task-folder-box {
            background:#f8f5f2;
            border:1px solid #eee7e2;
            border-radius:14px;
            padding:12px 14px;
            margin:2px 0 10px 0;
        }
        .task-folder-name {
            color:#403a37;
            font-size:14px;
            font-weight:650;
            word-break:break-all;
        }
        .task-folder-path {
            margin-top:5px;
            color:#9a918c;
            font-size:12px;
            word-break:break-all;
        }
        .task-money-summary {
            display:flex;
            gap:10px;
            flex-wrap:wrap;
            margin:10px 0;
        }
        .task-money-summary .money-item {
            flex:1 1 150px;
            min-width:145px;
            background:#f8f5f2;
            border:1px solid #eee7e2;
            border-radius:13px;
            padding:10px 12px;
            color:#7b726d;
            font-size:12px;
        }
        .task-money-summary .money-item b {
            display:block;
            margin-top:3px;
            color:#393431;
            font-size:19px;
            font-weight:650;
        }
        .task-money-inline {
            display:flex;
            align-items:center;
            gap:10px;
            flex-wrap:wrap;
            margin:10px 0 12px 0;
            padding:11px 13px;
            border:1px solid #eee7e2;
            border-radius:13px;
            background:#f8f5f2;
            color:#746b66;
            font-size:13px;
        }
        .task-money-inline strong {
            color:#3f3936;
            font-weight:700;
        }
        .task-completion-title {
            font-size:18px;
            font-weight:750;
            color:#3f3936;
            margin-bottom:2px;
        }
        .task-completion-note {
            color:#8d847f;
            font-size:13px;
            line-height:1.55;
        }
        .task-file-line {
            padding:7px 0;
            border-bottom:1px solid #f0ebe8;
        }
        .task-file-name {
            color:#423c39;
            font-weight:600;
            font-size:14px;
        }
        .task-file-meta {
            color:#9a918c;
            font-size:12px;
            margin-top:2px;
        }
        .task-done-heading {
            margin:16px 0 8px 0;
            padding-top:10px;
            border-top:1px solid #eee7e2;
            color:#8a817c;
            font-size:13px;
            font-weight:650;
            letter-spacing:.2px;
        }
        /* 任务列表的 expander 更像紧凑卡片 */
        div[data-testid="stExpander"] details {
            border-color:#ece5e0 !important;
            border-radius:12px !important;
            background:#fffdfb !important;
        }
        div[data-testid="stExpander"] summary {
            min-height:42px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    history_cutoff = (date.today() - timedelta(days=90)).isoformat()
    show_old_tasks = st.checkbox(
        "显示90天前历史任务",
        value=False,
        key="show_old_procurement_tasks",
        help="默认只加载最近90天，减少历史任务越来越多造成的卡顿。",
    )
    tasks = fetch_tasks() if show_old_tasks else fetch_tasks(start_date=history_cutoff)
    if not show_old_tasks:
        st.caption(f"性能模式：当前只加载 {history_cutoff} 之后的任务；需要旧任务时勾选“显示90天前历史任务”。")
    if tasks.empty:
        st.info("暂无采购任务。保存 OA 到采购台账后会自动创建。")
        return

    def get_task_day(row) -> str:
        task_no = str(row.get("task_no") or "").strip()
        if task_no.startswith("IT") and len(task_no) >= 10 and task_no[2:10].isdigit():
            raw = task_no[2:10]
            return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]}"
        for field in ["record_date", "task_date", "created_at"]:
            value = str(row.get(field) or "").strip()
            if len(value) >= 10:
                return value[:10]
        return "日期待补充"

    def is_task_completed(row) -> bool:
        try:
            completed_flag = int(row.get("completed") or 0) == 1
        except Exception:
            completed_flag = False
        return completed_flag or str(row.get("status") or "").strip() == "已完成"

    def task_people_label(raw_value: object) -> str:
        raw = str(raw_value or "").strip()
        if not raw:
            return "待补充需求人"
        names = []
        for name in re.split(r"[、,，;；]+", raw):
            name = name.strip()
            if name and name not in names:
                names.append(name)
        if len(names) >= 4:
            return f"{len(names)}人"
        return "、".join(names) if names else raw

    def task_title(row, done: bool = False) -> str:
        status = "已完成" if done else str(row.get("status") or "待采购")
        if done:
            prefix = "✅ "
        elif status == "异常":
            prefix = "❗ "
        elif status == "待采购":
            prefix = "⚠️ "
        else:
            prefix = "◐ "
        task_no = str(row.get("task_no") or "")
        product = str(row.get("product_name") or "待补充产品")
        people = task_people_label(row.get("applicant"))
        return f"{prefix}{task_no} · {product} · {people} · {status}"

    tasks = tasks.copy()
    tasks["_task_day"] = [get_task_day(row) for _, row in tasks.iterrows()]
    today_iso = date.today().isoformat()

    def _attachment_users(task_id: int, task: dict[str, object]) -> list[str]:
        """附件使用人：优先实际采购明细/AI C 使用人，其次任务需求人。"""
        names: list[str] = []
        items = fetch_task_purchase_items(task_id)
        if not items.empty and "applicant" in items.columns:
            for value in items["applicant"].tolist():
                name = str(value or "").strip()
                if name and name not in names:
                    names.append(name)
        if not names:
            for value in re.split(r"[、,，;；]+", str(task.get("applicant") or "")):
                name = value.strip()
                if name and name not in names:
                    names.append(name)
        if "待确认" not in names:
            names.append("待确认")
        return names or ["待确认"]

    def render_archive_tab(task_id: int, task: dict[str, object]) -> None:
        archive_root = task.get("archive_root") or get_setting("archive_root_today", "")
        folder_path = str(task.get("folder_path") or "").strip()
        folder_name = str(task.get("folder_name") or suggested_folder_name(task))
        user_options = _attachment_users(task_id, task)

        st.markdown('<div class="task-section-title">本地归档</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="task-section-note">附件直接保存在任务文件夹中；上传时选择使用人，订单截图/付款凭证/发票会自动按“类型-使用人”命名。</div>',
            unsafe_allow_html=True,
        )

        st.markdown(
            (
                '<div class="task-folder-box">'
                f'<div class="task-folder-name">📁 {folder_name}</div>'
                f'<div class="task-folder-path">{folder_path or ("归档根目录：" + str(archive_root or "尚未设置"))}</div>'
                '</div>'
            ),
            unsafe_allow_html=True,
        )

        a1, a2, a3 = st.columns([1, 1, 1.15])
        with a1:
            if st.button("打开文件夹", key=f"open_folder_{task_id}", width="stretch", disabled=not bool(folder_path)):
                try:
                    open_folder(folder_path)
                except Exception as exc:
                    st.error(str(exc))

        with a2:
            if st.button("创建 / 修复", key=f"make_folder_{task_id}", width="stretch"):
                try:
                    folder = ensure_task_folder(task, str(archive_root or ""), folder_name)
                    update_task(task_id, archive_root=str(archive_root or ""), folder_name=folder_name, folder_path=str(folder))
                    st.success("任务文件夹已准备好。")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

        with a3:
            with st.popover("修改文件夹名称", width="stretch"):
                rename_value = st.text_input("文件夹名称", value=folder_name, key=f"folder_name_{task_id}")
                st.caption(f"建议名称：{suggested_folder_name(task)}")
                if st.button("保存并同步重命名", key=f"rename_folder_{task_id}", width="stretch", type="primary"):
                    try:
                        old_path = Path(folder_path) if folder_path else None
                        new_path = rename_task_folder(folder_path, str(archive_root or ""), rename_value)
                        # 同步已有附件的真实路径。
                        files_before = fetch_task_files(task_id)
                        if old_path is not None and not files_before.empty:
                            for _, fr in files_before.iterrows():
                                old_file = Path(str(fr.get("file_path") or ""))
                                try:
                                    relative = old_file.relative_to(old_path)
                                except ValueError:
                                    continue
                                update_task_file(
                                    int(fr["id"]),
                                    category=str(fr.get("category") or "其他"),
                                    saved_name=str(fr.get("saved_name") or old_file.name),
                                    file_path=str(new_path / relative),
                                    remark=str(fr.get("remark") or ""),
                                    user_name=str(fr.get("user_name") or ""),
                                )
                        update_task(task_id, archive_root=str(archive_root or ""), folder_name=rename_value, folder_path=str(new_path))
                        st.success("文件夹名称和附件路径已同步。")
                        st.rerun()
                    except Exception as exc:
                        st.error(str(exc))

        st.markdown('<div class="task-section-title" style="margin-top:16px">归档文件</div>', unsafe_allow_html=True)
        files = fetch_task_files(task_id)
        if files.empty:
            st.caption("还没有归档文件。")
        else:
            image_exts = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
            for _, file_row in files.iterrows():
                file_id = int(file_row["id"])
                category = str(file_row.get("category") or "其他")
                saved_name = str(file_row.get("saved_name") or Path(str(file_row.get("file_path") or "")).name)
                remark = str(file_row.get("remark") or "").strip()
                user_name = str(file_row.get("user_name") or "待确认").strip() or "待确认"
                file_path_value = str(file_row.get("file_path") or "")
                icon = "🧾" if category == "发票" else "🖼️" if Path(saved_name).suffix.lower() in image_exts else "📎"
                r1, r2, r3, r4 = st.columns([5.6, .9, .9, .9])
                with r1:
                    meta = f"{category} · 使用人：{user_name}" + (f" · {remark}" if remark else "")
                    st.markdown(
                        f'<div class="task-file-line"><div class="task-file-name">{icon} {saved_name}</div><div class="task-file-meta">{meta}</div></div>',
                        unsafe_allow_html=True,
                    )
                with r2:
                    if Path(saved_name).suffix.lower() in image_exts:
                        with st.popover("查看", width="stretch"):
                            if Path(file_path_value).exists():
                                st.image(file_path_value, caption=saved_name)
                            else:
                                st.warning("本地图片文件不存在。")
                    else:
                        st.button("查看", key=f"view_disabled_{file_id}", disabled=True, width="stretch")
                with r3:
                    with st.popover("编辑", width="stretch"):
                        old_category = category if category in FILE_CATEGORIES else "其他"
                        new_category = st.selectbox("文件类型", FILE_CATEGORIES, index=FILE_CATEGORIES.index(old_category), key=f"edit_file_cat_{file_id}")
                        current_user = user_name if user_name in user_options else "待确认"
                        new_user = st.selectbox("使用人", user_options, index=user_options.index(current_user), key=f"edit_file_user_{file_id}")
                        new_name = st.text_input("文件名", value=saved_name, key=f"edit_file_name_{file_id}")
                        new_remark = st.text_input("备注", value=remark, key=f"edit_file_remark_{file_id}", placeholder="支付人 / 票据说明 / 其他备注")
                        replacement = st.file_uploader("替换文件（可选）", key=f"replace_file_{file_id}")
                        if st.button("保存修改", key=f"save_file_edit_{file_id}", width="stretch", type="primary"):
                            try:
                                if replacement is not None:
                                    target = replace_attachment(
                                        file_path_value,
                                        str(task.get("folder_path") or ""),
                                        replacement.getvalue(),
                                        replacement.name,
                                        new_name,
                                    )
                                    original_name = replacement.name
                                else:
                                    target = rename_attachment(file_path_value, str(task.get("folder_path") or ""), new_name)
                                    original_name = None
                                update_task_file(
                                    file_id,
                                    category=new_category,
                                    saved_name=target.name,
                                    file_path=str(target),
                                    remark=new_remark,
                                    user_name=new_user,
                                    original_name=original_name,
                                )
                                st.success("附件已更新。")
                                st.rerun()
                            except Exception as exc:
                                st.error(str(exc))
                with r4:
                    with st.popover("删除", width="stretch"):
                        st.warning("确认后会同时删除本地真实文件。")
                        if st.button("确认删除", key=f"delete_file_{file_id}", width="stretch"):
                            try:
                                delete_attachment(file_path_value)
                                delete_task_file(file_id)
                                st.success("文件已删除。")
                                st.rerun()
                            except Exception as exc:
                                st.error(str(exc))

        st.write("")
        u1, u2 = st.columns(2)
        with u1:
            with st.popover("＋ 上传文件", width="stretch"):
                upload_category = st.selectbox("文件类型", FILE_CATEGORIES, key=f"upload_category_{task_id}")
                uploads = st.file_uploader("拖拽或选择文件", accept_multiple_files=True, key=f"files_{task_id}_{upload_category}")
                upload_meta: list[tuple[object, str, str, str]] = []
                if uploads:
                    for index, file in enumerate(uploads, start=1):
                        st.caption(f"原文件：{file.name}")
                        m1, m2 = st.columns(2)
                        use_user = m1.selectbox("使用人", user_options, key=f"upload_user_{task_id}_{upload_category}_{index}_{file.name}")
                        default_name = "" if upload_category == "其他" else f"{upload_category}-{use_user}"
                        desired = m2.text_input(
                            f"文件名 {index}",
                            value=default_name,
                            key=f"upload_name_{task_id}_{upload_category}_{index}_{file.name}",
                            placeholder="其他附件请自定义，例如：合同-张三",
                            help="不用填写扩展名；同名文件会自动追加 _2/_3。",
                        )
                        file_remark = st.text_input(
                            f"备注 {index}",
                            key=f"upload_remark_{task_id}_{upload_category}_{index}_{file.name}",
                            placeholder="选填",
                        )
                        upload_meta.append((file, desired, file_remark, use_user))

                    if st.button("保存文件", key=f"save_files_{task_id}_{upload_category}", width="stretch", type="primary"):
                        if not folder_path:
                            st.error("请先创建任务文件夹。")
                        else:
                            saved_count = 0
                            for file, desired, file_remark, use_user in upload_meta:
                                if upload_category == "其他" and not str(desired or "").strip():
                                    st.error("“其他”附件必须填写自定义文件名。")
                                    st.stop()
                                path = save_attachment(folder_path, upload_category, file.getvalue(), file.name, desired_name=desired)
                                add_task_file(task_id, upload_category, file.name, path.name, str(path), file_remark, use_user)
                                saved_count += 1
                            st.success(f"已保存 {saved_count} 个文件。")
                            st.rerun()

        with u2:
            with st.popover("⌘ 粘贴截图", width="stretch"):
                paste_category = st.selectbox("截图类型", FILE_CATEGORIES, key=f"paste_category_{task_id}")
                paste_user = st.selectbox("使用人", user_options, key=f"paste_user_{task_id}_{paste_category}")
                pasted = clipboard_image(key=f"clip_{task_id}_{paste_category}")
                if pasted:
                    decoded = decode_clipboard_image(pasted)
                    if decoded:
                        data, original_name = decoded
                        default_name = "" if paste_category == "其他" else f"{paste_category}-{paste_user}"
                        p1, p2 = st.columns(2)
                        paste_name = p1.text_input("文件名", value=default_name, key=f"paste_name_{task_id}_{paste_category}", placeholder="其他附件请自定义")
                        paste_remark = p2.text_input("备注", key=f"paste_remark_{task_id}_{paste_category}", placeholder="选填")
                        if st.button("保存截图", key=f"save_clip_{task_id}_{paste_category}", width="stretch", type="primary"):
                            if not folder_path:
                                st.error("请先创建任务文件夹。")
                            elif paste_category == "其他" and not str(paste_name or "").strip():
                                st.error("“其他”附件必须填写自定义文件名。")
                            else:
                                path = save_attachment(folder_path, paste_category, data, original_name, desired_name=paste_name)
                                add_task_file(task_id, paste_category, original_name, path.name, str(path), paste_remark, paste_user)
                                st.success("截图已归档。")
                                st.rerun()

    def render_actual_tab(task_id: int) -> None:
        st.markdown('<div class="task-section-title">实际采购明细</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="task-section-note">账号、公司账号、实际采购日期都可在这里修改；实际总价固定按“实际单价 × 账号数量”计算。确认后同步 AI台账C端，并自动回写采购台账的实际采购日期、订阅开始/结束日期。</div>',
            unsafe_allow_html=True,
        )

        purchase_items = fetch_task_purchase_items(task_id)
        if purchase_items.empty:
            st.warning("暂时没有识别到实际采购明细。")
            return

        needed = [
            "id", "applicant", "product_name", "package_type", "quantity", "duration",
            "account", "company_account", "actual_purchase_date",
            "currency", "unit_price", "total_price", "remark",
        ]
        for col in needed:
            if col not in purchase_items.columns:
                purchase_items[col] = ""

        actual_frame = purchase_items[needed].copy()
        qty_series = pd.to_numeric(actual_frame["quantity"], errors="coerce").fillna(1.0)
        unit_series = pd.to_numeric(actual_frame["unit_price"], errors="coerce")
        actual_frame["total_price"] = (unit_series * qty_series).round(2)
        # 新任务默认今天，用户可直接改成真实采购日期。
        actual_frame["actual_purchase_date"] = actual_frame["actual_purchase_date"].fillna("").astype(str)
        actual_frame.loc[actual_frame["actual_purchase_date"].str.strip() == "", "actual_purchase_date"] = date.today().isoformat()
        actual_frame["account"] = actual_frame["account"].fillna("待确认").replace("", "待确认")
        actual_frame["company_account"] = actual_frame["company_account"].fillna("待确认").replace("", "待确认")

        actual_frame = actual_frame.rename(columns={
            "applicant": "需求人",
            "product_name": "产品",
            "package_type": "套餐",
            "quantity": "账号数量",
            "duration": "期限",
            "account": "账号",
            "company_account": "是否公司账号",
            "actual_purchase_date": "实际采购日期",
            "currency": "币种",
            "unit_price": "实际单价",
            "total_price": "实际总价",
            "remark": "备注",
        }).set_index("id")

        editor_height = min(460, max(140, 40 * (len(actual_frame) + 2)))
        edited_actual = st.data_editor(
            actual_frame,
            hide_index=True,
            width="stretch",
            height=editor_height,
            num_rows="fixed",
            disabled=["需求人", "产品", "套餐", "账号数量", "期限", "实际总价"],
            column_config={
                "是否公司账号": st.column_config.SelectboxColumn(
                    "是否公司账号", options=COMPANY_ACCOUNT_OPTIONS, required=True,
                ),
                "币种": st.column_config.SelectboxColumn(
                    "币种", options=["待补充", "人民币", "美元"], required=True,
                ),
                "实际采购日期": st.column_config.TextColumn(
                    "实际采购日期", help="格式：YYYY-MM-DD，例如 2026-09-14",
                ),
                "实际单价": st.column_config.NumberColumn("实际单价", format="%.2f"),
                "实际总价": st.column_config.NumberColumn(
                    "实际总价", format="%.2f", help="自动计算：实际单价 × 账号数量",
                ),
            },
            key=f"task_actual_items_{task_id}",
        )
        st.caption("保存并确认后：实际采购日期会作为订阅开始日期；结束日期按期限自然月计算。")

        with st.popover("批量填写", width="content"):
            batch_currency = st.selectbox("币种", ["人民币", "美元"], key=f"batch_currency_{task_id}")
            batch_price = st.text_input("每账号实际单价", key=f"batch_price_{task_id}", placeholder="例如：20 或 105.99")
            if st.button("应用到全部明细", key=f"batch_apply_{task_id}", width="stretch", type="primary"):
                price = to_float(batch_price)
                if price is None:
                    st.error("请输入正确的单价。")
                else:
                    payload = []
                    current_items = fetch_task_purchase_items(task_id)
                    for _, item in current_items.iterrows():
                        payload.append({
                            "id": int(item["id"]),
                            "currency": batch_currency,
                            "unit_price": price,
                            "account": item.get("account") or "待确认",
                            "company_account": item.get("company_account") or "待确认",
                            "actual_purchase_date": item.get("actual_purchase_date") or date.today().isoformat(),
                            "remark": item.get("remark") or "",
                        })
                    update_task_purchase_items(payload, confirm=False)
                    st.success("已批量填入；尚未确认真实采购金额。")
                    st.rerun()

        confirmed_now = bool(
            not purchase_items.empty
            and purchase_items["confirmed"].fillna(0).astype(int).eq(1).all()
        )
        confirm_actual = st.checkbox(
            "确认以上内容为本次真实采购信息",
            value=confirmed_now,
            key=f"confirm_actual_items_{task_id}",
            help="确认并保存后才计入实际金额，并同步账号/公司账号/日期到相关台账。",
        )

        rates = purchase_items.set_index("id")["exchange_rate_snapshot"].to_dict()
        preview_usd = 0.0
        preview_cny = 0.0
        preview_rmb = 0.0
        for item_id, row in edited_actual.iterrows():
            currency = str(row.get("币种") or "").strip()
            unit_value = to_float(row.get("实际单价"))
            qty_value = to_float(row.get("账号数量")) or 1.0
            total_value = (unit_value * qty_value) if unit_value is not None else None
            if total_value is None:
                continue
            if currency == "美元":
                preview_usd += total_value
                rate = to_float(rates.get(item_id)) or to_float(get_setting("default_exchange_rate", "7.2")) or 7.2
                preview_rmb += total_value * rate
            elif currency == "人民币":
                preview_cny += total_value
                preview_rmb += total_value

        parts = []
        if preview_usd:
            parts.append(f"美元 <strong>${preview_usd:,.2f}</strong>")
        if preview_cny:
            parts.append(f"人民币 <strong>￥{preview_cny:,.2f}</strong>")
        if preview_usd or preview_cny:
            parts.append(f"折算人民币 <strong>￥{preview_rmb:,.2f}</strong>")
        else:
            parts.append("尚未填写实际采购金额")
        st.markdown(
            '<div class="task-money-inline"><strong>实际采购合计</strong><span>·</span>'
            + '<span> · </span>'.join(parts)
            + '</div>',
            unsafe_allow_html=True,
        )

        if st.button("保存实际采购明细", key=f"save_actual_{task_id}", type="primary", width="stretch"):
            try:
                detail_payload: list[dict[str, object]] = []
                for item_id, row in edited_actual.iterrows():
                    detail_payload.append({
                        "id": int(item_id),
                        "currency": row.get("币种"),
                        "unit_price": row.get("实际单价"),
                        "account": "待确认" if pd.isna(row.get("账号")) else str(row.get("账号") or "待确认"),
                        "company_account": "待确认" if pd.isna(row.get("是否公司账号")) else str(row.get("是否公司账号") or "待确认"),
                        "actual_purchase_date": "" if pd.isna(row.get("实际采购日期")) else str(row.get("实际采购日期") or "").strip(),
                        "remark": "" if pd.isna(row.get("备注")) else str(row.get("备注") or ""),
                    })
                update_task_purchase_items(detail_payload, confirm=confirm_actual)
                st.success("实际采购明细已保存；账号、公司账号和订阅日期已同步。")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

    def render_info_tab(task_id: int, task: dict[str, object]) -> None:
        st.markdown('<div class="task-section-title">任务信息与状态</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="task-section-note">状态由你手动维护，系统只做提醒；完成状态单独确认。</div>',
            unsafe_allow_html=True,
        )

        is_done = bool(task.get("completed")) or str(task.get("status") or "") == "已完成"
        completion_ok, completion_message = task_purchase_items_complete(task_id)
        current_status = "已完成" if is_done else str(task.get("status") or "待采购")

        files = fetch_task_files(task_id)
        has_invoice = bool(
            not files.empty
            and files["category"].fillna("").astype(str).eq("发票").any()
        )
        detail_rows = fetch_task_purchase_items(task_id)
        all_confirmed = bool(
            not detail_rows.empty
            and detail_rows["confirmed"].fillna(0).astype(int).eq(1).all()
        )
        if not is_done and current_status == "待采购":
            st.warning("系统提醒：该任务仍处于“待采购”，请根据实际进度手动更新状态。")
        elif not is_done and all_confirmed and not has_invoice and current_status != "缺发票":
            st.warning("系统提醒：实际采购信息已确认，但暂未发现发票附件；如确实缺票，可手动标记为“缺发票”。")
        if current_status == "异常":
            st.error("当前任务标记为“异常”，建议在任务备注中补充异常原因和处理进展。")

        with st.container(border=True):
            s1, s2 = st.columns([4.2, 1.35])
            with s1:
                if is_done:
                    completed_at = str(task.get("completed_at") or "").strip()
                    st.markdown('<div class="task-completion-title">✅ 已完成</div>', unsafe_allow_html=True)
                    st.markdown(
                        '<div class="task-completion-note">实际采购明细已经确认并计入实际金额统计。'
                        + (f' 完成时间：{completed_at}' if completed_at else '')
                        + '</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    title = "可以完成" if completion_ok else "待完成"
                    st.markdown(f'<div class="task-completion-title">○ {title}</div>', unsafe_allow_html=True)
                    st.markdown(
                        '<div class="task-completion-note">'
                        + ("实际采购明细已确认，点击右侧按钮即可完成任务。" if completion_ok else completion_message)
                        + '</div>',
                        unsafe_allow_html=True,
                    )
            with s2:
                st.write("")
                if is_done:
                    if st.button("↺ 重新打开任务", key=f"reopen_task_{task_id}", width="stretch"):
                        try:
                            update_task(task_id, status="待采购", completed=False)
                            st.success("任务已重新打开。")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))
                else:
                    if st.button(
                        "✓ 完成采购任务",
                        key=f"complete_task_{task_id}",
                        type="primary",
                        width="stretch",
                        disabled=not completion_ok,
                    ):
                        try:
                            update_task(task_id, status="已完成", completed=True)
                            st.success("采购任务已完成。")
                            st.rerun()
                        except Exception as exc:
                            st.error(str(exc))

        st.write("")
        current_task_no = str(task.get("task_no") or "")
        prefix_match = re.match(r"^(IT\d{8}-)(\d{2})$", current_task_no)
        if prefix_match:
            locked_prefix = prefix_match.group(1)
            seq_part = prefix_match.group(2)
        else:
            task_date = str(task.get("task_date") or date.today().isoformat()).replace("-", "")
            locked_prefix = f"IT{task_date}-"
            seq_part = "01"

        n1, n2, n3 = st.columns([1.45, .75, 1.25])
        n1.text_input("IT编号固定部分（不可修改）", value=locked_prefix, disabled=True, key=f"task_no_prefix_{task_id}")
        new_seq = n2.text_input("后两位", value=seq_part, max_chars=2, key=f"task_seq_{task_id}")
        if is_done:
            n3.text_input("状态", value="已完成", disabled=True, key=f"task_status_done_{task_id}")
            status = "已完成"
        else:
            status_options = [option for option in TASK_STATUS_OPTIONS if option != "已完成"]
            selected_status = current_status if current_status in status_options else "待采购"
            status = n3.selectbox(
                "状态",
                status_options,
                index=status_options.index(selected_status),
                key=f"task_status_{task_id}",
            )

        e1, e2 = st.columns(2)
        company = e1.text_input("公司主体", value=str(task.get("company_entity") or ""), key=f"task_company_{task_id}")
        applicant = e2.text_input("需求人", value=str(task.get("applicant") or ""), key=f"task_applicant_{task_id}")
        product = e1.text_input("产品", value=str(task.get("product_name") or ""), key=f"task_product_{task_id}")
        spec = e2.text_input("规格", value=str(task.get("spec_model") or ""), key=f"task_spec_{task_id}")
        quantity = e1.number_input("账户数量", min_value=1, value=max(1, int(task.get("quantity") or 1)), step=1, key=f"task_qty_{task_id}")
        duration = e2.text_input("期限", value=str(task.get("duration") or ""), key=f"task_duration_{task_id}")
        notes = st.text_area("任务备注", value=str(task.get("notes") or ""), key=f"task_notes_{task_id}", height=88)

        if st.button("保存任务信息", key=f"save_task_{task_id}", type="primary", width="stretch"):
            try:
                if not re.fullmatch(r"\d{2}", str(new_seq or "").strip()):
                    raise ValueError("IT编号后两位必须是2位数字，例如：05")
                if str(new_seq).strip() != seq_part:
                    saved_task_no = update_task_number(task_id, str(new_seq).strip())
                else:
                    saved_task_no = current_task_no
                update_task(
                    task_id,
                    status=status,
                    company_entity=company,
                    applicant=applicant,
                    product_name=product,
                    spec_model=spec,
                    quantity=quantity,
                    duration=duration,
                    notes=notes,
                )
                st.success(f"任务信息已保存｜IT编号：{saved_task_no}")
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

        st.write("")
        with st.popover("删除任务", width="content"):
            st.error("删除后会同步删除：采购任务、采购台账、AI台账C端、附件记录和本地任务文件夹。此操作不可恢复。")
            confirm_delete = st.checkbox("我已确认以上内容，确实要删除这个任务", key=f"del_confirm_{task_id}")
            if st.button("再次确认并永久删除", disabled=not confirm_delete, key=f"delete_task_{task_id}", width="stretch", type="primary"):
                try:
                    warning = delete_task(task_id)
                    if warning:
                        st.warning(warning)
                    else:
                        st.success("任务及关联台账、附件、本地文件夹已删除；当天剩余 IT 编号已重新连续排序。")
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

    def render_task_detail(task_id: int) -> None:
        task = get_task(task_id)
        if not task:
            return

        ensure_task_purchase_items(task_id)
        task = get_task(task_id) or task

        if task.get("folder_path"):
            try:
                cleanup_legacy_layout(Path(str(task["folder_path"])))
            except Exception:
                pass

        items = fetch_task_purchase_items(task_id)
        people_count = 0
        if not items.empty:
            people_count = len(
                {
                    str(value).strip()
                    for value in items["applicant"].tolist()
                    if str(value).strip()
                }
            )
        if people_count == 0:
            people_count = len(
                [name for name in re.split(r"[、,，;；]+", str(task.get("applicant") or "")) if name.strip()]
            )

        done = bool(task.get("completed")) or str(task.get("status") or "") == "已完成"
        status_class = "done" if done else ""
        status_text = "已完成" if done else str(task.get("status") or "待采购")
        folder_state = "已建档" if str(task.get("folder_path") or "").strip() else "未建档"

        st.markdown(
            (
                '<div class="task-mini-summary">'
                f'<span class="pill {status_class}">{status_text}</span>'
                f'<span class="pill">{people_count or 1}人</span>'
                f'<span class="pill">{int(task.get("quantity") or 1)}个账号</span>'
                f'<span class="pill">{folder_state}</span>'
                '</div>'
            ),
            unsafe_allow_html=True,
        )

        archive_tab, actual_tab, info_tab = st.tabs([
            "📁 本地归档",
            "💰 实际采购",
            "⚙️ 任务信息",
        ])
        with archive_tab:
            render_archive_tab(task_id, task)
        with actual_tab:
            render_actual_tab(task_id)
        with info_tab:
            render_info_tab(task_id, task)

    def render_task_toggle(row, done: bool) -> None:
        task_id = int(row["id"])
        state_key = f"task_detail_open_{task_id}"
        is_open = bool(st.session_state.get(state_key, False))
        arrow = "⌄" if is_open else "›"
        if st.button(
            f"{arrow} {task_title(row, done=done)}",
            key=f"toggle_task_{task_id}",
            width="stretch",
        ):
            st.session_state[state_key] = not is_open
            st.rerun()
        if is_open:
            with st.container(border=True):
                render_task_detail(task_id)

    day_list = sorted(
        tasks["_task_day"].dropna().unique().tolist(),
        reverse=True,
    )

    for day in day_list:
        day_tasks = tasks[tasks["_task_day"] == day].copy()
        completed_mask = day_tasks.apply(is_task_completed, axis=1)
        pending_tasks = day_tasks[~completed_mask]
        completed_tasks = day_tasks[completed_mask]

        try:
            date_obj = pd.Timestamp(day)
            weekday = "一二三四五六日"[date_obj.weekday()]
            day_label = f"{date_obj.month:02d}月{date_obj.day:02d}日 周{weekday}"
        except Exception:
            day_label = str(day)

        day_state_key = f"task_day_open_{day}"
        if day_state_key not in st.session_state:
            st.session_state[day_state_key] = day == today_iso
        day_is_open = bool(st.session_state[day_state_key])
        arrow = "⌄" if day_is_open else "›"
        pending_status_count = pending_tasks["status"].fillna("待采购").astype(str).value_counts().to_dict()
        header = (
            f"{arrow}  {day_label}"
            f"　·　待采购 {pending_status_count.get('待采购', 0)}"
            f"　·　采购中 {pending_status_count.get('采购中', 0)}"
            f"　·　缺发票 {pending_status_count.get('缺发票', 0)}"
            f"　·　异常 {pending_status_count.get('异常', 0)}"
            f"　·　已完成 {len(completed_tasks)}"
        )
        if st.button(
            header,
            key=f"toggle_day_{day}",
            width="stretch",
        ):
            st.session_state[day_state_key] = not day_is_open
            st.rerun()

        if not day_is_open:
            continue

        if not pending_tasks.empty:
            st.markdown("#### 待处理")
            for _, row in pending_tasks.iterrows():
                render_task_toggle(row, done=False)
        else:
            st.caption("本日暂无待处理任务。")

        if not completed_tasks.empty:
            st.markdown(
                f'<div class="task-done-heading">已完成 · {len(completed_tasks)} 项</div>',
                unsafe_allow_html=True,
            )
            for _, row in completed_tasks.iterrows():
                render_task_toggle(row, done=True)

        st.write("")


# --------------------------- 每日待办 ---------------------------
def _page_todos_v271() -> None:
    st.title("每日待办")
    st.caption("按周安排工作，把今天真正要做的事情留在页面上。")

    # =========================================================
    # 页面样式
    # =========================================================
    st.markdown(
        """
        <style>

        /* -------------------------
           待办 checkbox 放大
        ------------------------- */
        div[data-testid="stCheckbox"] input[type="checkbox"] {
            transform: scale(1.28);
            transform-origin: center;
        }

        div[data-testid="stCheckbox"] label {
            font-size: 16px !important;
            font-weight: 500;
            color: #393431;
        }

        /* -------------------------
           日期区间文字
        ------------------------- */
        .todo-week-range {
            font-size: 17px;
            font-weight: 650;
            color: #3f3a37;
            margin: 4px 0 14px 0;
            letter-spacing: 0.2px;
        }

        /* -------------------------
           当天标题
        ------------------------- */
        .todo-day-title {
            font-size: 25px;
            font-weight: 720;
            color: #373230;
            margin-top: 22px;
            margin-bottom: 2px;
        }

        .todo-day-subtitle {
            font-size: 14px;
            color: #9a928d;
            margin-bottom: 14px;
        }

        /* -------------------------
           单条待办备注
        ------------------------- */
        .todo-note {
            margin-top: -7px;
            margin-left: 39px;
            margin-bottom: 8px;
            color: #9a928d;
            font-size: 13px;
            line-height: 1.5;
        }

        /* -------------------------
           优先级
        ------------------------- */
        .todo-priority-important {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 999px;
            background: #f4e7da;
            color: #91694c;
            font-size: 12px;
            margin-left: 8px;
        }

        .todo-priority-urgent {
            display: inline-block;
            padding: 2px 8px;
            border-radius: 999px;
            background: #f2dddd;
            color: #955d59;
            font-size: 12px;
            margin-left: 8px;
        }

        /* -------------------------
           已完成文字
        ------------------------- */
        .todo-completed-note {
            color: #aaa29d;
            font-size: 13px;
            margin-left: 39px;
            margin-top: -7px;
        }

        </style>
        """,
        unsafe_allow_html=True,
    )

    # =========================================================
    # 当前查看周
    # =========================================================
    if "todo_anchor_date" not in st.session_state:
        st.session_state["todo_anchor_date"] = date.today()

    anchor = st.session_state["todo_anchor_date"]

    if isinstance(anchor, pd.Timestamp):
        anchor = anchor.date()

    start, end = week_bounds(anchor)

    # =========================================================
    # 周切换
    # =========================================================
    top1, top2, top3, top4 = st.columns(
        [1.1, 1.1, 1.1, 5]
    )

    with top1:
        if st.button(
            "← 上周",
            key="todo_prev_week",
            width="stretch",
        ):
            st.session_state["todo_anchor_date"] = (
                anchor - timedelta(days=7)
            )
            st.session_state.pop(
                "todo_selected_date",
                None,
            )
            st.rerun()

    with top2:
        if st.button(
            "本周",
            key="todo_this_week",
            width="stretch",
        ):
            st.session_state["todo_anchor_date"] = (
                date.today()
            )
            st.session_state["todo_selected_date"] = (
                date.today().isoformat()
            )
            st.rerun()

    with top3:
        if st.button(
            "下周 →",
            key="todo_next_week",
            width="stretch",
        ):
            st.session_state["todo_anchor_date"] = (
                anchor + timedelta(days=7)
            )
            st.session_state.pop(
                "todo_selected_date",
                None,
            )
            st.rerun()

    with top4:
        picked_anchor = st.date_input(
            "跳转日期",
            value=anchor,
            key="todo_week_picker",
            label_visibility="collapsed",
        )

        if picked_anchor != anchor:
            st.session_state["todo_anchor_date"] = (
                picked_anchor
            )
            st.session_state.pop(
                "todo_selected_date",
                None,
            )
            st.rerun()

    st.markdown(
        (
            '<div class="todo-week-range">'
            f"{start.strftime('%Y.%m.%d')}"
            " — "
            f"{end.strftime('%m.%d')}"
            "</div>"
        ),
        unsafe_allow_html=True,
    )

    # =========================================================
    # 读取本周待办
    # =========================================================
    todos = fetch_todos(
        start.isoformat(),
        end.isoformat(),
    )

    # =========================================================
    # 当前选中日期
    # 默认：
    # - 今天在本周 -> 今天
    # - 否则 -> 周一
    # =========================================================
    if "todo_selected_date" not in st.session_state:
        if start <= date.today() <= end:
            st.session_state[
                "todo_selected_date"
            ] = date.today().isoformat()
        else:
            st.session_state[
                "todo_selected_date"
            ] = start.isoformat()

    selected_day = st.session_state[
        "todo_selected_date"
    ]

    # =========================================================
    # 日期导航
    # =========================================================
    weekday_names = [
        "周一",
        "周二",
        "周三",
        "周四",
        "周五",
        "周六",
        "周日",
    ]

    date_columns = st.columns(7)

    for i in range(7):
        current_day = start + timedelta(days=i)
        current_iso = current_day.isoformat()

        # 统计当天未完成数量
        if todos.empty:
            pending_count = 0
        else:
            day_rows = todos[
                todos["todo_date"] == current_iso
            ]

            if day_rows.empty:
                pending_count = 0
            else:
                pending_count = int(
                    (
                        day_rows["completed"]
                        .fillna(0)
                        .astype(int)
                        == 0
                    ).sum()
                )

        is_selected = (
            current_iso == selected_day
        )

        button_label = (
            f"{current_day.strftime('%m/%d')}\n"
            f"{weekday_names[i]}"
        )

        if pending_count > 0:
            button_label += f"\n{pending_count}项"

        with date_columns[i]:
            if st.button(
                button_label,
                key=f"todo_day_{current_iso}",
                type=(
                    "primary"
                    if is_selected
                    else "secondary"
                ),
                width="stretch",
            ):
                st.session_state[
                    "todo_selected_date"
                ] = current_iso
                st.rerun()

    # =========================================================
    # 当前选中日期
    # =========================================================
    selected_date_obj = pd.to_datetime(
        selected_day
    ).date()

    selected_weekday = weekday_names[
        selected_date_obj.weekday()
    ]

    if todos.empty:
        day_rows = todos
    else:
        day_rows = todos[
            todos["todo_date"] == selected_day
        ].copy()

    if day_rows.empty:
        pending_rows = day_rows
        completed_rows = day_rows
    else:
        pending_rows = day_rows[
            day_rows["completed"]
            .fillna(0)
            .astype(int)
            == 0
        ]

        completed_rows = day_rows[
            day_rows["completed"]
            .fillna(0)
            .astype(int)
            == 1
        ]

    st.markdown(
        (
            '<div class="todo-day-title">'
            f"{selected_date_obj.month:02d}月"
            f"{selected_date_obj.day:02d}日 "
            f"{selected_weekday}"
            "</div>"
        ),
        unsafe_allow_html=True,
    )

    st.markdown(
        (
            '<div class="todo-day-subtitle">'
            f"待完成 {len(pending_rows)} 项"
            f"　·　已完成 {len(completed_rows)} 项"
            "</div>"
        ),
        unsafe_allow_html=True,
    )

    # =========================================================
    # 新增待办
    # 不再常驻显示大表单
    # =========================================================
    with st.popover(
        "＋ 新增待办",
        width="content",
    ):
        st.markdown("#### 新增待办")

        title = st.text_input(
            "待办事项",
            key=f"new_todo_title_{selected_day}",
            placeholder="今天准备完成什么？",
        )

        todo_day = st.date_input(
            "日期",
            value=selected_date_obj,
            key=f"new_todo_date_{selected_day}",
        )

        priority = st.selectbox(
            "优先级",
            TODO_PRIORITY_OPTIONS,
            key=f"new_todo_priority_{selected_day}",
        )

        notes = st.text_area(
            "备注",
            key=f"new_todo_notes_{selected_day}",
            placeholder="选填",
            height=80,
        )

        if st.button(
            "保存待办",
            type="primary",
            key=f"add_todo_{selected_day}",
            width="stretch",
        ):
            if not title.strip():
                st.warning(
                    "请输入待办事项。"
                )
            else:
                create_todo(
                    title.strip(),
                    todo_day.isoformat(),
                    priority,
                    notes.strip(),
                )
                st.rerun()

    st.write("")

    # =========================================================
    # 待处理任务
    # =========================================================
    if pending_rows.empty:
        st.info(
            "这一天还没有待办，可以轻松一点。"
        )

    else:
        for _, row in pending_rows.iterrows():
            tid = int(row["id"])

            c1, c2, c3 = st.columns(
                [7.2, 1, 1]
            )

            done = c1.checkbox(
                str(row["title"]),
                value=False,
                key=f"todo_done_{tid}",
            )

            if done:
                update_todo(
                    tid,
                    completed=True,
                )
                st.rerun()

            # 优先级只展示非“普通”
            priority_text = str(
                row.get("priority") or ""
            ).strip()

            if priority_text not in {
                "",
                "普通",
            }:
                if priority_text in {
                    "紧急",
                    "最高",
                }:
                    priority_class = (
                        "todo-priority-urgent"
                    )
                else:
                    priority_class = (
                        "todo-priority-important"
                    )

                c1.markdown(
                    (
                        f'<span class="{priority_class}">'
                        f"{priority_text}"
                        "</span>"
                    ),
                    unsafe_allow_html=True,
                )

            note_text = str(
                row.get("notes") or ""
            ).strip()

            if note_text:
                c1.markdown(
                    (
                        '<div class="todo-note">'
                        f"{note_text}"
                        "</div>"
                    ),
                    unsafe_allow_html=True,
                )

            # ---------------------------------------------
            # 编辑按钮
            # ---------------------------------------------
            with c2.popover(
                "编辑",
                width="stretch",
            ):
                st.markdown("##### 修改待办")

                new_title = st.text_input(
                    "事项",
                    value=str(
                        row["title"]
                    ),
                    key=f"todo_title_{tid}",
                )

                new_notes = st.text_area(
                    "备注",
                    value=str(
                        row.get("notes")
                        or ""
                    ),
                    key=f"todo_notes_{tid}",
                    height=80,
                )

                current_priority = str(
                    row.get("priority")
                    or ""
                )

                priority_index = (
                    TODO_PRIORITY_OPTIONS.index(
                        current_priority
                    )
                    if current_priority
                    in TODO_PRIORITY_OPTIONS
                    else 0
                )

                new_priority = st.selectbox(
                    "优先级",
                    TODO_PRIORITY_OPTIONS,
                    index=priority_index,
                    key=f"todo_pri_{tid}",
                )

                new_date = st.date_input(
                    "日期",
                    value=pd.to_datetime(
                        row["todo_date"]
                    ).date(),
                    key=f"todo_date_{tid}",
                )

                if st.button(
                    "保存修改",
                    type="primary",
                    key=f"todo_save_{tid}",
                    width="stretch",
                ):
                    if not new_title.strip():
                        st.warning(
                            "待办事项不能为空。"
                        )
                    else:
                        update_todo(
                            tid,
                            title=new_title.strip(),
                            notes=new_notes.strip(),
                            priority=new_priority,
                            todo_date=(
                                new_date.isoformat()
                            ),
                        )
                        st.rerun()

            # ---------------------------------------------
            # 删除
            # ---------------------------------------------
            if c3.button(
                "删除",
                key=f"todo_del_{tid}",
                width="stretch",
            ):
                delete_todo(tid)
                st.rerun()

            st.divider()

    # =========================================================
    # 已完成
    # =========================================================
    if not completed_rows.empty:
        with st.expander(
            f"✓ 已完成 {len(completed_rows)} 项",
            expanded=False,
        ):
            for _, row in completed_rows.iterrows():
                tid = int(row["id"])

                c1, c2, c3 = st.columns(
                    [7.2, 1, 1]
                )

                done = c1.checkbox(
                    str(row["title"]),
                    value=True,
                    key=f"todo_done_{tid}",
                )

                # 取消完成
                if not done:
                    update_todo(
                        tid,
                        completed=False,
                    )
                    st.rerun()

                note_text = str(
                    row.get("notes") or ""
                ).strip()

                if note_text:
                    c1.markdown(
                        (
                            '<div class="todo-completed-note">'
                            f"{note_text}"
                            "</div>"
                        ),
                        unsafe_allow_html=True,
                    )

                with c2.popover(
                    "编辑",
                    width="stretch",
                ):
                    st.markdown(
                        "##### 修改待办"
                    )

                    new_title = st.text_input(
                        "事项",
                        value=str(
                            row["title"]
                        ),
                        key=f"todo_title_{tid}",
                    )

                    new_notes = st.text_area(
                        "备注",
                        value=str(
                            row.get("notes")
                            or ""
                        ),
                        key=f"todo_notes_{tid}",
                        height=80,
                    )

                    current_priority = str(
                        row.get("priority")
                        or ""
                    )

                    priority_index = (
                        TODO_PRIORITY_OPTIONS.index(
                            current_priority
                        )
                        if current_priority
                        in TODO_PRIORITY_OPTIONS
                        else 0
                    )

                    new_priority = st.selectbox(
                        "优先级",
                        TODO_PRIORITY_OPTIONS,
                        index=priority_index,
                        key=f"todo_pri_{tid}",
                    )

                    new_date = st.date_input(
                        "日期",
                        value=pd.to_datetime(
                            row["todo_date"]
                        ).date(),
                        key=f"todo_date_{tid}",
                    )

                    if st.button(
                        "保存修改",
                        type="primary",
                        key=f"todo_save_{tid}",
                        width="stretch",
                    ):
                        if not new_title.strip():
                            st.warning(
                                "待办事项不能为空。"
                            )
                        else:
                            update_todo(
                                tid,
                                title=(
                                    new_title.strip()
                                ),
                                notes=(
                                    new_notes.strip()
                                ),
                                priority=(
                                    new_priority
                                ),
                                todo_date=(
                                    new_date.isoformat()
                                ),
                            )
                            st.rerun()

                if c3.button(
                    "删除",
                    key=f"todo_del_{tid}",
                    width="stretch",
                ):
                    delete_todo(tid)
                    st.rerun()

                    
# --------------------------- AI台账C端 ---------------------------
def _page_todos_v28_initial() -> None:
    """V2.8 待办：月历 -> 周 -> 日，支持时间段、跨日期和采购任务关联。"""
    st.title("待办日历")
    st.caption("先看月度安排，再进入某一周或某一天；跨日期事项会在相关日期每天显示。")

    if "todo_anchor_date" not in st.session_state:
        st.session_state["todo_anchor_date"] = date.today()
    if "todo_selected_date" not in st.session_state:
        st.session_state["todo_selected_date"] = date.today().isoformat()

    anchor = st.session_state["todo_anchor_date"]
    if isinstance(anchor, pd.Timestamp):
        anchor = anchor.date()
    selected_iso = str(st.session_state["todo_selected_date"])
    selected_date = pd.to_datetime(selected_iso).date()

    def active_on(row: pd.Series, day_iso: str) -> bool:
        start_value = str(row.get("start_date") or row.get("todo_date") or "")[:10]
        end_value = str(row.get("end_date") or start_value)[:10]
        return bool(start_value and start_value <= day_iso <= (end_value or start_value))

    def task_options() -> tuple[list[str], dict[str, int | None]]:
        frame = fetch_tasks()
        labels = ["不关联采购任务"]
        mapping: dict[str, int | None] = {labels[0]: None}
        if not frame.empty:
            for _, task_row in frame.sort_values(["task_date", "id"], ascending=[False, False]).iterrows():
                label = f"{task_row.get('task_no') or '未编号'}｜{task_row.get('product_name') or '待补充产品'}｜{task_row.get('applicant') or '待补充使用人'}"
                labels.append(label)
                mapping[label] = int(task_row["id"])
        return labels, mapping

    labels, task_map = task_options()
    task_label_by_id = {value: key for key, value in task_map.items() if value is not None}

    nav1, nav2, nav3, nav4 = st.columns([1, 1, 1, 4])
    if nav1.button("← 上月", width="stretch"):
        first = anchor.replace(day=1)
        st.session_state["todo_anchor_date"] = (first - timedelta(days=1)).replace(day=1)
        st.rerun()
    if nav2.button("今天", width="stretch"):
        st.session_state["todo_anchor_date"] = date.today()
        st.session_state["todo_selected_date"] = date.today().isoformat()
        st.rerun()
    if nav3.button("下月 →", width="stretch"):
        first = anchor.replace(day=1)
        next_month = (first + timedelta(days=32)).replace(day=1)
        st.session_state["todo_anchor_date"] = next_month
        st.rerun()
    picked = nav4.date_input("跳转日期", value=anchor, label_visibility="collapsed")
    if picked != anchor:
        st.session_state["todo_anchor_date"] = picked
        st.session_state["todo_selected_date"] = picked.isoformat()
        st.rerun()

    month_first = anchor.replace(day=1)
    month_last = (month_first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    grid_start = month_first - timedelta(days=month_first.weekday())
    grid_end = month_last + timedelta(days=6 - month_last.weekday())
    todos = fetch_todos(grid_start.isoformat(), grid_end.isoformat())

    st.markdown(f"### {anchor.year}年{anchor.month}月")
    st.caption("月历中数字为当天未完成待办数量；点击日期进入当天详情。")
    header_cols = st.columns(7)
    for col, name in zip(header_cols, ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]):
        col.markdown(f"**{name}**")

    cursor = grid_start
    while cursor <= grid_end:
        week_cols = st.columns(7)
        for col in week_cols:
            day_iso = cursor.isoformat()
            if todos.empty:
                count = 0
            else:
                rows = todos[todos.apply(lambda row: active_on(row, day_iso), axis=1)]
                count = int((rows["completed"].fillna(0).astype(int) == 0).sum()) if not rows.empty else 0
            outside = cursor.month != anchor.month
            label = f"{cursor.day}" + (f"\n{count}项" if count else "")
            if cursor == date.today():
                label = "今天 " + label
            if col.button(label, key=f"month_day_{day_iso}", width="stretch", disabled=outside):
                st.session_state["todo_selected_date"] = day_iso
                st.session_state["todo_anchor_date"] = cursor
                st.rerun()
            cursor += timedelta(days=1)

    week_start, week_end = week_bounds(selected_date)
    week_todos = fetch_todos(week_start.isoformat(), week_end.isoformat())
    st.divider()
    st.markdown(f"### 本周｜{week_start.strftime('%m.%d')}—{week_end.strftime('%m.%d')}")
    week_cols = st.columns(7)
    weekdays = ["一", "二", "三", "四", "五", "六", "日"]
    for index, col in enumerate(week_cols):
        current = week_start + timedelta(days=index)
        current_iso = current.isoformat()
        count = 0 if week_todos.empty else int(sum(
            active_on(row, current_iso) and int(row.get("completed") or 0) == 0
            for _, row in week_todos.iterrows()
        ))
        if col.button(
            f"{current.strftime('%m/%d')}\n周{weekdays[index]}" + (f"\n{count}项" if count else ""),
            key=f"week_day_{current_iso}",
            type="primary" if current_iso == selected_iso else "secondary",
            width="stretch",
        ):
            st.session_state["todo_selected_date"] = current_iso
            st.session_state["todo_anchor_date"] = current
            st.rerun()

    selected_rows = fetch_todos(selected_iso, selected_iso)
    if not selected_rows.empty:
        selected_rows = selected_rows[selected_rows.apply(lambda row: active_on(row, selected_iso), axis=1)]

    st.markdown(f"### {selected_date.month:02d}月{selected_date.day:02d}日 待办")
    with st.popover("＋ 新增待办", width="stretch"):
        title = st.text_input("待办事项", placeholder="例如：上传付款凭证", key=f"v28_new_title_{selected_iso}")
        d1, d2 = st.columns(2)
        start_day = d1.date_input("开始日期", value=selected_date, key=f"v28_start_{selected_iso}")
        end_day = d2.date_input("结束日期", value=selected_date, key=f"v28_end_{selected_iso}")
        use_time = st.checkbox("设置时间段", key=f"v28_use_time_{selected_iso}")
        start_time_text = end_time_text = ""
        if use_time:
            t1, t2 = st.columns(2)
            start_time_text = t1.time_input("开始时间", value=datetime.strptime("09:00", "%H:%M").time(), key=f"v28_st_{selected_iso}").strftime("%H:%M")
            end_time_text = t2.time_input("结束时间", value=datetime.strptime("11:00", "%H:%M").time(), key=f"v28_et_{selected_iso}").strftime("%H:%M")
        priority = st.selectbox("优先级", TODO_PRIORITY_OPTIONS, key=f"v28_priority_{selected_iso}")
        linked_label = st.selectbox("关联采购任务", labels, key=f"v28_task_{selected_iso}")
        notes = st.text_area("备注", placeholder="选填", key=f"v28_notes_{selected_iso}")
        if st.button("保存待办", type="primary", width="stretch", key=f"v28_save_{selected_iso}"):
            if not title.strip():
                st.warning("请输入待办事项。")
            elif end_day < start_day:
                st.warning("结束日期不能早于开始日期。")
            elif use_time and end_time_text <= start_time_text:
                st.warning("结束时间必须晚于开始时间。")
            else:
                create_todo(
                    title.strip(), start_day.isoformat(), priority, notes.strip(),
                    end_date=end_day.isoformat(), start_time=start_time_text,
                    end_time=end_time_text, linked_task_id=task_map[linked_label],
                )
                st.success("待办已保存。")
                st.rerun()

    if selected_rows.empty:
        st.info("这一天还没有待办。")
    else:
        selected_rows = selected_rows.sort_values(["completed", "start_time", "id"], na_position="last")
        for _, row in selected_rows.iterrows():
            todo_id = int(row["id"])
            completed = bool(int(row.get("completed") or 0))
            start_value = str(row.get("start_date") or row.get("todo_date") or selected_iso)[:10]
            end_value = str(row.get("end_date") or start_value)[:10]
            time_text = ""
            if str(row.get("start_time") or ""):
                time_text = f"{row.get('start_time')}–{row.get('end_time') or '待定'} · "
            range_text = f"{start_value}—{end_value} · " if start_value != end_value else ""
            linked_id = row.get("linked_task_id")
            try:
                linked_id = int(linked_id) if not pd.isna(linked_id) else None
            except (TypeError, ValueError):
                linked_id = None
            linked_text = task_label_by_id.get(linked_id, "")

            with st.container(border=True):
                c1, c2, c3 = st.columns([7, 1, 1])
                checked = c1.checkbox(str(row["title"]), value=completed, key=f"v28_done_{todo_id}")
                if checked != completed:
                    update_todo(todo_id, completed=checked)
                    st.rerun()
                meta = f"{time_text}{range_text}{row.get('priority') or '普通'}"
                if linked_text:
                    meta += f" · 关联：{linked_text}"
                c1.caption(meta)
                if str(row.get("notes") or "").strip():
                    c1.write(str(row.get("notes")))
                with c2.popover("编辑", width="stretch"):
                    edit_title = st.text_input("事项", value=str(row["title"]), key=f"v28_edit_title_{todo_id}")
                    edit_start = st.date_input("开始日期", value=pd.to_datetime(start_value).date(), key=f"v28_edit_start_{todo_id}")
                    edit_end = st.date_input("结束日期", value=pd.to_datetime(end_value).date(), key=f"v28_edit_end_{todo_id}")
                    edit_start_time = st.text_input("开始时间", value=str(row.get("start_time") or ""), placeholder="09:00", key=f"v28_edit_st_{todo_id}")
                    edit_end_time = st.text_input("结束时间", value=str(row.get("end_time") or ""), placeholder="11:00", key=f"v28_edit_et_{todo_id}")
                    edit_priority = st.selectbox("优先级", TODO_PRIORITY_OPTIONS, index=TODO_PRIORITY_OPTIONS.index(str(row.get("priority") or "普通")) if str(row.get("priority") or "普通") in TODO_PRIORITY_OPTIONS else 0, key=f"v28_edit_pri_{todo_id}")
                    current_link = task_label_by_id.get(linked_id, labels[0])
                    edit_link = st.selectbox("关联采购任务", labels, index=labels.index(current_link) if current_link in labels else 0, key=f"v28_edit_task_{todo_id}")
                    edit_notes = st.text_area("备注", value=str(row.get("notes") or ""), key=f"v28_edit_notes_{todo_id}")
                    if st.button("保存修改", type="primary", width="stretch", key=f"v28_edit_save_{todo_id}"):
                        if not edit_title.strip() or edit_end < edit_start:
                            st.warning("请检查事项名称和日期范围。")
                        else:
                            update_todo(
                                todo_id, title=edit_title.strip(), start_date=edit_start.isoformat(),
                                end_date=edit_end.isoformat(), start_time=edit_start_time.strip(),
                                end_time=edit_end_time.strip(), priority=edit_priority,
                                linked_task_id=task_map[edit_link], notes=edit_notes.strip(),
                            )
                            st.rerun()
                if c3.button("删除", key=f"v28_delete_{todo_id}", width="stretch"):
                    delete_todo(todo_id)
                    st.rerun()


@st.fragment
def page_todos() -> None:
    """V2.8 月视图待办日历。"""
    st.markdown(
        """
        <style>
        .todo-head {display:flex;align-items:flex-end;justify-content:space-between;margin:0 0 12px}
        .todo-head h1 {font-size:30px;margin:0}.todo-head p{margin:4px 0 0;color:#8c817c;font-size:14px}
        .cal-weekday{text-align:center;color:#8f8681;font-size:13px;font-weight:650;padding:7px 0}
        div[class*="st-key-calday_"] button{height:92px!important;min-height:92px!important;width:100%!important;box-sizing:border-box!important;
          padding:8px 9px!important;border:0!important;border-top:1px solid #eee7e3!important;border-radius:6px!important;
          background:#fff!important;color:#463f3c!important;align-items:flex-start!important;justify-content:flex-start!important;
          box-shadow:none!important;overflow:hidden!important;transition:.12s ease!important}
        div[class*="st-key-calday_"] button:hover{background:#fff7f3!important;box-shadow:0 2px 10px rgba(83,60,49,.06)!important}
        div[class*="st-key-calday_"] button p{white-space:pre-line!important;text-align:left!important;font-size:11.5px!important;
          line-height:1.45!important;margin:0!important;color:inherit!important}
        .todo-summary{font-size:14px;color:#7e726d;margin:-5px 0 18px}.todo-section{font-size:16px;font-weight:700;margin:20px 0 8px}
        .todo-meta{font-size:12px;color:#8d827c}.status-pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:650}
        .status-pending{background:#e8f2ff;color:#3978b8}.status-doing{background:#fff0da;color:#b66b20}
        .status-done{background:#e6f5eb;color:#3d8559}.status-error{background:#fde9e8;color:#b34e49}
        .overdue-note{background:#fff0ef;color:#aa4d48;border-radius:10px;padding:8px 11px;font-size:13px;margin:8px 0}
        </style>
        """,
        unsafe_allow_html=True,
    )

    today = date.today()
    cutoff = today - timedelta(days=90)
    if "todo_anchor_date" not in st.session_state:
        st.session_state["todo_anchor_date"] = today
    if "todo_selected_date" not in st.session_state:
        st.session_state["todo_selected_date"] = today.isoformat()
    if "todo_load_history" not in st.session_state:
        st.session_state["todo_load_history"] = False

    def rerun_calendar() -> None:
        """日历交互只重跑当前片段；测试环境不支持时回退为普通重跑。"""
        try:
            st.rerun(scope="fragment")
        except Exception:
            st.rerun()

    anchor = st.session_state["todo_anchor_date"]
    if isinstance(anchor, pd.Timestamp):
        anchor = anchor.date()
    selected_date = pd.to_datetime(st.session_state["todo_selected_date"]).date()
    selected_iso = selected_date.isoformat()

    def active_on(row: pd.Series, day_iso: str) -> bool:
        start_value = str(row.get("start_date") or row.get("todo_date") or "")[:10]
        end_value = str(row.get("end_date") or start_value)[:10]
        return bool(start_value and start_value <= day_iso <= (end_value or start_value))

    def row_status(row: pd.Series) -> str:
        status = str(row.get("status") or "").strip()
        if status in TODO_STATUS_OPTIONS:
            return status
        return "已完成" if int(row.get("completed") or 0) else "待处理"

    def validate_time(value: str) -> bool:
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            return False
        return True

    recent_tasks = fetch_tasks(start_date=cutoff.isoformat())
    task_labels = ["不关联采购任务"]
    task_map: dict[str, int | None] = {task_labels[0]: None}
    if not recent_tasks.empty:
        for _, task_row in recent_tasks.sort_values(["task_date", "id"], ascending=[False, False]).iterrows():
            label = f"{task_row.get('task_no') or '未编号'}｜{task_row.get('product_name') or '待补充产品'}｜{task_row.get('applicant') or '待补充使用人'}"
            task_labels.append(label)
            task_map[label] = int(task_row["id"])
    task_label_by_id = {value: key for key, value in task_map.items() if value is not None}

    st.markdown('<div class="todo-head"><div><h1>待办日历</h1><p>这个月什么时候忙，今天有什么事，一眼看清。</p></div></div>', unsafe_allow_html=True)
    n1, n2, n3, spacer, add_col = st.columns([1, 1, 1, 4.7, 1.35])
    if n1.button("← 上月", width="stretch"):
        first = anchor.replace(day=1)
        st.session_state["todo_anchor_date"] = (first - timedelta(days=1)).replace(day=1)
        rerun_calendar()
    if n2.button("今天", width="stretch"):
        st.session_state["todo_anchor_date"] = today
        st.session_state["todo_selected_date"] = today.isoformat()
        rerun_calendar()
    if n3.button("下月 →", width="stretch"):
        st.session_state["todo_anchor_date"] = (anchor.replace(day=1) + timedelta(days=32)).replace(day=1)
        rerun_calendar()

    with add_col.popover("＋ 新增待办", width="stretch"):
        st.markdown("#### 新增待办")
        new_title = st.text_input("待办事项", placeholder="例如：制作内部验收单", key=f"cal_new_title_{selected_iso}")
        nd1, nd2 = st.columns(2)
        new_start = nd1.date_input("开始日期", value=selected_date, key=f"cal_new_start_{selected_iso}")
        new_end = nd2.date_input("结束日期", value=selected_date, key=f"cal_new_end_{selected_iso}")
        use_time = st.checkbox("设置时间段", key=f"cal_new_use_time_{selected_iso}")
        new_start_time = new_end_time = ""
        if use_time:
            nt1, nt2 = st.columns(2)
            new_start_time = nt1.text_input("开始时间", value="09:00", help="24小时制，格式 HH:mm", key=f"cal_new_st_{selected_iso}")
            new_end_time = nt2.text_input("结束时间", value="10:00", help="24小时制，格式 HH:mm", key=f"cal_new_et_{selected_iso}")
        nf1, nf2 = st.columns(2)
        new_priority = nf1.selectbox("优先级", TODO_PRIORITY_OPTIONS, key=f"cal_new_priority_{selected_iso}")
        new_status = nf2.selectbox("状态", TODO_STATUS_OPTIONS, key=f"cal_new_status_{selected_iso}")
        linked_label = st.selectbox("关联采购任务", task_labels, key=f"cal_new_task_{selected_iso}")
        new_notes = st.text_area("备注", placeholder="选填", height=80, key=f"cal_new_notes_{selected_iso}")
        if st.button("保存待办", type="primary", width="stretch", key=f"cal_new_save_{selected_iso}"):
            time_ok = not use_time or (validate_time(new_start_time) and validate_time(new_end_time) and new_end_time > new_start_time)
            if not new_title.strip():
                st.warning("请输入待办事项。")
            elif new_end < new_start:
                st.warning("结束日期不能早于开始日期。")
            elif not time_ok:
                st.warning("请输入有效的24小时制时间，例如 09:00–10:00，且结束时间要晚于开始时间。")
            else:
                create_todo(
                    new_title.strip(), new_start.isoformat(), new_priority, new_notes.strip(),
                    end_date=new_end.isoformat(), start_time=new_start_time if use_time else "",
                    end_time=new_end_time if use_time else "", linked_task_id=task_map[linked_label],
                    status=new_status,
                )
                rerun_calendar()

    month_first = anchor.replace(day=1)
    month_last = (month_first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    grid_start = month_first - timedelta(days=month_first.weekday())
    grid_end = month_last + timedelta(days=6 - month_last.weekday())
    history_locked = grid_end < cutoff and not st.session_state["todo_load_history"]
    if history_locked:
        month_todos = fetch_todos(cutoff.isoformat(), today.isoformat()).iloc[0:0]
    else:
        effective_start = grid_start if st.session_state["todo_load_history"] else max(grid_start, cutoff)
        month_todos = fetch_todos(effective_start.isoformat(), grid_end.isoformat())

    month_head_left, month_head_right = st.columns([5, 2])
    month_head_left.markdown(f"### {anchor.year}年{anchor.month}月")
    if history_locked:
        if month_head_right.button("加载90天前历史", width="stretch"):
            st.session_state["todo_load_history"] = True
            rerun_calendar()
    elif st.session_state["todo_load_history"] and month_last < cutoff:
        month_head_right.caption("已加载历史待办")

    weekday_cols = st.columns(7, gap="small")
    for col, label in zip(weekday_cols, ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]):
        col.markdown(f'<div class="cal-weekday">{label}</div>', unsafe_allow_html=True)

    outside_days = []
    cursor_for_style = grid_start
    while cursor_for_style <= grid_end:
        if cursor_for_style.month != anchor.month:
            outside_days.append(cursor_for_style.isoformat())
        cursor_for_style += timedelta(days=1)
    dynamic_calendar_css = [
        f'div[class*="st-key-calday_{value}"] button{{background:#faf9f8!important;color:#aaa19d!important}}'
        for value in outside_days
    ]
    dynamic_calendar_css.append(
        f'div[class*="st-key-calday_{today.isoformat()}"] button{{background:#fff1ec!important;font-weight:650!important}}'
    )
    dynamic_calendar_css.append(
        f'div[class*="st-key-calday_{selected_iso}"] button{{background:#fff7f4!important;box-shadow:inset 0 0 0 1.5px #df927d!important}}'
    )
    st.markdown(f"<style>{''.join(dynamic_calendar_css)}</style>", unsafe_allow_html=True)

    cursor = grid_start
    while cursor <= grid_end:
        row_cols = st.columns(7, gap="small")
        for col in row_cols:
            day_iso = cursor.isoformat()
            if month_todos.empty:
                day_rows = month_todos
            else:
                day_rows = month_todos[month_todos.apply(lambda item: active_on(item, day_iso), axis=1)]
            pending_count = 0
            done_count = 0
            pin_title = ""
            if not day_rows.empty:
                statuses = day_rows.apply(row_status, axis=1)
                done_count = int((statuses == "已完成").sum())
                pending_count = int((statuses != "已完成").sum())
                spanning = day_rows[
                    day_rows.apply(
                        lambda item: str(item.get("start_date") or item.get("todo_date") or "")[:10]
                        != str(item.get("end_date") or item.get("start_date") or item.get("todo_date") or "")[:10],
                        axis=1,
                    )
                ]
                if not spanning.empty:
                    pin_title = str(spanning.iloc[0].get("title") or "")
            label_lines = [f"{cursor.day}" + ("　今天" if cursor == today else "")]
            if pending_count:
                label_lines.append(f"🔵 待处理 {pending_count}")
            if done_count:
                label_lines.append(f"🟢 已完成 {done_count}")
            if pin_title:
                short_pin = pin_title if len(pin_title) <= 12 else pin_title[:11] + "…"
                label_lines.append(f"📌 {short_pin}")
            if col.button("\n".join(label_lines), key=f"calday_{day_iso}", width="stretch"):
                st.session_state["todo_selected_date"] = day_iso
                rerun_calendar()
            cursor += timedelta(days=1)

    recent_todos = fetch_todos(cutoff.isoformat(), today.isoformat())
    if not recent_todos.empty:
        overdue_rows = recent_todos[
            recent_todos.apply(
                lambda item: str(item.get("end_date") or item.get("todo_date") or "")[:10] < today.isoformat()
                and row_status(item) != "已完成",
                axis=1,
            )
        ]
    else:
        overdue_rows = recent_todos
    if not overdue_rows.empty:
        with st.expander(f"⚠ 逾期待办 {len(overdue_rows)} 项", expanded=False):
            for _, overdue_row in overdue_rows.sort_values(["end_date", "id"]).iterrows():
                linked_value = overdue_row.get("linked_task_id")
                try:
                    linked_value = int(linked_value) if not pd.isna(linked_value) else None
                except (TypeError, ValueError):
                    linked_value = None
                linked_note = task_label_by_id.get(linked_value, "")
                line = f"{overdue_row.get('end_date') or overdue_row.get('todo_date')}　{overdue_row.get('title')}"
                if linked_note:
                    line += f"　·　{linked_note}"
                st.markdown(f"- {line}")

    if selected_date < cutoff and not st.session_state["todo_load_history"]:
        selected_rows = fetch_todos(selected_iso, selected_iso).iloc[0:0]
    else:
        selected_rows = fetch_todos(selected_iso, selected_iso)
        if not selected_rows.empty:
            selected_rows = selected_rows[selected_rows.apply(lambda item: active_on(item, selected_iso), axis=1)]

    weekday_cn = "一二三四五六日"[selected_date.weekday()]
    st.markdown(f"## {selected_date.isoformat()} 周{weekday_cn}")
    if selected_date < cutoff and not st.session_state["todo_load_history"]:
        st.info("该日期超过最近90天范围，点击上方“加载90天前历史”后查看。")
        return

    if selected_rows.empty:
        st.caption("今天还没有待办。")
        return

    statuses = selected_rows.apply(row_status, axis=1)
    overdue_count = int(sum(
        str(row.get("end_date") or row.get("todo_date") or "")[:10] < today.isoformat()
        and row_status(row) != "已完成"
        for _, row in selected_rows.iterrows()
    ))
    pending_total = int((statuses != "已完成").sum())
    done_total = int((statuses == "已完成").sum())
    st.markdown(f'<div class="todo-summary">待处理 {pending_total}　·　已完成 {done_total}</div>', unsafe_allow_html=True)
    if overdue_count:
        st.markdown(f'<div class="overdue-note">⚠ 有 {overdue_count} 项待办已逾期，请优先处理。</div>', unsafe_allow_html=True)

    status_meta = {
        "待处理": ("待处理", "status-pending"),
        "进行中": ("进行中", "status-doing"),
        "已完成": ("已完成", "status-done"),
        "异常": ("异常", "status-error"),
    }

    def render_todo_row(row: pd.Series) -> None:
        todo_id = int(row["id"])
        status = row_status(row)
        completed = status == "已完成"
        start_value = str(row.get("start_date") or row.get("todo_date") or selected_iso)[:10]
        end_value = str(row.get("end_date") or start_value)[:10]
        start_time = str(row.get("start_time") or "")
        end_time = str(row.get("end_time") or "")
        linked_id = row.get("linked_task_id")
        try:
            linked_id = int(linked_id) if not pd.isna(linked_id) else None
        except (TypeError, ValueError):
            linked_id = None
        linked_text = task_label_by_id.get(linked_id, "")
        main, edit_col, delete_col = st.columns([7.7, 1, 1])
        checked = main.checkbox(str(row["title"]), value=completed, key=f"cal_done_{todo_id}")
        if checked != completed:
            update_todo(todo_id, status="已完成" if checked else "待处理")
            rerun_calendar()
        pill_label, pill_class = status_meta[status]
        meta_parts = []
        if start_time:
            meta_parts.append(f"{start_time}–{end_time or '待定'}")
        if start_value != end_value:
            meta_parts.append(f"{start_value}—{end_value}")
        meta_parts.append(str(row.get("priority") or "普通"))
        if linked_text:
            meta_parts.append(f"关联：{linked_text}")
        main.markdown(
            f'<span class="status-pill {pill_class}">{pill_label}</span> '
            f'<span class="todo-meta">{"　·　".join(meta_parts)}</span>',
            unsafe_allow_html=True,
        )
        if str(row.get("notes") or "").strip():
            main.caption(str(row.get("notes")))
        with edit_col.popover("编辑", width="stretch"):
            edit_title = st.text_input("待办事项", value=str(row["title"]), key=f"cal_edit_title_{todo_id}")
            ed1, ed2 = st.columns(2)
            edit_start = ed1.date_input("开始日期", value=pd.to_datetime(start_value).date(), key=f"cal_edit_start_{todo_id}")
            edit_end = ed2.date_input("结束日期", value=pd.to_datetime(end_value).date(), key=f"cal_edit_end_{todo_id}")
            has_time = st.checkbox("设置时间段", value=bool(start_time), key=f"cal_edit_use_time_{todo_id}")
            edit_start_time = edit_end_time = ""
            if has_time:
                et1, et2 = st.columns(2)
                edit_start_time = et1.text_input("开始时间", value=start_time or "09:00", key=f"cal_edit_st_{todo_id}")
                edit_end_time = et2.text_input("结束时间", value=end_time or "10:00", key=f"cal_edit_et_{todo_id}")
            ef1, ef2 = st.columns(2)
            current_priority = str(row.get("priority") or "普通")
            edit_priority = ef1.selectbox("优先级", TODO_PRIORITY_OPTIONS, index=TODO_PRIORITY_OPTIONS.index(current_priority) if current_priority in TODO_PRIORITY_OPTIONS else 0, key=f"cal_edit_pri_{todo_id}")
            edit_status = ef2.selectbox("状态", TODO_STATUS_OPTIONS, index=TODO_STATUS_OPTIONS.index(status), key=f"cal_edit_status_{todo_id}")
            current_link = task_label_by_id.get(linked_id, task_labels[0])
            edit_link = st.selectbox("关联采购任务", task_labels, index=task_labels.index(current_link) if current_link in task_labels else 0, key=f"cal_edit_task_{todo_id}")
            edit_notes = st.text_area("备注", value=str(row.get("notes") or ""), height=80, key=f"cal_edit_notes_{todo_id}")
            if st.button("保存修改", type="primary", width="stretch", key=f"cal_edit_save_{todo_id}"):
                time_ok = not has_time or (validate_time(edit_start_time) and validate_time(edit_end_time) and edit_end_time > edit_start_time)
                if not edit_title.strip() or edit_end < edit_start:
                    st.warning("请检查事项名称和日期范围。")
                elif not time_ok:
                    st.warning("时间需使用24小时制 HH:mm，且结束时间要晚于开始时间。")
                else:
                    update_todo(
                        todo_id, title=edit_title.strip(), start_date=edit_start.isoformat(), end_date=edit_end.isoformat(),
                        start_time=edit_start_time if has_time else "", end_time=edit_end_time if has_time else "",
                        priority=edit_priority, status=edit_status, linked_task_id=task_map[edit_link], notes=edit_notes.strip(),
                    )
                    rerun_calendar()
        if delete_col.button("删除", key=f"cal_delete_{todo_id}", width="stretch"):
            delete_todo(todo_id)
            rerun_calendar()
        st.divider()

    for section_status in ["待处理", "进行中", "异常", "已完成"]:
        section_rows = selected_rows[selected_rows.apply(row_status, axis=1) == section_status]
        if section_rows.empty:
            continue
        label = "待处理" if section_status == "待处理" else section_status
        st.markdown(f'<div class="todo-section">{label} · {len(section_rows)}</div>', unsafe_allow_html=True)
        section_rows = section_rows.sort_values(["start_time", "id"], na_position="last")
        for _, todo_row in section_rows.iterrows():
            render_todo_row(todo_row)


def page_ai_c() -> None:
    st.title("AI台账C端")
    st.caption("币种、单价、总价以【采购任务 → 实际采购明细】为最终来源；请在采购任务中修改实际金额。")
    frame=fetch_ai_c_rows()
    if frame.empty: st.info("暂无AI台账C端记录。只要在 OA 页面确认保存并创建采购任务，就会同步登记；多人会逐人拆分。") ; return
    available=sorted([x for x in frame["record_date"].fillna("").astype(str).unique() if x], reverse=True); dates=st.multiselect("录入日期（可多选）",available,placeholder="不选择代表全部日期")
    filtered=frame[frame["record_date"].isin(dates)].copy() if dates else frame.copy()
    rename={"approval_flow":"审批流","company_entity":"公司主体","application_department":"申请部门","application_group":"申请组","job_title":"岗位","applicant":"申请人","purchase_detail":"采购详情","ai_name":"AI软件/模型名称","package_type":"套餐/会员类型","account_quantity":"账号数量","subscription_type":"订阅/充值类型","account":"账号","company_account":"公司账号（是/否）","currency":"币种","unit_price":"单价（元）","total_price":"总价（元）","payment_date":"付款日期","remark":"备注","purchaser":"采购人","invoice_status":"开票情况"}
    editor=filtered[["id"]+list(rename)].rename(columns=rename).set_index("id"); editor.insert(0,"序号",range(1,len(editor)+1))
    edited=st.data_editor(
        editor,
        width="stretch",
        hide_index=True,
        num_rows="fixed",
        disabled=["序号", "币种", "单价（元）", "总价（元）"],
        height=520,
    )
    a,b=st.columns(2)
    with a:
        if st.button("保存AI台账修改",type="primary"):
            reverse={v:k for k,v in rename.items()}; payload=[]
            for rid,row in edited.iterrows():
                item={"id":int(rid)}; item.update({ui:row.get(ui) for ui in AI_C_COLUMNS if ui!="序号"}); payload.append(item)
            update_ai_c_rows(payload); st.success("已保存。"); st.rerun()
    with b:
        st.download_button(
            "按当前日期筛选导出",
            export_ai_c_excel(filtered),
            file_name=build_export_filename("AI台账C端", dates),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )


# --------------------------- 采购台账 ---------------------------
def page_ledger() -> None:
    st.title("采购台账"); records=fetch_records()
    if records.empty: st.info("暂无采购台账数据。") ; return
    available=sorted([x for x in records["record_date"].fillna("").astype(str).unique() if x],reverse=True); dates=st.multiselect("录入日期（可多选）",available,placeholder="不选择代表全部日期",key="ledger_dates")
    filtered=records[records["record_date"].isin(dates)].copy() if dates else records.copy()
    keyword=st.text_input("快速搜索",placeholder="审批单号、申请人、产品、供应商")
    if keyword.strip():
        mask=pd.Series(False,index=filtered.index)
        for col in ["approval_no","applicant","item_name","supplier_name","purchase_project"]:
            mask |= filtered[col].fillna("").astype(str).str.contains(keyword.strip(),case=False,regex=False)
        filtered=filtered[mask]
    ui_map={internal:ui for internal,ui in LEDGER_COLUMNS}; reverse={ui:internal for internal,ui in LEDGER_COLUMNS}; cols=[c for c,_ in LEDGER_COLUMNS if c in filtered.columns]
    editor=filtered[["id"]+cols].rename(columns=ui_map).set_index("id")
    edited=st.data_editor(editor,use_container_width=True,hide_index=True,num_rows="fixed",disabled=["记录ID"],height=520)
    a,b=st.columns(2)
    with a:
        if st.button("保存表格修改",type="primary"):
            payload=[]
            for rid,row in edited.iterrows():
                item={"id":int(rid)}
                for ui,val in row.items(): item[reverse.get(ui,ui)] = None if pd.isna(val) else val
                # 修改台账后同步重生成采购文本。
                # 单方案记录以当前表格字段为准，避免旧 subscription_items_json
                # 继续覆盖用户刚刚修改的产品、数量、周期或金额。
                current = get_record(int(rid)) or {}
                current.update(item)
                try:
                    plan_items = json.loads(str(current.get("subscription_items_json") or "[]"))
                except json.JSONDecodeError:
                    plan_items = []
                if not isinstance(plan_items, list):
                    plan_items = []
                if len(plan_items) <= 1:
                    # 采购台账“物品名称”现在是两行固定模板，不能直接拿它当采购文本产品名。
                    linked_task = find_task_by_ledger_record(int(rid))
                    product_for_text = str((linked_task or {}).get("product_name") or "").strip()
                    if not product_for_text:
                        first_line = str(current.get("item_name") or "").splitlines()[0]
                        product_for_text = first_line.replace("产品：", "", 1).strip()
                        product_for_text = re.sub(r"\s+\d+(?:\.\d+)?个账号$", "", product_for_text)
                        if product_for_text.endswith("会员"):
                            product_for_text = product_for_text[:-2]
                    current["subscription_items_json"] = json.dumps(
                        [{
                            "item_name": product_for_text,
                            "quantity": current.get("quantity"),
                            "unit": current.get("unit"),
                            "duration": current.get("duration"),
                            "currency": current.get("currency"),
                            "unit_price_original": current.get("unit_price_original"),
                            "total_price_original": current.get("total_price_original"),
                            "unit_price_suffix": current.get("unit_price_suffix"),
                            "purchase_link": current.get("purchase_link"),
                        }],
                        ensure_ascii=False,
                    )
                current["subscription_items_json"] = current.get("subscription_items_json") or "[]"
                text = generate_procurement_text(current)
                item["generated_text"] = text
                payload.append(item)
            update_records(payload); st.success("台账与对应采购文本已同步保存。"); st.rerun()
    with b:
        st.download_button(
            "导出当前筛选结果",
            export_records_to_excel(filtered),
            file_name=build_export_filename("采购台账", dates),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    st.subheader("记录详情 / 删除")
    if not filtered.empty:
        opts={int(r["id"]):f"记录ID {int(r['daily_sequence'] or 0)}｜{r['item_name'] or '无产品'}｜{r['applicant'] or '无申请人'}" for _,r in filtered.iterrows()}; rid=st.selectbox("选择记录",list(opts),format_func=lambda x:opts[x]); rec=get_record(rid)
        if rec: st.code(rec.get("generated_text") or "暂无采购文本",language=None)
        confirm=st.checkbox("确认删除该记录（会同步删除关联采购任务和AI台账C端；不会删除本地文件夹）",key=f"ledger_del_confirm_{rid}")
        if st.button("删除记录",disabled=not confirm): delete_record(rid); st.rerun()


# --------------------------- 数据看板 ---------------------------
def page_dashboard() -> None:
    st.title("数据看板")
    records = fetch_records()
    tasks = fetch_tasks()

    today = pd.Timestamp.now().normalize()
    month = today.to_period("M")

    if records.empty:
        today_oa_count = 0
        today_oa_amount = 0.0
        daily_oa = pd.DataFrame()
    else:
        records = records.copy()
        records["date_dt"] = pd.to_datetime(records["record_date"], errors="coerce")
        records["amount"] = pd.to_numeric(records["total_price_rmb"], errors="coerce").fillna(0)
        today_mask = records["date_dt"] == today
        today_oa_count = int(today_mask.sum())
        today_oa_amount = float(records.loc[today_mask, "amount"].sum())
        daily_oa = (
            records.dropna(subset=["date_dt"])
            .groupby(records["date_dt"].dt.date)
            .agg(OA数量=("id", "size"), OA生成金额=("amount", "sum"))
        )

    if tasks.empty:
        today_actual_amount = 0.0
        month_actual_amount = 0.0
        daily_actual = pd.DataFrame(columns=["实际采购金额"])
    else:
        tasks = tasks.copy()
        tasks["task_date_dt"] = pd.to_datetime(tasks["task_date"], errors="coerce")
        tasks["actual_amount"] = pd.to_numeric(
            tasks.get("actual_purchase_amount_rmb", pd.Series(index=tasks.index, dtype=float)),
            errors="coerce",
        ).fillna(0)
        today_task_mask = tasks["task_date_dt"] == today
        month_task_mask = tasks["task_date_dt"].dt.to_period("M") == month
        today_actual_amount = float(tasks.loc[today_task_mask, "actual_amount"].sum())
        month_actual_amount = float(tasks.loc[month_task_mask, "actual_amount"].sum())
        daily_actual = (
            tasks.dropna(subset=["task_date_dt"])
            .groupby(tasks["task_date_dt"].dt.date)
            .agg(实际采购金额=("actual_amount", "sum"))
        )

    a, b, c, d = st.columns(4)
    a.metric("今日新增OA", today_oa_count)
    b.metric("本日采购金额", f"￥{today_oa_amount:,.2f}", help="按 OA填写生成时的金额统计")
    c.metric("本日采购金额【实际版】", f"￥{today_actual_amount:,.2f}", help="按采购任务逐人实际采购明细折算人民币统计")
    d.metric("本月采购金额", f"￥{month_actual_amount:,.2f}", help="按采购任务逐人实际采购明细折算人民币统计")

    c1, c2 = st.columns(2)
    if daily_oa.empty:
        c1.info("暂无 OA 日趋势数据。")
    else:
        c1.line_chart(daily_oa[["OA数量"]])

    amount_daily = daily_oa[["OA生成金额"]].copy() if not daily_oa.empty else pd.DataFrame()
    if not daily_actual.empty:
        amount_daily = amount_daily.join(daily_actual, how="outer") if not amount_daily.empty else daily_actual.copy()
    if amount_daily.empty:
        c2.info("暂无采购金额趋势数据。")
    else:
        c2.line_chart(amount_daily.fillna(0))
        c2.caption("OA生成金额＝OA填写生成金额；实际采购金额＝采购任务逐人实际采购明细折算人民币金额。")

    if records.empty:
        st.info("暂无采购台账数据。")
        return

    # 产品统计中，采购台账“物品名称”已改成固定两行模板，因此图表只取第一行产品名。
    def dashboard_product_name(value: object) -> str:
        raw = str(value or "").strip()
        first = raw.splitlines()[0] if raw else "未填写"
        return first.replace("产品：", "", 1).strip() or "未填写"

    records["统计部门"] = records["application_department"].apply(simplify_department)
    records["统计产品"] = records["item_name"].apply(dashboard_product_name)
    c3, c4 = st.columns(2)
    c3.bar_chart(records.groupby("统计部门")["amount"].sum().sort_values(ascending=False).head(15))
    c4.bar_chart(records["统计产品"].fillna("未填写").value_counts().head(15))
    st.caption("上面部门/产品/供应商分析仍按 OA填写生成金额统计；实际金额以顶部【实际版】指标为准。")
    st.caption("供应商数据来源：采购台账中的“供应商名称”字段。")
    sup = records[records["supplier_name"].fillna("").astype(str).str.strip() != ""]
    if sup.empty:
        st.info("暂无供应商数据。")
    else:
        st.bar_chart(sup.groupby("supplier_name")["amount"].sum().sort_values(ascending=False).head(15))


# --------------------------- 周报 ---------------------------
def page_weekly() -> None:
    st.title("周报")
    anchor = st.date_input("选择周", value=date.today(), key="weekly_anchor")
    start, end = week_bounds(anchor)
    records = fetch_records()
    tasks = fetch_tasks(start.isoformat(), end.isoformat())
    todos = fetch_todos(start.isoformat(), end.isoformat())

    week_records = (
        records[(records["record_date"] >= start.isoformat()) & (records["record_date"] <= end.isoformat())]
        if not records.empty else records
    )
    oa_amount = (
        pd.to_numeric(
            week_records.get("total_price_rmb", pd.Series(dtype=float)),
            errors="coerce",
        ).fillna(0).sum()
        if not week_records.empty else 0
    )
    actual_amount = (
        pd.to_numeric(
            tasks.get("actual_purchase_amount_rmb", pd.Series(dtype=float)),
            errors="coerce",
        ).fillna(0).sum()
        if not tasks.empty else 0
    )

    completed_tasks = [
        f"{r['task_no']} {r['product_name']} - {r['applicant']}"
        for _, r in tasks[tasks["completed"] == 1].iterrows()
    ] if not tasks.empty else []
    completed_todos = [
        str(r["title"])
        for _, r in todos[todos["completed"] == 1].iterrows()
    ] if not todos.empty else []
    unfinished = [
        f"{r['task_no']} {r['product_name']}"
        for _, r in tasks[tasks["completed"] == 0].iterrows()
    ] if not tasks.empty else []
    unfinished += [
        str(r["title"])
        for _, r in todos[todos["completed"] == 0].iterrows()
    ] if not todos.empty else []

    product_summary: list[str] = []
    department_summary: list[str] = []
    if not week_records.empty:
        product_names = week_records["item_name"].fillna("未填写").apply(
            lambda value: (
                str(value).splitlines()[0].replace("产品：", "", 1).strip()
                if str(value).strip() else "未填写"
            )
        )
        product_counts = product_names.value_counts().head(5)
        product_summary = [f"{name}：{int(count)}单" for name, count in product_counts.items()]

        week_records_for_dept = week_records.copy()
        week_records_for_dept["统计部门"] = week_records_for_dept["application_department"].apply(simplify_department)
        week_records_for_dept["金额"] = pd.to_numeric(week_records_for_dept["total_price_rmb"], errors="coerce").fillna(0)
        dept_amount = (
            week_records_for_dept.groupby("统计部门")["金额"]
            .sum()
            .sort_values(ascending=False)
            .head(5)
        )
        department_summary = [f"{name}：￥{value:,.2f}" for name, value in dept_amount.items()]

    summary = {
        "week_label": f"{start.isoformat()} - {end.isoformat()}",
        "oa_count": len(week_records),
        "amount": actual_amount,
        "oa_amount": oa_amount,
        "completed_tasks": completed_tasks,
        "completed_todos": completed_todos,
        "unfinished": unfinished,
        "product_summary": product_summary,
        "department_summary": department_summary,
    }
    default = build_weekly_report_text(summary)
    report = st.text_area(
        "周报内容（可直接修改）",
        value=default,
        height=560,
        key=f"weekly_text_{start}",
    )
    pdf = report_text_to_pdf(
        f"采购周报 {start.isoformat()} - {end.isoformat()}",
        report,
    )
    st.download_button(
        "导出 PDF 周报",
        pdf,
        file_name=f"采购周报_{start.isoformat()}_{end.isoformat()}.pdf",
        mime="application/pdf",
        type="primary",
    )


# --------------------------- 设置 ---------------------------
def page_settings() -> None:
    st.title("系统设置")
    st.subheader("今日采购归档目录")
    root=st.text_input("每天可以改成你当天要使用的文件夹",value=get_setting("archive_root_today",""),placeholder=r"例如：D:\采购归档\0901")
    if st.button("保存今日归档目录",type="primary"): save_setting("archive_root_today",root); st.success("已保存。之后新建采购任务会直接在这个目录下创建任务文件夹。")
    st.caption("任务文件夹格式：IT编号【公司主体】产品规格x个账户x个月-需求人；任务页可以手动修改并同步重命名真实文件夹。")
    st.divider(); st.subheader("基础设置")
    rate=st.text_input("默认美元汇率",value=get_setting("default_exchange_rate","7.2")); purchaser=st.text_input("默认采购人",value=get_setting("default_purchaser",""))
    if st.button("保存基础设置"): save_setting("default_exchange_rate",rate); save_setting("default_purchaser",purchaser); st.success("已保存。")
    st.divider(); st.subheader("固定价格")
    rules=fetch_price_rules(); frame=rules.rename(columns={"product_name":"产品","package_name":"套餐","months":"周期（月）","currency":"币种","price":"固定价格","purchase_link":"链接"})[["产品","套餐","周期（月）","币种","固定价格","链接"]]
    edited=st.data_editor(frame,use_container_width=True,hide_index=True,num_rows="dynamic",key="price_rules_editor")
    if st.button("保存固定价格表"): replace_price_rules(edited.to_dict(orient="records")); st.success("固定价格已保存。"); st.rerun()
    st.divider(); st.subheader("数据备份"); st.code(str(DB_PATH));
    if DB_PATH.exists(): st.download_button("下载 SQLite 数据库备份",DB_PATH.read_bytes(),file_name=f"procurement_backup_{today_text()}.db",mime="application/octet-stream")


# --------------------------- 导航 ---------------------------
page = render_sidebar_nav()
if page == "🏠 工作台首页":
    page_home()

elif page == "📝 OA填写生成":
    page_oa()

elif page == "✅ 采购任务":
    page_tasks()

elif page == "📅 待办日历":
    page_todos()

elif page == "👤 AI台账C端":
    page_ai_c()

elif page == "📒 采购台账":
    page_ledger()

elif page == "📈 数据看板":
    page_dashboard()

elif page == "📄 周报":
    page_weekly()

elif page == "⚙️ 系统设置":
    page_settings()

else:
    st.error(f"找不到页面：{page}")
