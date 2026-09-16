"""采购任务本地文件和凭证归档。

V2.3 规则：
- 任务文件夹里直接放文件，不再创建“01_订单截图”等子文件夹；
- 不再生成“任务信息.txt”；
- 默认文件名按类别命名，例如“付款凭证.png”；
- 同类多文件自动追加 _2、_3；
- 文件名、类别、备注都可以在任务页修改。
"""

from __future__ import annotations

import base64
import os
from pathlib import Path
import re

from src.utils import safe_filename, safe_folder_name


FILE_CATEGORIES = ["订单截图", "付款凭证", "发票", "其他"]
LEGACY_SUBFOLDERS = ["01_订单截图", "02_付款凭证", "03_其他凭证"]


def _duration_label(duration: object) -> str:
    return str(duration or "").strip()


def suggested_folder_name(task: dict[str, object]) -> str:
    task_no = str(task.get("task_no") or "")
    company = str(task.get("company_entity") or "待补充主体")
    product = str(task.get("product_name") or "待补充产品")
    spec = str(task.get("spec_model") or "").strip()
    quantity = task.get("quantity")
    try:
        q = int(float(quantity or 1))
    except (TypeError, ValueError):
        q = 1
    duration = _duration_label(task.get("duration"))
    applicant = str(task.get("applicant") or "待补充需求人")

    product_spec = product
    if spec:
        spec_parts = [
            part.strip()
            for part in re.split(r"[；;,，+/]+", spec)
            if part.strip()
        ]
        missing_parts = [
            part for part in spec_parts
            if part.lower() not in product.lower()
        ]
        if missing_parts:
            product_spec = f"{product_spec} {' '.join(missing_parts)}".strip()

    suffix = f"{q}个账户"
    if duration:
        suffix += duration

    return safe_folder_name(
        f"{task_no}【{company}】{product_spec} {suffix}-{applicant}"
    )


def cleanup_legacy_layout(folder: Path) -> None:
    """清理旧版自动生成但用户已明确不要的空目录和任务信息文件。

    为避免误删真实凭证，只删除空的旧子文件夹；如果旧子文件夹里已经有文件，
    保留原内容，用户可以在任务页面逐个修改/迁移。
    """
    info = folder / "任务信息.txt"
    try:
        if info.exists():
            info.unlink()
    except OSError:
        pass

    for name in LEGACY_SUBFOLDERS:
        legacy = folder / name
        try:
            if legacy.exists() and legacy.is_dir() and not any(legacy.iterdir()):
                legacy.rmdir()
        except OSError:
            pass


def ensure_task_folder(
    task: dict[str, object],
    archive_root: str,
    folder_name: str | None = None,
) -> Path:
    root_text = str(archive_root or "").strip()
    if not root_text:
        raise ValueError("今天的采购归档目录还没有设置，请先到“系统设置”填写。")

    root = Path(root_text).expanduser()
    root.mkdir(parents=True, exist_ok=True)

    name = safe_folder_name(folder_name or suggested_folder_name(task))
    target = root / name
    target.mkdir(parents=True, exist_ok=True)
    cleanup_legacy_layout(target)
    return target


def rename_task_folder(
    old_folder,
    archive_root,
    new_name,
):
    """
    重命名任务文件夹
    """

    from pathlib import Path

    old_path = Path(old_folder)

    if not old_path.exists():
        raise FileNotFoundError(
            "原任务文件夹不存在"
        )

    new_path = old_path.parent / new_name

    # 已经是目标名称
    if old_path == new_path:
        return new_path

    # 防止覆盖已有文件夹
    if new_path.exists():
        raise FileExistsError(
            f"目标文件夹已存在：{new_path.name}"
        )

    old_path.rename(new_path)

    return new_path


def _extension_from_name(name: str, default: str = ".png") -> str:
    suffix = Path(str(name or "")).suffix
    return suffix if suffix else default


def _next_available_name(folder: Path, base_name: str, extension: str) -> Path:
    clean_base = safe_filename(base_name).strip(" .") or "附件"
    ext = extension if extension.startswith(".") else f".{extension}" if extension else ""
    candidate = folder / f"{clean_base}{ext}"
    index = 2
    while candidate.exists():
        candidate = folder / f"{clean_base}_{index}{ext}"
        index += 1
    return candidate


def save_attachment(
    folder_path: str,
    category: str,
    file_bytes: bytes,
    original_name: str,
    desired_name: str | None = None,
) -> Path:
    """直接保存到任务根目录。

    默认按类别命名：订单截图 / 付款凭证 / 发票。
    用户也可以在上传前填写自己的文件名。
    """
    folder_text = str(folder_path or "").strip()
    if not folder_text:
        raise FileNotFoundError("任务文件夹尚未创建。")
    folder = Path(folder_text)
    if not folder.exists():
        raise FileNotFoundError("任务文件夹不存在，请先创建/修复任务文件夹。")

    cleanup_legacy_layout(folder)
    safe_category = category if category in FILE_CATEGORIES else "附件"
    ext = _extension_from_name(original_name)
    raw_desired = str(desired_name or "").strip()
    if raw_desired:
        desired_path = Path(safe_filename(raw_desired))
        base = desired_path.stem or safe_category
        ext = desired_path.suffix or ext
    else:
        base = safe_category

    target = _next_available_name(folder, base, ext)
    target.write_bytes(file_bytes)
    return target


def rename_attachment(file_path: str, task_folder_path: str, new_name: str) -> Path:
    """修改真实文件名，并把旧版子目录文件迁移到任务根目录。"""
    old = Path(str(file_path or "")).expanduser()
    if not old.exists():
        raise FileNotFoundError(f"找不到原文件：{old}")
    root = Path(str(task_folder_path or "")).expanduser()
    if not root.exists():
        raise FileNotFoundError("任务文件夹不存在。")

    clean = safe_filename(str(new_name or "").strip())
    if not clean:
        raise ValueError("文件名不能为空。")
    candidate = Path(clean)
    if not candidate.suffix:
        candidate = candidate.with_suffix(old.suffix)
    target = root / candidate.name

    if old.resolve() == target.resolve():
        return old
    if target.exists():
        raise FileExistsError(f"目标文件已存在：{target.name}")
    old.rename(target)
    cleanup_legacy_layout(root)
    return target


def replace_attachment(
    file_path: str,
    task_folder_path: str,
    file_bytes: bytes,
    original_name: str,
    desired_name: str,
) -> Path:
    """用新上传文件替换原附件，并允许扩展名随新文件变化。"""
    old = Path(str(file_path or "")).expanduser()
    root = Path(str(task_folder_path or "")).expanduser()
    if not root.exists():
        raise FileNotFoundError("任务文件夹不存在。")

    clean = safe_filename(str(desired_name or "").strip())
    if not clean:
        raise ValueError("文件名不能为空。")
    new_ext = _extension_from_name(original_name, old.suffix or ".bin")
    candidate = Path(clean)
    if not candidate.suffix:
        candidate = candidate.with_suffix(new_ext)
    target = root / candidate.name

    if target.exists() and (not old.exists() or target.resolve() != old.resolve()):
        raise FileExistsError(f"目标文件已存在：{target.name}")
    target.write_bytes(file_bytes)
    if old.exists() and old.resolve() != target.resolve():
        old.unlink()
    cleanup_legacy_layout(root)
    return target


def delete_attachment(file_path: str) -> None:
    path = Path(str(file_path or "")).expanduser()
    if path.exists() and path.is_file():
        path.unlink()
    parent = path.parent
    if parent.name in LEGACY_SUBFOLDERS:
        try:
            if not any(parent.iterdir()):
                parent.rmdir()
        except OSError:
            pass


def decode_clipboard_image(payload: dict[str, object]) -> tuple[bytes, str] | None:
    if not isinstance(payload, dict):
        return None
    data_url = str(payload.get("data_url") or "")
    if not data_url.startswith("data:image/") or "," not in data_url:
        return None
    header, encoded = data_url.split(",", 1)
    mime_match = re.match(r"data:image/([a-zA-Z0-9.+-]+);base64", header)
    ext = mime_match.group(1) if mime_match else "png"
    if ext == "jpeg":
        ext = "jpg"
    try:
        data = base64.b64decode(encoded)
    except Exception:
        return None
    name = str(payload.get("name") or f"剪贴板截图.{ext}")
    return data, name


def open_folder(path: str) -> None:
    path_text = str(path or "").strip()
    if not path_text:
        raise FileNotFoundError("任务文件夹尚未创建。")
    folder = Path(path_text)
    if not folder.exists():
        raise FileNotFoundError("本地任务文件夹不存在。")
    if os.name == "nt":
        os.startfile(str(folder))  # type: ignore[attr-defined]
    elif os.name == "posix":
        import subprocess
        subprocess.Popen(["xdg-open", str(folder)])
    else:
        raise RuntimeError("当前系统暂不支持一键打开文件夹。")
