"""SQLite 数据访问层。

设计原则：
- 不删除旧表和旧字段；
- 启动时自动补充新字段/新表；
- 所有业务数据都持久化在 data/procurement.db；
- IT 编号和每日记录ID都使用“最小可用编号”，删除后可以补号。
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
import calendar
from pathlib import Path
import os
import re
import shutil
import sqlite3
import uuid

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROJECT_DATA_DIR = PROJECT_ROOT / "data"


def _can_write_to_directory(path: Path) -> bool:
    """检测 Python 是否真的能在目录里创建文件。

    某些公司电脑允许资源管理器解压文件，但会阻止 Python 在该目录
    创建 SQLite/虚拟环境文件。这里只做一次极小的临时写入测试。
    """
    probe = path / ".oa_workbench_write_test"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def _resolve_data_dir() -> Path:
    """优先使用项目 data；无写权限时自动切到当前用户目录。"""
    if _can_write_to_directory(PROJECT_DATA_DIR):
        return PROJECT_DATA_DIR

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        fallback = Path(local_app_data) / "ProcurementOAWorkbench" / "data"
    else:
        fallback = Path.home() / ".procurement_oa_workbench" / "data"

    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


DATA_DIR = _resolve_data_dir()
DB_PATH = DATA_DIR / "procurement.db"

# 如果项目 data 里原本已经有数据库，而当前目录突然变成只读，
# 第一次切换到用户目录时自动复制旧库，尽量不丢历史数据。
_project_db = PROJECT_DATA_DIR / "procurement.db"
if (
    DATA_DIR != PROJECT_DATA_DIR
    and _project_db.exists()
    and not DB_PATH.exists()
):
    try:
        shutil.copy2(_project_db, DB_PATH)
    except OSError:
        # 复制失败时仍允许创建一个新的可写数据库；界面会显示实际 DB_PATH。
        pass


RECORD_COLUMNS: dict[str, str] = {
    "record_date": "TEXT",
    "daily_sequence": "INTEGER",
    "order_status": "TEXT",
    "approval_no": "TEXT",
    "company_entity": "TEXT",
    "application_department": "TEXT",
    "applicant": "TEXT",
    "purpose": "TEXT",
    "purchase_category_1": "TEXT",
    "purchase_project": "TEXT",
    "supplier_name": "TEXT",
    "item_name": "TEXT",
    "spec_model": "TEXT",
    "unit": "TEXT",
    "quantity": "REAL",
    "unit_price_rmb": "REAL",
    "other_costs_rmb": "REAL",
    "total_price_rmb": "REAL",
    "remark": "TEXT",
    "contract_type": "TEXT",
    "contract_no": "TEXT",
    "purchaser": "TEXT",
    "purchase_method": "TEXT",
    "order_date": "TEXT",
    "actual_purchase_date": "TEXT",
    "receipt_date": "TEXT",
    "receiver": "TEXT",
    "invoice_status": "TEXT",
    "payment_ratio": "TEXT",
    "installment_progress": "TEXT",
    "payment_approval_no": "TEXT",
    "payment_request_amount_rmb": "REAL",
    "payment_date": "TEXT",
    "payment_month": "TEXT",
    "large_special_note": "TEXT",
    "latest_completion_date": "TEXT",
    "actual_delivery_date": "TEXT",
    "purchase_category_2": "TEXT",
    "purchase_type": "TEXT",
    "order_execution": "TEXT",
    "no_invoice_application": "TEXT",
    "duration": "TEXT",
    "account": "TEXT",
    "purchase_link": "TEXT",
    "currency": "TEXT",
    "unit_price_original": "REAL",
    "total_price_original": "REAL",
    "exchange_rate": "REAL",
    "unit_price_suffix": "TEXT",
    "subscription_start_date": "TEXT",
    "subscription_end_date": "TEXT",
    "subscription_items_json": "TEXT",
    "model_rows_json": "TEXT",
    "generated_text": "TEXT",
    "source_text": "TEXT",
    "source_filename": "TEXT",
    "source_path": "TEXT",
    "ai_raw_json": "TEXT",
}


@contextmanager
def get_connection():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
    finally:
        connection.close()


def _table_columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {
        row["name"]
        for row in connection.execute(f"PRAGMA table_info({table})").fetchall()
    }


def _ensure_columns(
    connection: sqlite3.Connection,
    table: str,
    columns: dict[str, str],
) -> None:
    existing = _table_columns(connection, table)
    for name, sql_type in columns.items():
        if name not in existing:
            connection.execute(
                f'ALTER TABLE "{table}" ADD COLUMN "{name}" {sql_type}'
            )


def init_database() -> None:
    """初始化/迁移数据库，不破坏旧数据。"""
    with get_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        _ensure_columns(connection, "records", RECORD_COLUMNS)

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                setting_key TEXT PRIMARY KEY,
                setting_value TEXT,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS todos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                todo_date TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT '普通',
                notes TEXT,
                completed INTEGER NOT NULL DEFAULT 0,
                completed_at TEXT,
                deleted INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        _ensure_columns(
            connection,
            "todos",
            {
                "start_date": "TEXT",
                "end_date": "TEXT",
                "start_time": "TEXT",
                "end_time": "TEXT",
                "linked_task_id": "INTEGER",
                "status": "TEXT NOT NULL DEFAULT '待处理'",
            },
        )
        connection.execute(
            "UPDATE todos SET start_date=todo_date WHERE start_date IS NULL OR start_date=''"
        )
        connection.execute(
            "UPDATE todos SET end_date=COALESCE(NULLIF(start_date,''), todo_date) WHERE end_date IS NULL OR end_date=''"
        )
        connection.execute(
            """
            UPDATE todos
            SET status=CASE WHEN completed=1 THEN '已完成' ELSE '待处理' END
            WHERE status IS NULL OR status=''
            """
        )
        # SQLite 新增带默认值的 status 后，旧的已完成记录会先得到“待处理”；
        # 这里以旧 completed 字段为准完成一次兼容回填。
        connection.execute(
            "UPDATE todos SET status='已完成' WHERE completed=1 AND status<>'已完成'"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_todos_date_range ON todos(start_date, end_date)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_todos_linked_task ON todos(linked_task_id)"
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS procurement_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_uuid TEXT NOT NULL UNIQUE,
                task_no TEXT,
                task_date TEXT NOT NULL,
                ledger_record_id INTEGER,
                approval_no TEXT,
                company_entity TEXT,
                applicant TEXT,
                application_department TEXT,
                product_name TEXT,
                spec_model TEXT,
                quantity REAL,
                duration TEXT,
                status TEXT NOT NULL DEFAULT '待采购',
                completed INTEGER NOT NULL DEFAULT 0,
                completed_at TEXT,
                notes TEXT,
                actual_purchase_amount_rmb REAL,
                archive_root TEXT,
                folder_name TEXT,
                folder_path TEXT,
                generated_text TEXT,
                deleted INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS task_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                original_name TEXT,
                saved_name TEXT,
                file_path TEXT,
                remark TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(task_id) REFERENCES procurement_tasks(id)
            )
            """
        )

        # V2.4：一张 OA 可以拆成多条“实际采购明细”。
        # 每条明细与 AI台账C端的一行绑定，币种/实际单价/实际总价
        # 以后以这里为最终事实来源。
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS task_purchase_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id INTEGER NOT NULL,
                ai_c_row_id INTEGER,
                source_record_id INTEGER,
                row_order INTEGER,
                applicant TEXT,
                product_name TEXT,
                package_type TEXT,
                quantity REAL NOT NULL DEFAULT 1,
                duration TEXT,
                currency TEXT,
                unit_price REAL,
                total_price REAL,
                exchange_rate_snapshot REAL,
                total_rmb REAL,
                remark TEXT,
                confirmed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(task_id) REFERENCES procurement_tasks(id)
            )
            """
        )

        # 兼容 V2.2 旧库：补充实际采购金额和附件备注字段。
        _ensure_columns(
            connection,
            "procurement_tasks",
            {"actual_purchase_amount_rmb": "REAL", "actual_purchase_date": "TEXT", "account": "TEXT", "company_account": "TEXT"},
        )
        _ensure_columns(
            connection,
            "task_files",
            {"remark": "TEXT", "display_name": "TEXT", "user_name": "TEXT"},
        )

        _ensure_columns(connection, "task_purchase_items", {"account": "TEXT", "company_account": "TEXT", "actual_purchase_date": "TEXT"})

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS price_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT NOT NULL,
                package_name TEXT NOT NULL,
                months INTEGER NOT NULL DEFAULT 1,
                currency TEXT NOT NULL DEFAULT '美元',
                price REAL NOT NULL,
                purchase_link TEXT,
                active INTEGER NOT NULL DEFAULT 1,
                UNIQUE(product_name, package_name, months)
            )
            """
        )

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_c_ledger (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                record_date TEXT,
                source_record_id INTEGER,
                row_order INTEGER,
                approval_flow TEXT,
                company_entity TEXT,
                application_department TEXT,
                application_group TEXT,
                job_title TEXT,
                applicant TEXT,
                purchase_detail TEXT,
                ai_name TEXT,
                package_type TEXT,
                account_quantity REAL,
                subscription_type TEXT,
                currency TEXT,
                unit_price REAL,
                total_price REAL,
                payment_date TEXT,
                remark TEXT,
                purchaser TEXT,
                invoice_status TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        # 兼容此前可能存在的 ai_c_ledger 表。
        _ensure_columns(
            connection,
            "ai_c_ledger",
            {
                "record_date": "TEXT",
                "source_record_id": "INTEGER",
                "row_order": "INTEGER",
                "approval_flow": "TEXT",
                "company_entity": "TEXT",
                "application_department": "TEXT",
                "application_group": "TEXT",
                "job_title": "TEXT",
                "applicant": "TEXT",
                "purchase_detail": "TEXT",
                "ai_name": "TEXT",
                "package_type": "TEXT",
                "account_quantity": "REAL",
                "subscription_type": "TEXT",
                "currency": "TEXT",
                "unit_price": "REAL",
                "total_price": "REAL",
                "payment_date": "TEXT",
                "remark": "TEXT",
                "purchaser": "TEXT",
                "invoice_status": "TEXT",
                "task_purchase_item_id": "INTEGER",
                "account": "TEXT",
                "company_account": "TEXT",
            },
        )

        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_records_record_date ON records(record_date)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_tasks_task_date ON procurement_tasks(task_date)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_todos_date ON todos(todo_date)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_ai_c_date ON ai_c_ledger(record_date)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_task_purchase_items_task ON task_purchase_items(task_id)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_task_purchase_items_ai ON task_purchase_items(ai_c_row_id)"
        )

        # 旧记录没有 record_date / daily_sequence 时做一次温和回填。
        rows = connection.execute(
            """
            SELECT id, created_at, record_date, daily_sequence
            FROM records
            ORDER BY created_at ASC, id ASC
            """
        ).fetchall()
        used: dict[str, set[int]] = {}
        for row in rows:
            record_date = str(row["record_date"] or "").strip()
            if not record_date:
                created = str(row["created_at"] or "")
                record_date = created[:10] if len(created) >= 10 else date.today().isoformat()
            used.setdefault(record_date, set())
            seq = row["daily_sequence"]
            if seq is None or int(seq) <= 0 or int(seq) in used[record_date]:
                seq = 1
                while seq in used[record_date]:
                    seq += 1
                connection.execute(
                    "UPDATE records SET record_date=?, daily_sequence=? WHERE id=?",
                    (record_date, int(seq), int(row["id"])),
                )
            used[record_date].add(int(seq))

        _seed_default_prices(connection)

        # V2.6 数据一致性迁移：历史“实际总价”也统一为 单价 × 数量。
        # 已确认明细同时回写 AI台账C端和任务人民币实际总额。
        rate_row = connection.execute(
            "SELECT setting_value FROM settings WHERE setting_key='default_exchange_rate'"
        ).fetchone()
        try:
            default_rate = float(rate_row["setting_value"]) if rate_row and rate_row["setting_value"] else 7.2
        except (TypeError, ValueError):
            default_rate = 7.2

        detail_rows = connection.execute(
            """
            SELECT id, task_id, ai_c_row_id, quantity, currency, unit_price,
                   exchange_rate_snapshot, confirmed
            FROM task_purchase_items
            """
        ).fetchall()
        touched_task_ids: set[int] = set()
        for detail in detail_rows:
            try:
                unit = float(detail["unit_price"]) if detail["unit_price"] is not None else None
            except (TypeError, ValueError):
                unit = None
            try:
                qty = float(detail["quantity"] or 1)
            except (TypeError, ValueError):
                qty = 1.0
            total = round(unit * qty, 2) if unit is not None else None
            currency = str(detail["currency"] or "").strip()
            confirmed = int(detail["confirmed"] or 0) == 1
            try:
                rate = float(detail["exchange_rate_snapshot"] or default_rate)
            except (TypeError, ValueError):
                rate = default_rate
            if confirmed and total is not None and currency in {"人民币", "美元"}:
                total_rmb = round(total if currency == "人民币" else total * rate, 2)
            else:
                total_rmb = None
            connection.execute(
                "UPDATE task_purchase_items SET total_price=?, total_rmb=? WHERE id=?",
                (total, total_rmb, int(detail["id"])),
            )
            if confirmed and detail["ai_c_row_id"] is not None:
                connection.execute(
                    "UPDATE ai_c_ledger SET total_price=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (total, int(detail["ai_c_row_id"])),
                )
            touched_task_ids.add(int(detail["task_id"]))

        for task_id in touched_task_ids:
            total_row = connection.execute(
                """
                SELECT SUM(total_rmb) AS total
                FROM task_purchase_items
                WHERE task_id=? AND confirmed=1 AND total_rmb IS NOT NULL
                """,
                (task_id,),
            ).fetchone()
            task_total = total_row["total"] if total_row and total_row["total"] is not None else None
            connection.execute(
                "UPDATE procurement_tasks SET actual_purchase_amount_rmb=? WHERE id=?",
                (round(float(task_total), 2) if task_total is not None else None, task_id),
            )

        connection.commit()


def _seed_default_prices(connection: sqlite3.Connection) -> None:
    defaults = [
        ("ChatGPT", "Plus", 1, "美元", 23.99, "https://chatgpt.com/"),
        ("ChatGPT", "Plus", 2, "美元", 44.99, "https://chatgpt.com/"),
        ("ChatGPT", "Plus", 3, "美元", 65.99, "https://chatgpt.com/"),
        ("ChatGPT", "Pro 5x", 1, "美元", 105.99, "https://chatgpt.com/"),
        ("ChatGPT", "Pro 5x", 2, "美元", 210.99, "https://chatgpt.com/"),
        ("ChatGPT", "Pro 5x", 3, "美元", 314.49, "https://chatgpt.com/"),
        ("ChatGPT", "Pro 20x", 1, "美元", 205.99, "https://chatgpt.com/"),
        ("ChatGPT", "Pro 20x", 2, "美元", 410.99, "https://chatgpt.com/"),
        ("Cursor", "Pro", 1, "美元", 20.00, "https://cursor.com/"),
    ]
    for row in defaults:
        connection.execute(
            """
            INSERT OR IGNORE INTO price_rules(
                product_name, package_name, months, currency, price, purchase_link
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            row,
        )


def get_setting(key: str, default: str = "") -> str:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT setting_value FROM settings WHERE setting_key=?",
            (key,),
        ).fetchone()
    return str(row["setting_value"]) if row and row["setting_value"] is not None else default


def save_setting(key: str, value: object) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO settings(setting_key, setting_value, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(setting_key) DO UPDATE SET
                setting_value=excluded.setting_value,
                updated_at=CURRENT_TIMESTAMP
            """,
            (key, "" if value is None else str(value)),
        )
        connection.commit()


def _next_available(connection: sqlite3.Connection, table: str, date_col: str, seq_col: str, day: str, extra_where: str = "") -> int:
    query = f'SELECT "{seq_col}" FROM "{table}" WHERE "{date_col}"=? {extra_where} AND "{seq_col}" IS NOT NULL ORDER BY "{seq_col}" ASC'
    rows = connection.execute(query, (day,)).fetchall()
    expected = 1
    for row in rows:
        current = int(row[seq_col])
        if current == expected:
            expected += 1
        elif current > expected:
            break
    return expected


def insert_record(record: dict[str, object]) -> tuple[int, int]:
    payload = dict(record)
    record_date = str(payload.pop("record_date", "") or date.today().isoformat())

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        seq = _next_available(connection, "records", "record_date", "daily_sequence", record_date)
        payload["record_date"] = record_date
        payload["daily_sequence"] = seq

        # 只写入 records 真正存在的字段，兼容旧库。
        valid = _table_columns(connection, "records")
        payload = {k: v for k, v in payload.items() if k in valid and k != "id"}
        columns = list(payload)
        placeholders = ",".join("?" for _ in columns)
        quoted = ",".join(f'"{c}"' for c in columns)
        cursor = connection.execute(
            f"INSERT INTO records({quoted}) VALUES ({placeholders})",
            [payload[c] for c in columns],
        )
        connection.commit()
        return int(cursor.lastrowid), seq


def fetch_records() -> pd.DataFrame:
    with get_connection() as connection:
        return pd.read_sql_query(
            """
            SELECT * FROM records
            ORDER BY record_date DESC, daily_sequence DESC, id DESC
            """,
            connection,
        )


def get_record(record_id: int) -> dict[str, object] | None:
    with get_connection() as connection:
        row = connection.execute("SELECT * FROM records WHERE id=?", (int(record_id),)).fetchone()
    return dict(row) if row else None


def find_record_by_approval_no(approval_no: object) -> dict[str, object] | None:
    """按钉钉审批单号查找已有采购记录，用于防止重复创建主任务。"""
    value = str(approval_no or "").strip()
    if not value:
        return None
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM records WHERE TRIM(COALESCE(approval_no,''))=? ORDER BY id DESC LIMIT 1",
            (value,),
        ).fetchone()
    return dict(row) if row else None


def update_records(rows: list[dict[str, object]]) -> None:
    with get_connection() as connection:
        valid = _table_columns(connection, "records")
        for raw in rows:
            payload = dict(raw)
            record_id = int(payload.pop("id"))
            for readonly in ["created_at", "updated_at", "record_date", "daily_sequence"]:
                payload.pop(readonly, None)
            payload = {k: v for k, v in payload.items() if k in valid}
            if not payload:
                continue
            set_clause = ",".join(f'"{k}"=?' for k in payload)
            connection.execute(
                f"UPDATE records SET {set_clause}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                list(payload.values()) + [record_id],
            )
        connection.commit()


def update_record_generated_text(record_id: int, generated_text: str) -> None:
    with get_connection() as connection:
        connection.execute(
            "UPDATE records SET generated_text=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (generated_text, int(record_id)),
        )
        connection.commit()


def delete_record(record_id: int) -> None:
    """从采购台账删除 OA，并同步删除关联任务后压缩当天 IT 编号。"""
    record_id = int(record_id)
    with get_connection() as connection:
        task_rows = connection.execute(
            "SELECT * FROM procurement_tasks WHERE ledger_record_id=? AND deleted=0",
            (record_id,),
        ).fetchall()
        affected_dates: set[str] = set()

        for task_row in task_rows:
            task_id = int(task_row["id"])
            affected_dates.add(str(task_row["task_date"] or date.today().isoformat()))
            _archive_deleted_task_folder(connection, task_row)
            connection.execute(
                "DELETE FROM task_purchase_items WHERE task_id=?",
                (task_id,),
            )
            connection.execute(
                """
                UPDATE procurement_tasks
                SET deleted=1, updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (task_id,),
            )

        connection.execute(
            "DELETE FROM ai_c_ledger WHERE source_record_id=?",
            (record_id,),
        )
        connection.execute(
            "DELETE FROM records WHERE id=?",
            (record_id,),
        )

        connection.commit()

        for task_date in sorted(affected_dates):
            _resequence_tasks_for_date(connection, task_date)

        connection.commit()


# ---------------------------- 待办 ----------------------------

def create_todo(
    title: str,
    todo_date: str,
    priority: str = "普通",
    notes: str = "",
    *,
    end_date: str | None = None,
    start_time: str = "",
    end_time: str = "",
    linked_task_id: int | None = None,
    status: str = "待处理",
) -> int:
    start_date = todo_date
    end_date = end_date or start_date
    if end_date < start_date:
        raise ValueError("结束日期不能早于开始日期")
    with get_connection() as connection:
        cursor = connection.execute(
            """
            INSERT INTO todos(
                title, todo_date, start_date, end_date, start_time, end_time,
                linked_task_id, status, priority, notes, completed, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                title.strip(), start_date, start_date, end_date,
                start_time.strip(), end_time.strip(), linked_task_id,
                status, priority, notes.strip(),
                1 if status == "已完成" else 0,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S") if status == "已完成" else None,
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def fetch_todos(start_date: str | None = None, end_date: str | None = None, include_deleted: bool = False) -> pd.DataFrame:
    where = ["1=1"]
    params: list[object] = []
    if not include_deleted:
        where.append("deleted=0")
    # 区间相交即返回，保证跨日期待办在每个相关日期都能展示。
    if start_date:
        where.append("COALESCE(NULLIF(end_date,''), todo_date)>=?")
        params.append(start_date)
    if end_date:
        where.append("COALESCE(NULLIF(start_date,''), todo_date)<=?")
        params.append(end_date)
    with get_connection() as connection:
        return pd.read_sql_query(
            f"""
            SELECT * FROM todos
            WHERE {' AND '.join(where)}
            ORDER BY COALESCE(NULLIF(start_date,''), todo_date) ASC,
                     COALESCE(start_time, '') ASC, completed ASC, id ASC
            """,
            connection,
            params=params,
        )


def update_todo(todo_id: int, **fields: object) -> None:
    allowed = {
        "title", "todo_date", "start_date", "end_date", "start_time",
        "end_time", "linked_task_id", "status", "priority", "notes", "completed",
    }
    payload = {k: v for k, v in fields.items() if k in allowed}
    if "start_date" in payload:
        payload["todo_date"] = payload["start_date"]
    if "completed" in payload:
        completed = 1 if bool(payload["completed"]) else 0
        payload["completed"] = completed
        payload["completed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if completed else None
        payload["status"] = "已完成" if completed else "待处理"
    elif "status" in payload:
        completed = 1 if str(payload["status"]) == "已完成" else 0
        payload["completed"] = completed
        payload["completed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if completed else None
    if not payload:
        return
    with get_connection() as connection:
        set_clause = ",".join(f'"{k}"=?' for k in payload)
        connection.execute(
            f"UPDATE todos SET {set_clause}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            list(payload.values()) + [int(todo_id)],
        )
        connection.commit()


def delete_todo(todo_id: int) -> None:
    with get_connection() as connection:
        connection.execute(
            "UPDATE todos SET deleted=1, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (int(todo_id),),
        )
        connection.commit()


# -------------------------- 采购任务 --------------------------

def next_task_no(task_date: str) -> str:
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT task_no FROM procurement_tasks
            WHERE task_date=? AND deleted=0 AND task_no IS NOT NULL
            ORDER BY task_no ASC
            """,
            (task_date,),
        ).fetchall()
        used: set[int] = set()
        prefix = task_date.replace("-", "")
        for row in rows:
            task_no = str(row["task_no"] or "")
            if task_no.startswith(f"IT{prefix}-"):
                try:
                    used.add(int(task_no.rsplit("-", 1)[1]))
                except ValueError:
                    pass
        seq = 1
        while seq in used:
            seq += 1
        return f"IT{prefix}-{seq:02d}"


def create_procurement_task(payload: dict[str, object]) -> int:
    task_date = str(payload.get("task_date") or date.today().isoformat())
    task_no = str(payload.get("task_no") or next_task_no(task_date))
    data = {
        "task_uuid": str(payload.get("task_uuid") or uuid.uuid4()),
        "task_no": task_no,
        "task_date": task_date,
        "ledger_record_id": payload.get("ledger_record_id"),
        "approval_no": payload.get("approval_no", ""),
        "company_entity": payload.get("company_entity", ""),
        "applicant": payload.get("applicant", ""),
        "application_department": payload.get("application_department", ""),
        "product_name": payload.get("product_name", ""),
        "spec_model": payload.get("spec_model", ""),
        "quantity": payload.get("quantity"),
        "duration": payload.get("duration", ""),
        "status": payload.get("status", "待采购"),
        "completed": 1 if payload.get("completed") else 0,
        "notes": payload.get("notes", ""),
        "archive_root": payload.get("archive_root", ""),
        "folder_name": payload.get("folder_name", ""),
        "folder_path": payload.get("folder_path", ""),
        "generated_text": payload.get("generated_text", ""),
        "actual_purchase_amount_rmb": payload.get("actual_purchase_amount_rmb"),
        "actual_purchase_date": payload.get("actual_purchase_date", ""),
        "account": payload.get("account", ""),
        "company_account": payload.get("company_account", "待确认"),
    }
    with get_connection() as connection:
        cursor = connection.execute(
            f"INSERT INTO procurement_tasks({','.join(data)}) VALUES ({','.join('?' for _ in data)})",
            list(data.values()),
        )
        connection.commit()
        return int(cursor.lastrowid)


def fetch_tasks(start_date: str | None = None, end_date: str | None = None, include_deleted: bool = False) -> pd.DataFrame:
    where = ["1=1"]
    params: list[object] = []
    if not include_deleted:
        where.append("deleted=0")
    if start_date:
        where.append("task_date>=?")
        params.append(start_date)
    if end_date:
        where.append("task_date<=?")
        params.append(end_date)
    with get_connection() as connection:
        return pd.read_sql_query(
            f"SELECT * FROM procurement_tasks WHERE {' AND '.join(where)} ORDER BY task_date DESC, task_no DESC, id DESC",
            connection,
            params=params,
        )


def get_task(task_id: int) -> dict[str, object] | None:
    with get_connection() as connection:
        row = connection.execute("SELECT * FROM procurement_tasks WHERE id=?", (int(task_id),)).fetchone()
    return dict(row) if row else None


def update_task(task_id: int, **fields: object) -> None:
    allowed = {
        "task_no", "company_entity", "applicant", "application_department", "product_name",
        "spec_model", "quantity", "duration", "status", "completed", "notes",
        "actual_purchase_amount_rmb", "actual_purchase_date", "account", "company_account",
        "archive_root", "folder_name", "folder_path", "generated_text"
    }
    payload = {k: v for k, v in fields.items() if k in allowed}
    if "completed" in payload:
        completed = 1 if bool(payload["completed"]) else 0
        if completed:
            # V2.4：完成条件不再依赖单一人民币总额，而是要求该任务
            # 的每条实际采购明细都已经确认币种、单价和总价。
            ok, message = task_purchase_items_complete(task_id)
            if not ok:
                raise ValueError(message)
            payload["actual_purchase_amount_rmb"] = recalculate_task_actual_total(task_id)
        payload["completed"] = completed
        payload["completed_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S") if completed else None
        if completed:
            payload.setdefault("status", "已完成")
    if not payload:
        return
    with get_connection() as connection:
        set_clause = ",".join(f'"{k}"=?' for k in payload)
        connection.execute(
            f"UPDATE procurement_tasks SET {set_clause}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            list(payload.values()) + [int(task_id)],
        )
        connection.commit()



def update_task_number(task_id: int, new_sequence: object) -> str:
    """只修改 IT 编号最后两位，并同步真实文件夹和附件路径。"""
    task_id = int(task_id)
    seq_text = str(new_sequence or "").strip()
    if not re.fullmatch(r"\d{2}", seq_text):
        raise ValueError("IT编号最后两位必须是2位数字，例如：05")

    with get_connection() as connection:
        task = connection.execute(
            "SELECT * FROM procurement_tasks WHERE id=? AND deleted=0",
            (task_id,),
        ).fetchone()
        if task is None:
            raise ValueError("采购任务不存在或已删除。")

        task_date = str(task["task_date"] or date.today().isoformat())
        new_task_no = f"IT{task_date.replace('-', '')}-{seq_text}"
        old_task_no = str(task["task_no"] or "")
        if new_task_no == old_task_no:
            return new_task_no

        duplicated = connection.execute(
            "SELECT id FROM procurement_tasks WHERE task_no=? AND deleted=0 AND id<>? LIMIT 1",
            (new_task_no, task_id),
        ).fetchone()
        if duplicated is not None:
            raise ValueError(f"IT编号 {new_task_no} 已存在，请换一个后两位。")

        folder_text = str(task["folder_path"] or "").strip()
        old_folder = Path(folder_text) if folder_text else None
        current_name = str(task["folder_name"] or (old_folder.name if old_folder else "")).strip()
        new_name = _replace_task_no_prefix(current_name, new_task_no)
        new_folder: Path | None = None

        if old_folder and old_folder.exists() and old_folder.is_dir():
            new_folder = old_folder.parent / new_name
            if new_folder.exists() and new_folder.resolve() != old_folder.resolve():
                raise FileExistsError(f"目标任务文件夹已存在：{new_folder.name}")
            old_folder.rename(new_folder)

        try:
            if new_folder is not None:
                connection.execute(
                    """
                    UPDATE procurement_tasks
                    SET task_no=?, folder_name=?, folder_path=?, updated_at=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                    (new_task_no, new_name, str(new_folder), task_id),
                )
                file_rows = connection.execute(
                    "SELECT id, file_path FROM task_files WHERE task_id=?",
                    (task_id,),
                ).fetchall()
                for file_row in file_rows:
                    file_text = str(file_row["file_path"] or "").strip()
                    if not file_text or old_folder is None:
                        continue
                    file_path = Path(file_text)
                    try:
                        relative = file_path.relative_to(old_folder)
                    except ValueError:
                        continue
                    connection.execute(
                        "UPDATE task_files SET file_path=? WHERE id=?",
                        (str(new_folder / relative), int(file_row["id"])),
                    )
            else:
                connection.execute(
                    """
                    UPDATE procurement_tasks
                    SET task_no=?, folder_name=?, updated_at=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                    (new_task_no, new_name, task_id),
                )
            connection.commit()
        except Exception:
            connection.rollback()
            if new_folder is not None and new_folder.exists() and old_folder is not None and not old_folder.exists():
                try:
                    new_folder.rename(old_folder)
                except OSError:
                    pass
            raise

    return new_task_no


# ---------------------- 采购任务实际采购明细 ----------------------

def _normalize_currency(value: object) -> str:
    try:
        if value is None or bool(pd.isna(value)):
            return "待补充"
    except (TypeError, ValueError):
        pass
    raw = str(value).strip()
    lowered = raw.lower()
    if raw in {"人民币", "RMB", "CNY", "￥", "¥"} or lowered in {"rmb", "cny"}:
        return "人民币"
    if raw in {"美元", "美金", "USD", "$"} or lowered in {"usd"}:
        return "美元"
    return raw or "待补充"


def _setting_exchange_rate(connection: sqlite3.Connection) -> float:
    row = connection.execute(
        "SELECT setting_value FROM settings WHERE setting_key='default_exchange_rate'"
    ).fetchone()
    try:
        return float(row["setting_value"]) if row and row["setting_value"] not in (None, "") else 7.2
    except (TypeError, ValueError):
        return 7.2


def _to_float_or_none(value: object) -> float | None:
    try:
        if value is None or bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, str) and not value.strip():
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(number):
        return None
    return number


def _detail_total_rmb(currency: object, total_price: object, exchange_rate: object) -> float | None:
    total = _to_float_or_none(total_price)
    if total is None:
        return None
    normalized = _normalize_currency(currency)
    if normalized == "人民币":
        return round(total, 2)
    if normalized == "美元":
        rate = _to_float_or_none(exchange_rate)
        if rate is None:
            return None
        return round(total * rate, 2)
    return None


def fetch_task_purchase_items(task_id: int) -> pd.DataFrame:
    with get_connection() as connection:
        return pd.read_sql_query(
            """
            SELECT * FROM task_purchase_items
            WHERE task_id=?
            ORDER BY row_order ASC, id ASC
            """,
            connection,
            params=[int(task_id)],
        )


def ensure_task_purchase_items(task_id: int, *, clear_ai_amounts: bool = False) -> pd.DataFrame:
    """确保任务存在逐人/逐产品实际采购明细。

    优先使用 AI台账C端已经拆好的人员行作为来源，所以一张 OA 有 4 个使用人
    就自动得到 4 条明细。已有明细不会重复创建。
    """
    task_id = int(task_id)
    with get_connection() as connection:
        existing = connection.execute(
            "SELECT COUNT(*) AS n FROM task_purchase_items WHERE task_id=?",
            (task_id,),
        ).fetchone()
        if existing and int(existing["n"] or 0) > 0:
            pass
        else:
            task = connection.execute(
                "SELECT * FROM procurement_tasks WHERE id=?",
                (task_id,),
            ).fetchone()
            if task is None:
                return pd.DataFrame()

            source_record_id = task["ledger_record_id"]
            ai_rows = []
            if source_record_id is not None:
                ai_rows = connection.execute(
                    """
                    SELECT * FROM ai_c_ledger
                    WHERE source_record_id=?
                    ORDER BY COALESCE(row_order, id), id
                    """,
                    (int(source_record_id),),
                ).fetchall()

            rate = _setting_exchange_rate(connection)
            record_rate = None
            if source_record_id is not None:
                record = connection.execute(
                    "SELECT exchange_rate, currency, unit_price_original, total_price_original FROM records WHERE id=?",
                    (int(source_record_id),),
                ).fetchone()
                if record:
                    record_rate = _to_float_or_none(record["exchange_rate"])
            rate = record_rate if record_rate is not None else rate

            # 兼容旧版：如果只有 1 个 AI C 行且旧任务已经人工填写过“实际采购金额（人民币）”，
            # 则把该金额作为一条已确认的人民币实际明细迁移，避免历史实际金额丢失。
            old_actual = _to_float_or_none(task["actual_purchase_amount_rmb"])
            use_old_single_actual = bool(old_actual is not None and len(ai_rows) == 1)

            if ai_rows:
                for order, ai in enumerate(ai_rows, start=1):
                    quantity = _to_float_or_none(ai["account_quantity"]) or 1.0
                    if use_old_single_actual:
                        currency = "人民币"
                        unit_price = (old_actual / quantity) if quantity else old_actual
                        total_price = round(unit_price * quantity, 2) if unit_price is not None else None
                        confirmed = 1
                    else:
                        currency = _normalize_currency(ai["currency"])
                        unit_price = _to_float_or_none(ai["unit_price"])
                        # V2.6：实际总价固定为“实际单价 × 账号数量”。
                        # AI C / OA 中原有总价只作为历史输入，不再直接作为最终实际总价。
                        total_price = (
                            round(unit_price * quantity, 2)
                            if unit_price is not None
                            else None
                        )
                        confirmed = 0
                    total_rmb = _detail_total_rmb(currency, total_price, rate) if confirmed else None
                    cursor = connection.execute(
                        """
                        INSERT INTO task_purchase_items(
                            task_id, ai_c_row_id, source_record_id, row_order, applicant,
                            product_name, package_type, quantity, duration, account, company_account,
                            actual_purchase_date, currency, unit_price, total_price, exchange_rate_snapshot, total_rmb,
                            remark, confirmed
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            task_id, int(ai["id"]), source_record_id, order,
                            str(ai["applicant"] or ""), str(ai["ai_name"] or task["product_name"] or ""),
                            str(ai["package_type"] or ""), quantity,
                            str(ai["subscription_type"] or task["duration"] or ""),
                            str(ai["account"] or "待确认"), str(ai["company_account"] or "待确认"),
                            "", currency, unit_price, total_price, rate, total_rmb, "", confirmed,
                        ),
                    )
                    detail_id = int(cursor.lastrowid)
                    connection.execute(
                        "UPDATE ai_c_ledger SET task_purchase_item_id=? WHERE id=?",
                        (detail_id, int(ai["id"])),
                    )
                    if use_old_single_actual:
                        connection.execute(
                            """
                            UPDATE ai_c_ledger
                            SET currency=?, unit_price=?, total_price=?, updated_at=CURRENT_TIMESTAMP
                            WHERE id=?
                            """,
                            (currency, unit_price, total_price, int(ai["id"])),
                        )
                    elif clear_ai_amounts:
                        # 新创建的 AI台账C端金额在实际采购确认前保持为空，
                        # 防止把 OA预算/固定价误当成实际采购价。
                        connection.execute(
                            """
                            UPDATE ai_c_ledger
                            SET currency='', unit_price=NULL, total_price=NULL,
                                updated_at=CURRENT_TIMESTAMP
                            WHERE id=?
                            """,
                            (int(ai["id"]),),
                        )
            else:
                # 极端兜底：AI C 没有可用行时，仍保证任务至少有 1 条实际明细。
                quantity = _to_float_or_none(task["quantity"]) or 1.0
                currency = "待补充"
                unit_price = None
                total_price = None
                confirmed = 0
                if old_actual is not None:
                    currency = "人民币"
                    unit_price = (old_actual / quantity) if quantity else old_actual
                    total_price = round(unit_price * quantity, 2) if unit_price is not None else None
                    confirmed = 1
                connection.execute(
                    """
                    INSERT INTO task_purchase_items(
                        task_id, source_record_id, row_order, applicant, product_name,
                        package_type, quantity, duration, account, company_account, actual_purchase_date,
                        currency, unit_price, total_price, exchange_rate_snapshot, total_rmb, remark, confirmed
                    ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?)
                    """,
                    (
                        task_id, source_record_id, str(task["applicant"] or ""),
                        str(task["product_name"] or ""), str(task["spec_model"] or ""),
                        quantity, str(task["duration"] or ""),
                        str(task["account"] or "待确认"), str(task["company_account"] or "待确认"), "",
                        currency, unit_price, total_price, rate,
                        _detail_total_rmb(currency, total_price, rate) if confirmed else None, confirmed,
                    ),
                )

            # 多人任务顶部“需求人”使用 AI C 已识别的人员列表。
            if ai_rows:
                applicants = []
                for ai in ai_rows:
                    name = str(ai["applicant"] or "").strip()
                    if name and name not in applicants:
                        applicants.append(name)
                if applicants:
                    connection.execute(
                        "UPDATE procurement_tasks SET applicant=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        ("、".join(applicants), task_id),
                    )
            connection.commit()

    recalculate_task_actual_total(task_id)
    return fetch_task_purchase_items(task_id)


def _parse_iso_date(value: object) -> date | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _duration_months(value: object) -> int | None:
    raw = str(value or "").strip().lower()
    if not raw:
        return None
    match = re.search(r"(\d+)\s*(?:个月|月)", raw)
    if match:
        return int(match.group(1))
    if "半年" in raw:
        return 6
    if any(token in raw for token in ["一年", "1年", "年付", "年度", "12个月"]):
        return 12
    return None


def _add_months_to_date(start: date, months: int) -> date:
    index = start.month - 1 + int(months)
    year = start.year + index // 12
    month = index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _sync_record_subscription_dates(connection: sqlite3.Connection, task_id: int) -> None:
    task = connection.execute(
        "SELECT ledger_record_id FROM procurement_tasks WHERE id=?",
        (int(task_id),),
    ).fetchone()
    if task is None or task["ledger_record_id"] is None:
        return

    rows = connection.execute(
        """
        SELECT actual_purchase_date, duration, account, company_account
        FROM task_purchase_items
        WHERE task_id=?
        ORDER BY row_order ASC, id ASC
        """,
        (int(task_id),),
    ).fetchall()

    dates: list[date] = []
    end_dates: list[date] = []
    accounts: list[str] = []
    company_values: list[str] = []
    for row in rows:
        actual = _parse_iso_date(row["actual_purchase_date"])
        if actual:
            dates.append(actual)
            months = _duration_months(row["duration"])
            if months:
                end_dates.append(_add_months_to_date(actual, months))
        account = str(row["account"] or "").strip()
        if account and account != "待确认" and account not in accounts:
            accounts.append(account)
        company_value = str(row["company_account"] or "").strip()
        if company_value and company_value != "待确认" and company_value not in company_values:
            company_values.append(company_value)

    actual_date = min(dates).isoformat() if dates else ""
    subscription_start = actual_date
    subscription_end = max(end_dates).isoformat() if end_dates else ""
    account_text = "；".join(accounts) if accounts else "待确认"
    company_text = company_values[0] if len(company_values) == 1 else ("待确认" if not company_values else "混合")

    connection.execute(
        """
        UPDATE records
        SET actual_purchase_date=?, subscription_start_date=?, subscription_end_date=?,
            account=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=?
        """,
        (actual_date, subscription_start, subscription_end, account_text, int(task["ledger_record_id"])),
    )
    connection.execute(
        """
        UPDATE procurement_tasks
        SET actual_purchase_date=?, account=?, company_account=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=?
        """,
        (actual_date, account_text, company_text, int(task_id)),
    )


def update_task_purchase_items(rows: list[dict[str, object]], *, confirm: bool = True) -> None:
    """保存实际采购明细；确认后同步 AI台账C端及采购台账日期。"""
    if not rows:
        return
    touched_tasks: set[int] = set()
    with get_connection() as connection:
        default_rate = _setting_exchange_rate(connection)
        for row in rows:
            item_id = int(row["id"])
            current = connection.execute(
                "SELECT * FROM task_purchase_items WHERE id=?",
                (item_id,),
            ).fetchone()
            if current is None:
                continue
            task_id = int(current["task_id"])
            touched_tasks.add(task_id)
            currency = _normalize_currency(row.get("currency", current["currency"]))
            quantity = _to_float_or_none(current["quantity"]) or 1.0
            unit_price = _to_float_or_none(row.get("unit_price", current["unit_price"]))
            total_price = round(unit_price * quantity, 2) if unit_price is not None else None
            rate = _to_float_or_none(current["exchange_rate_snapshot"]) or default_rate
            account = str(row.get("account", current["account"]) or "待确认").strip() or "待确认"
            company_account = str(row.get("company_account", current["company_account"]) or "待确认").strip() or "待确认"
            if company_account not in {"待确认", "是", "否"}:
                company_account = "待确认"
            actual_purchase_date = str(row.get("actual_purchase_date", current["actual_purchase_date"]) or "").strip()
            if actual_purchase_date and _parse_iso_date(actual_purchase_date) is None:
                raise ValueError(f"实际采购日期格式不正确：{actual_purchase_date}，请填写 YYYY-MM-DD")

            complete = (
                currency in {"人民币", "美元"}
                and unit_price is not None
                and total_price is not None
                and bool(actual_purchase_date)
            )
            is_confirmed = bool(complete and confirm)
            total_rmb = _detail_total_rmb(currency, total_price, rate) if is_confirmed else None
            remark = str(row.get("remark", current["remark"]) or "").strip()
            connection.execute(
                """
                UPDATE task_purchase_items
                SET currency=?, unit_price=?, total_price=?, exchange_rate_snapshot=?,
                    total_rmb=?, account=?, company_account=?, actual_purchase_date=?,
                    remark=?, confirmed=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (
                    currency, unit_price, total_price, rate, total_rmb,
                    account, company_account, actual_purchase_date,
                    remark, 1 if is_confirmed else 0, item_id,
                ),
            )
            ai_c_row_id = current["ai_c_row_id"]
            if ai_c_row_id is not None:
                connection.execute(
                    """
                    UPDATE ai_c_ledger
                    SET currency=?, unit_price=?, total_price=?, account=?, company_account=?,
                        updated_at=CURRENT_TIMESTAMP
                    WHERE id=?
                    """,
                    (
                        currency if is_confirmed else "",
                        unit_price if is_confirmed else None,
                        total_price if is_confirmed else None,
                        account,
                        company_account,
                        int(ai_c_row_id),
                    ),
                )

        for task_id in touched_tasks:
            _sync_record_subscription_dates(connection, task_id)
        connection.commit()

    for task_id in touched_tasks:
        recalculate_task_actual_total(task_id)

def bulk_update_task_purchase_items(task_id: int, currency: str, unit_price: object) -> None:
    """批量给一个任务的全部明细设置相同币种和实际单价。"""
    items = ensure_task_purchase_items(task_id)
    price = _to_float_or_none(unit_price)
    rows: list[dict[str, object]] = []
    for _, item in items.iterrows():
        qty = _to_float_or_none(item.get("quantity")) or 1.0
        rows.append({
            "id": int(item["id"]),
            "currency": currency,
            "unit_price": price,
            "total_price": round(price * qty, 2) if price is not None else None,
            "account": item.get("account") or "待确认",
            "company_account": item.get("company_account") or "待确认",
            "actual_purchase_date": item.get("actual_purchase_date") or "",
            "remark": item.get("remark") or "",
        })
    update_task_purchase_items(rows)


def task_purchase_items_complete(task_id: int) -> tuple[bool, str]:
    items = ensure_task_purchase_items(task_id)
    if items.empty:
        return False, "没有可确认的实际采购明细，暂时不能完成任务。"
    missing: list[str] = []
    for _, row in items.iterrows():
        currency = _normalize_currency(row.get("currency"))
        unit_price = _to_float_or_none(row.get("unit_price"))
        total_price = _to_float_or_none(row.get("total_price"))
        confirmed = int(row.get("confirmed") or 0) == 1
        actual_purchase_date = str(row.get("actual_purchase_date") or "").strip()
        if currency not in {"人民币", "美元"} or unit_price is None or total_price is None or not actual_purchase_date or not confirmed:
            label = str(row.get("applicant") or row.get("product_name") or f"明细{row.get('row_order')}")
            missing.append(label)
    if missing:
        return False, "还有实际采购明细未填写完整：" + "、".join(missing) + "。请填写币种、实际单价、实际采购日期并确认真实采购金额后再完成。"
    return True, ""


def recalculate_task_actual_total(task_id: int) -> float:
    """按已确认明细折算人民币，并写回旧总额字段供看板/周报兼容使用。"""
    task_id = int(task_id)
    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT total_rmb FROM task_purchase_items
            WHERE task_id=? AND confirmed=1 AND total_rmb IS NOT NULL
            """,
            (task_id,),
        ).fetchall()
        total = round(sum(float(row["total_rmb"] or 0) for row in rows), 2)
        connection.execute(
            "UPDATE procurement_tasks SET actual_purchase_amount_rmb=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
            (total if rows else None, task_id),
        )
        connection.commit()
    return total


def task_purchase_summary(task_id: int) -> dict[str, float]:
    items = ensure_task_purchase_items(task_id)
    summary = {"美元": 0.0, "人民币": 0.0, "折算人民币": 0.0}
    if items.empty:
        return summary
    for _, row in items.iterrows():
        if int(row.get("confirmed") or 0) != 1:
            continue
        currency = _normalize_currency(row.get("currency"))
        total_price = _to_float_or_none(row.get("total_price")) or 0.0
        if currency in {"美元", "人民币"}:
            summary[currency] += total_price
        total_rmb = _to_float_or_none(row.get("total_rmb")) or 0.0
        summary["折算人民币"] += total_rmb
    return {key: round(value, 2) for key, value in summary.items()}


def _task_no_sequence(task_no: object, task_date: str) -> int:
    """读取 ITYYYYMMDD-XX 的 XX；异常编号排在当天最后。"""
    raw = str(task_no or "").strip()
    prefix = f"IT{task_date.replace('-', '')}-"
    if raw.startswith(prefix):
        try:
            return int(raw[len(prefix):])
        except ValueError:
            pass
    return 10**9


def _replace_task_no_prefix(folder_name: str, new_task_no: str) -> str:
    """只替换文件夹开头的 IT 编号，保留用户手动修改的其余名称。"""
    name = str(folder_name or "").strip()
    if not name:
        return new_task_no
    if re.match(r"^IT\d{8}-\d+", name):
        return re.sub(r"^IT\d{8}-\d+", new_task_no, name, count=1)
    return f"{new_task_no} {name}".strip()


def _unique_archived_folder(path: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = path.with_name(f"{path.name}_已删除_{stamp}")
    counter = 2
    while candidate.exists():
        candidate = path.with_name(f"{path.name}_已删除_{stamp}_{counter}")
        counter += 1
    return candidate


def _archive_deleted_task_folder(connection: sqlite3.Connection, task: sqlite3.Row) -> None:
    """删除任务时不删真实文件，只把原任务文件夹改名为“已删除”归档。"""
    task_id = int(task["id"])
    folder_text = str(task["folder_path"] or "").strip()
    if not folder_text:
        return
    old_path = Path(folder_text)
    if not old_path.exists() or not old_path.is_dir():
        return

    archived_path = _unique_archived_folder(old_path)
    old_path.rename(archived_path)
    connection.execute(
        """
        UPDATE procurement_tasks
        SET folder_name=?, folder_path=?, updated_at=CURRENT_TIMESTAMP
        WHERE id=?
        """,
        (archived_path.name, str(archived_path), task_id),
    )

    # 被删除任务的附件记录仍保留用于追溯，因此同步其真实路径。
    file_rows = connection.execute(
        "SELECT id, file_path FROM task_files WHERE task_id=?",
        (task_id,),
    ).fetchall()
    for file_row in file_rows:
        file_text = str(file_row["file_path"] or "").strip()
        if not file_text:
            continue
        file_path = Path(file_text)
        try:
            relative = file_path.relative_to(old_path)
        except ValueError:
            continue
        connection.execute(
            "UPDATE task_files SET file_path=? WHERE id=?",
            (str(archived_path / relative), int(file_row["id"])),
        )


def _resequence_tasks_for_date(connection: sqlite3.Connection, task_date: str) -> None:
    """删除后把当天剩余 IT 编号压缩为 01..N，并同步真实文件夹。

    例如 01/02/03/04/06 -> 01/02/03/04/05。
    内部 id/task_uuid 不变，所以 AI C、附件和采购台账关联不会串。
    """
    rows = connection.execute(
        """
        SELECT * FROM procurement_tasks
        WHERE task_date=? AND deleted=0
        ORDER BY id ASC
        """,
        (task_date,),
    ).fetchall()
    ordered = sorted(
        rows,
        key=lambda row: (_task_no_sequence(row["task_no"], task_date), int(row["id"])),
    )
    prefix = task_date.replace("-", "")

    changes: list[dict[str, object]] = []
    for seq, row in enumerate(ordered, start=1):
        old_no = str(row["task_no"] or "")
        new_no = f"IT{prefix}-{seq:02d}"
        if old_no == new_no:
            continue
        old_folder_text = str(row["folder_path"] or "").strip()
        old_folder = Path(old_folder_text) if old_folder_text else None
        current_name = str(row["folder_name"] or (old_folder.name if old_folder else "")).strip()
        new_name = _replace_task_no_prefix(current_name, new_no)
        changes.append({
            "id": int(row["id"]),
            "old_no": old_no,
            "new_no": new_no,
            "old_folder": old_folder,
            "new_name": new_name,
            "temp_folder": None,
            "new_folder": None,
        })

    if not changes:
        return

    # 两阶段改名，避免 03->02、04->03 时目标目录暂时被占用。
    moved: list[dict[str, object]] = []
    try:
        for change in changes:
            old_folder = change["old_folder"]
            if not isinstance(old_folder, Path) or not old_folder.exists() or not old_folder.is_dir():
                continue
            temp = old_folder.with_name(f".__oa_reseq__{uuid.uuid4().hex}_{old_folder.name}")
            old_folder.rename(temp)
            change["temp_folder"] = temp
            moved.append(change)

        for change in changes:
            temp = change.get("temp_folder")
            if not isinstance(temp, Path):
                continue
            final_path = temp.parent / str(change["new_name"])
            if final_path.exists():
                raise FileExistsError(f"重排 IT 编号时目标文件夹已存在：{final_path}")
            temp.rename(final_path)
            change["new_folder"] = final_path
    except Exception:
        # 尽量把已经进入临时状态的文件夹恢复，避免留下隐藏临时目录。
        for change in reversed(moved):
            temp = change.get("temp_folder")
            old_folder = change.get("old_folder")
            new_folder = change.get("new_folder")
            try:
                if isinstance(new_folder, Path) and new_folder.exists() and isinstance(old_folder, Path):
                    new_folder.rename(old_folder)
                elif isinstance(temp, Path) and temp.exists() and isinstance(old_folder, Path):
                    temp.rename(old_folder)
            except OSError:
                pass
        raise

    for change in changes:
        task_id = int(change["id"])
        new_no = str(change["new_no"])
        new_name = str(change["new_name"])
        old_folder = change.get("old_folder")
        new_folder = change.get("new_folder")

        if isinstance(new_folder, Path):
            connection.execute(
                """
                UPDATE procurement_tasks
                SET task_no=?, folder_name=?, folder_path=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (new_no, new_name, str(new_folder), task_id),
            )
            file_rows = connection.execute(
                "SELECT id, file_path FROM task_files WHERE task_id=?",
                (task_id,),
            ).fetchall()
            for file_row in file_rows:
                file_text = str(file_row["file_path"] or "").strip()
                if not file_text or not isinstance(old_folder, Path):
                    continue
                file_path = Path(file_text)
                try:
                    relative = file_path.relative_to(old_folder)
                except ValueError:
                    continue
                connection.execute(
                    "UPDATE task_files SET file_path=? WHERE id=?",
                    (str(new_folder / relative), int(file_row["id"])),
                )
        else:
            connection.execute(
                """
                UPDATE procurement_tasks
                SET task_no=?, folder_name=?, updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                """,
                (new_no, new_name, task_id),
            )

def delete_task(task_id: int) -> str | None:
    """彻底删除采购任务及关联数据，并删除本地任务文件夹。

    返回可选警告；正常删除返回 None。
    """
    task_id = int(task_id)
    quarantine: Path | None = None
    original_folder: Path | None = None

    with get_connection() as connection:
        task = connection.execute(
            "SELECT * FROM procurement_tasks WHERE id=?",
            (task_id,),
        ).fetchone()
        if task is None:
            return None

        task_date = str(task["task_date"] or date.today().isoformat())
        ledger_record_id = int(task["ledger_record_id"]) if task["ledger_record_id"] is not None else None
        folder_text = str(task["folder_path"] or "").strip()
        if folder_text:
            candidate = Path(folder_text)
            if candidate.exists() and candidate.is_dir():
                original_folder = candidate
                quarantine = candidate.with_name(f".__oa_delete__{uuid.uuid4().hex}_{candidate.name}")
                candidate.rename(quarantine)

        try:
            connection.execute("DELETE FROM task_files WHERE task_id=?", (task_id,))
            connection.execute("DELETE FROM task_purchase_items WHERE task_id=?", (task_id,))
            if ledger_record_id is not None:
                connection.execute("DELETE FROM ai_c_ledger WHERE source_record_id=?", (ledger_record_id,))
                connection.execute("DELETE FROM records WHERE id=?", (ledger_record_id,))
            connection.execute("DELETE FROM procurement_tasks WHERE id=?", (task_id,))

            _resequence_tasks_for_date(connection, task_date)
            connection.commit()
        except Exception:
            connection.rollback()
            if quarantine is not None and quarantine.exists() and original_folder is not None and not original_folder.exists():
                try:
                    quarantine.rename(original_folder)
                except OSError:
                    pass
            raise

    if quarantine is not None and quarantine.exists():
        try:
            shutil.rmtree(quarantine)
        except OSError as exc:
            failed = quarantine.with_name(quarantine.name.replace(".__oa_delete__", "删除失败_", 1))
            try:
                quarantine.rename(failed)
            except OSError:
                failed = quarantine
            return f"数据库已删除，但本地文件夹被占用，未能彻底删除：{failed}（{exc}）"
    return None
def find_task_by_ledger_record(record_id: int) -> dict[str, object] | None:
    with get_connection() as connection:
        row = connection.execute(
            "SELECT * FROM procurement_tasks WHERE ledger_record_id=? AND deleted=0 LIMIT 1",
            (int(record_id),),
        ).fetchone()
    return dict(row) if row else None


def add_task_file(
    task_id: int,
    category: str,
    original_name: str,
    saved_name: str,
    file_path: str,
    remark: str = "",
    user_name: str = "",
) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO task_files(
                task_id, category, original_name, saved_name, file_path, remark, user_name
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (int(task_id), category, original_name, saved_name, file_path, remark, user_name),
        )
        connection.commit()


def fetch_task_files(task_id: int) -> pd.DataFrame:
    with get_connection() as connection:
        return pd.read_sql_query(
            "SELECT * FROM task_files WHERE task_id=? ORDER BY created_at DESC, id DESC",
            connection,
            params=[int(task_id)],
        )


def update_task_file(
    file_id: int,
    *,
    category: str,
    saved_name: str,
    file_path: str,
    remark: str,
    user_name: str = "",
    original_name: str | None = None,
) -> None:
    with get_connection() as connection:
        connection.execute(
            """
            UPDATE task_files
            SET category=?, saved_name=?, file_path=?, remark=?, user_name=?,
                original_name=COALESCE(?, original_name)
            WHERE id=?
            """,
            (category, saved_name, file_path, remark, user_name, original_name, int(file_id)),
        )
        connection.commit()


def delete_task_file(file_id: int) -> None:
    with get_connection() as connection:
        connection.execute("DELETE FROM task_files WHERE id=?", (int(file_id),))
        connection.commit()


# ------------------------- 固定价格库 -------------------------

def fetch_price_rules() -> pd.DataFrame:
    with get_connection() as connection:
        return pd.read_sql_query(
            "SELECT * FROM price_rules WHERE active=1 ORDER BY product_name, package_name, months",
            connection,
        )


def replace_price_rules(rows: list[dict[str, object]]) -> None:
    with get_connection() as connection:
        connection.execute("UPDATE price_rules SET active=0")
        for row in rows:
            product = str(row.get("产品") or "").strip()
            package = str(row.get("套餐") or "").strip()
            if not product or not package:
                continue
            months = int(float(row.get("周期（月）") or 1))
            currency = str(row.get("币种") or "美元").strip()
            price = float(row.get("固定价格") or 0)
            link = str(row.get("链接") or "").strip()
            connection.execute(
                """
                INSERT INTO price_rules(product_name, package_name, months, currency, price, purchase_link, active)
                VALUES (?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(product_name, package_name, months) DO UPDATE SET
                    currency=excluded.currency,
                    price=excluded.price,
                    purchase_link=excluded.purchase_link,
                    active=1
                """,
                (product, package, months, currency, price, link),
            )
        connection.commit()


# ------------------------- AI台账C端 --------------------------

def insert_ai_c_rows(rows: list[dict[str, object]], record_date: str, source_record_id: int | None = None) -> int:
    if not rows:
        return 0
    with get_connection() as connection:
        # 防止同一采购记录重复生成。
        if source_record_id is not None:
            connection.execute("DELETE FROM ai_c_ledger WHERE source_record_id=?", (int(source_record_id),))
        for index, row in enumerate(rows, start=1):
            connection.execute(
                """
                INSERT INTO ai_c_ledger(
                    record_date, source_record_id, row_order, approval_flow, company_entity,
                    application_department, application_group, job_title, applicant, purchase_detail,
                    ai_name, package_type, account_quantity, subscription_type, account, company_account,
                    currency, unit_price, total_price, payment_date, remark, purchaser, invoice_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_date, source_record_id, index,
                    row.get("审批流", ""), row.get("公司主体", ""), row.get("申请部门", ""),
                    row.get("申请组", ""), row.get("岗位", ""), row.get("申请人", ""),
                    row.get("采购详情", ""), row.get("AI软件/模型名称", ""), row.get("套餐/会员类型", ""),
                    row.get("账号数量", 1), row.get("订阅/充值类型", ""),
                    row.get("账号", "待确认"), row.get("公司账号（是/否）", "待确认"), row.get("币种", ""),
                    row.get("单价（元）"), row.get("总价（元）"), row.get("付款日期", ""),
                    row.get("备注", ""), row.get("采购人", ""), row.get("开票情况", "无票"),
                ),
            )
        connection.commit()
    return len(rows)


def fetch_ai_c_rows() -> pd.DataFrame:
    with get_connection() as connection:
        return pd.read_sql_query(
            "SELECT * FROM ai_c_ledger ORDER BY record_date DESC, id DESC",
            connection,
        )


def update_ai_c_rows(rows: list[dict[str, object]]) -> None:
    field_map = {
        "审批流": "approval_flow", "公司主体": "company_entity", "申请部门": "application_department",
        "申请组": "application_group", "岗位": "job_title", "申请人": "applicant", "采购详情": "purchase_detail",
        "AI软件/模型名称": "ai_name", "套餐/会员类型": "package_type", "账号数量": "account_quantity",
        "订阅/充值类型": "subscription_type", "账号": "account", "公司账号（是/否）": "company_account",
        "币种": "currency", "单价（元）": "unit_price",
        "总价（元）": "total_price", "付款日期": "payment_date", "备注": "remark",
        "采购人": "purchaser", "开票情况": "invoice_status",
    }
    with get_connection() as connection:
        for row in rows:
            row_id = int(row["id"])
            payload = {db: row.get(ui) for ui, db in field_map.items()}
            clause = ",".join(f'"{k}"=?' for k in payload)
            connection.execute(
                f"UPDATE ai_c_ledger SET {clause}, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                list(payload.values()) + [row_id],
            )
        connection.commit()


def delete_ai_c_row(row_id: int) -> None:
    with get_connection() as connection:
        connection.execute(
            "UPDATE task_purchase_items SET ai_c_row_id=NULL WHERE ai_c_row_id=?",
            (int(row_id),),
        )
        connection.execute("DELETE FROM ai_c_ledger WHERE id=?", (int(row_id),))
        connection.commit()
