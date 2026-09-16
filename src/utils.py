"""通用小工具。"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import re
import uuid


def to_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text:
        return None
    try:
        return Decimal(text)
    except (InvalidOperation, ValueError):
        return None


def to_float(value: object) -> float | None:
    number = to_decimal(value)
    return float(number) if number is not None else None


def format_number(value: object, places: int = 2, keep_trailing: bool = False) -> str:
    number = to_decimal(value)
    if number is None:
        return ""
    quantum = Decimal("1").scaleb(-places)
    rounded = number.quantize(quantum, rounding=ROUND_HALF_UP)
    text = format(rounded, f".{places}f")
    if keep_trailing:
        return text
    return text.rstrip("0").rstrip(".") if "." in text else text


def calculate_rmb(original_amount: object, currency: str, exchange_rate: object) -> float | None:
    amount = to_decimal(original_amount)
    if amount is None:
        return None
    if currency == "人民币":
        return float(amount)
    if currency == "美元":
        rate = to_decimal(exchange_rate)
        if rate is None:
            return None
        return float((amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return None


def clean_text(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() in {"nan", "none", "nat"}:
        return ""
    return text


def safe_filename(filename: str) -> str:
    filename = Path(filename).name
    filename = re.sub(r'[<>:"/\\|?*]+', "_", filename)
    filename = re.sub(r"\s+", " ", filename).strip().rstrip(".")
    return filename or "文件"


def safe_folder_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", str(name or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip().rstrip(".")
    return cleaned[:180] or "未命名采购任务"


def save_uploaded_file(file_bytes: bytes, filename: str, upload_root: Path) -> Path:
    today_folder = upload_root / datetime.now().strftime("%Y%m%d")
    today_folder.mkdir(parents=True, exist_ok=True)
    cleaned_name = safe_filename(filename)
    unique_name = f"{uuid.uuid4().hex[:8]}_{cleaned_name}"
    target_path = today_folder / unique_name
    target_path.write_bytes(file_bytes)
    return target_path


def parse_date(value: object) -> date | None:
    text = clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})", text)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
