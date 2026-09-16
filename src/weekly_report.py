"""周报汇总与 PDF 生成。"""
from __future__ import annotations
from io import BytesIO
from datetime import date
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


def build_weekly_report_text(summary: dict[str, object]) -> str:
    completed_tasks = summary.get("completed_tasks", []) or []
    completed_todos = summary.get("completed_todos", []) or []
    unfinished = summary.get("unfinished", []) or []
    product_summary = summary.get("product_summary", []) or []
    department_summary = summary.get("department_summary", []) or []
    lines = [
        f"采购周报｜{summary.get('week_label','')}",
        "",
        "一、本周数据",
        f"- 本周采购OA：{summary.get('oa_count',0)}单",
        f"- OA填写生成金额：￥{float(summary.get('oa_amount',0) or 0):,.2f}",
        f"- 本周实际采购金额：￥{float(summary.get('amount',0) or 0):,.2f}",
        f"- 完成采购任务：{len(completed_tasks)}项",
        f"- 完成日常待办：{len(completed_todos)}项",
        "",
        "二、产品 / 部门简要数据",
    ]
    lines += ["- 产品：" + "；".join(product_summary)] if product_summary else ["- 产品：暂无"]
    lines += ["- 部门：" + "；".join(department_summary)] if department_summary else ["- 部门：暂无"]
    lines += [
        "",
        "三、本周完成工作",
    ]
    lines += [f"- {x}" for x in completed_tasks] or ["- 暂无已完成采购任务"]
    lines += [f"- {x}" for x in completed_todos]
    lines += ["", "四、未完成/待跟进"]
    lines += [f"- {x}" for x in unfinished] or ["- 暂无"]
    lines += ["", "五、下周计划", "- 请在导出前补充下周计划"]
    return "\n".join(lines)


def report_text_to_pdf(title: str, report_text: str) -> bytes:
    """将可编辑周报文本导出为中文 PDF。"""
    output = BytesIO()
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    doc = SimpleDocTemplate(output, pagesize=A4, rightMargin=18*mm, leftMargin=18*mm, topMargin=16*mm, bottomMargin=16*mm)
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("cn_title", parent=styles["Title"], fontName="STSong-Light", fontSize=18, leading=24, alignment=TA_CENTER, textColor=colors.HexColor("#4F4542"))
    body_style = ParagraphStyle("cn_body", parent=styles["BodyText"], fontName="STSong-Light", fontSize=10.5, leading=17, textColor=colors.HexColor("#4F4542"), spaceAfter=4)
    story = [Paragraph(title, title_style), Spacer(1, 8)]
    for raw in report_text.splitlines():
        line = raw.strip()
        if not line:
            story.append(Spacer(1, 6)); continue
        safe = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        story.append(Paragraph(safe, body_style))
    doc.build(story)
    output.seek(0)
    return output.getvalue()
