"""采购工作台公共常量。

所有页面的字段名称尽量集中维护，避免同一个业务字段在多个文件里各写一遍。
"""

from __future__ import annotations


ORDER_STATUS_OPTIONS = [
    "待下单",
    "已下单",
    "待交付",
    "已交付",
    "待归档",
    "已完成",
]

TASK_STATUS_OPTIONS = [
    "待采购",
    "采购中",
    "缺发票",
    "异常",
    "已完成",
]

TODO_PRIORITY_OPTIONS = ["普通", "重要", "紧急"]
TODO_STATUS_OPTIONS = ["待处理", "进行中", "已完成", "异常"]

CURRENCY_OPTIONS = ["待补充", "人民币", "美元"]

PURCHASE_TYPE_OPTIONS = [
    "C端会员订阅",
    "B端API按量",
    "积分/点数充值",
    "其他",
]

YES_NO_PENDING_OPTIONS = ["待确认", "有票", "无票"]
COMPANY_ACCOUNT_OPTIONS = ["待确认", "是", "否"]

FORM_DEFAULTS = {
    "approval_no": "",
    "company_entity": "",
    "application_department": "",
    "applicant": "",
    "purpose": "",
    "purchase_category_1": "AI采购",
    "purchase_project": "",
    "supplier_name": "",
    "item_name": "",
    "spec_model": "",
    "unit": "个账号",
    "quantity": "1",
    "duration": "",
    "account": "",
    "company_account": "待确认",
    "purchase_link": "",
    "currency": "待补充",
    "unit_price_original": "",
    "total_price_original": "",
    "exchange_rate": "7.2",
    "unit_price_suffix": "/月/账号",
    "remark": "",
    "purchaser": "",
    "purchase_method": "",
    "latest_completion_date": "",
    "purchase_category_2": "软件及信息服务",
    "purchase_type": "C端会员订阅",
    "order_execution": "未执行",
    "invoice_status": "待确认",
    "no_invoice_application": "待确认",
    "order_status": "待下单",
    "source_text": "",
    # 多套餐/多人结构化结果保存为 JSON 字符串。
    "subscription_items_json": "[]",
    "model_rows_json": "[]",
}


# 采购台账页面/导出的业务字段。
LEDGER_COLUMNS = [
    ("daily_sequence", "记录ID"),
    ("order_status", "订单状态"),
    ("approval_no", "钉钉审批单号"),
    ("company_entity", "公司主体"),
    ("application_department", "申请部门"),
    ("applicant", "申请人"),
    ("purchase_category_1", "采购类别"),
    ("purchase_project", "采购项目"),
    ("supplier_name", "供应商名称"),
    ("item_name", "物品名称"),
    ("spec_model", "规格型号"),
    ("unit", "单位"),
    ("quantity", "数量"),
    ("unit_price_rmb", "单价（元）"),
    ("other_costs_rmb", "其他费用（优惠/运费等）"),
    ("total_price_rmb", "总价（元）"),
    ("remark", "备注"),
    ("contract_type", "合同类型"),
    ("contract_no", "合同编号"),
    ("purchaser", "采购人"),
    ("purchase_method", "采购方式"),
    ("order_date", "下单日期"),
    ("actual_purchase_date", "实际采购日期"),
    ("subscription_start_date", "订阅开始日期"),
    ("subscription_end_date", "订阅结束日期"),
    ("receipt_date", "签收日期"),
    ("receiver", "签收人"),
    ("invoice_status", "开票情况"),
    ("payment_ratio", "付款比例"),
    ("installment_progress", "分期付款进度"),
    ("payment_approval_no", "请款审批单号"),
    ("payment_request_amount_rmb", "请款金额（元）"),
    ("payment_date", "付款日期"),
    ("payment_month", "付款月份"),
    ("large_special_note", "是否大型专项采购，请备注"),
    ("latest_completion_date", "最迟完成时间"),
    ("actual_delivery_date", "实际交付时间"),
    ("purchase_category_2", "采购类别（后）"),
    ("purchase_type", "采购类型"),
    ("order_execution", "下单执行"),
    ("no_invoice_application", "无票申请"),
]

LEDGER_UI_COLUMNS = [("id", "系统ID")] + LEDGER_COLUMNS

AI_C_COLUMNS = [
    "序号",
    "审批流",
    "公司主体",
    "申请部门",
    "申请组",
    "岗位",
    "申请人",
    "采购详情",
    "AI软件/模型名称",
    "套餐/会员类型",
    "账号数量",
    "订阅/充值类型",
    "账号",
    "公司账号（是/否）",
    "币种",
    "单价（元）",
    "总价（元）",
    "付款日期",
    "备注",
    "采购人",
    "开票情况",
]
