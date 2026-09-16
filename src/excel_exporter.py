"""Excel 导出。"""
from __future__ import annotations
from io import BytesIO
import pandas as pd
from src.constants import LEDGER_COLUMNS, AI_C_COLUMNS


def _xlsx_bytes(frame: pd.DataFrame, sheet_name: str, widths: dict[str, int] | None = None) -> bytes:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        frame.to_excel(writer, index=False, sheet_name=sheet_name)
        workbook = writer.book
        sheet = writer.sheets[sheet_name]
        header = workbook.add_format({"bold": True, "bg_color": "#F7E5DE", "border": 1, "align": "center", "valign": "vcenter", "text_wrap": True})
        cell = workbook.add_format({"border": 1, "valign": "vcenter", "text_wrap": True})
        for col_idx, col in enumerate(frame.columns):
            sheet.write(0, col_idx, col, header)
            sheet.set_column(col_idx, col_idx, (widths or {}).get(col, 16), cell)
        sheet.freeze_panes(1, 1)
        if len(frame):
            sheet.autofilter(0, 0, len(frame), len(frame.columns)-1)
        sheet.hide_gridlines(2)
    output.seek(0)
    return output.getvalue()


def export_records_to_excel(records: pd.DataFrame) -> bytes:
    """按用户固定采购台账模板导出。

    页面为了区分两个同名字段显示“采购类别（后）”，
    但导出 Excel 恢复原模板中的两个“采购类别”表头。
    """
    export_headers = []
    for internal, ui in LEDGER_COLUMNS:
        if ui == "记录ID":
            export_ui = "序号"
        elif ui == "采购类别（后）":
            export_ui = "采购类别"
        else:
            export_ui = ui
        export_headers.append((internal, export_ui))
    if records.empty:
        frame = pd.DataFrame(columns=[ui for _, ui in export_headers])
    else:
        series_list = []
        for internal, ui in export_headers:
            if internal in records.columns:
                series = records[internal].reset_index(drop=True).rename(ui)
            else:
                series = pd.Series([""] * len(records), name=ui)
            series_list.append(series)
        frame = pd.concat(series_list, axis=1)
    widths = {"物品名称": 35, "采购项目": 28, "申请部门": 30, "备注": 22, "钉钉审批单号": 24}
    return _xlsx_bytes(frame, "采购台账", widths)


def export_ai_c_excel(records: pd.DataFrame) -> bytes:
    if records.empty:
        frame = pd.DataFrame(columns=AI_C_COLUMNS)
    else:
        frame = records.copy()
        rename = {
            "approval_flow": "审批流", "company_entity": "公司主体", "application_department": "申请部门",
            "application_group": "申请组", "job_title": "岗位", "applicant": "申请人", "purchase_detail": "采购详情",
            "ai_name": "AI软件/模型名称", "package_type": "套餐/会员类型", "account_quantity": "账号数量",
            "subscription_type": "订阅/充值类型", "account": "账号", "company_account": "公司账号（是/否）",
            "currency": "币种", "unit_price": "单价（元）", "total_price": "总价（元）",
            "payment_date": "付款日期", "remark": "备注", "purchaser": "采购人", "invoice_status": "开票情况",
        }
        frame = frame.rename(columns=rename)
        if "序号" not in frame.columns:
            frame.insert(0, "序号", range(1, len(frame)+1))
        frame = frame[[c for c in AI_C_COLUMNS if c in frame.columns]]
    widths = {"采购详情": 44, "公司主体": 28, "申请部门": 30, "申请组": 18, "审批流": 24}
    return _xlsx_bytes(frame, "AI台账C端", widths)
