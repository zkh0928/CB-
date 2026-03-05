# -*- coding: utf-8 -*-
"""
文件上传 API
"""
import os
from datetime import datetime
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user, login_required
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename
from ..extensions import cache, db
from ..models.platform_revenue import PlatformRevenue
from ..models.profit_summary import ProfitSummary
from ..models.warehouse_cost import WarehouseCost

upload_bp = Blueprint("upload", __name__)

SUPPORTED_PLATFORMS = ["amazon", "temu", "shein", "aliexpress"]
_WAREHOUSE_CACHE = None


def _supported_warehouses():
    global _WAREHOUSE_CACHE
    if _WAREHOUSE_CACHE is None:
        try:
            from ..services.file_service import FileService

            _WAREHOUSE_CACHE = FileService().get_supported_warehouse_types()
        except Exception:
            _WAREHOUSE_CACHE = ["上海货盘", "TSP", "京东", "海洋", "G7"]
    return _WAREHOUSE_CACHE


def allowed_file(filename, allowed_extensions=None):
    """检查文件扩展名。"""
    if allowed_extensions is None:
        allowed_extensions = current_app.config["ALLOWED_EXTENSIONS"]
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed_extensions


def _get_upload_limits():
    total_mb = int(current_app.config.get("UPLOAD_MAX_CONTENT_MB", 128) or 128)
    single_mb = int(current_app.config.get("UPLOAD_SINGLE_FILE_MB", 32) or 32)
    batch_max_files = int(current_app.config.get("UPLOAD_BATCH_MAX_FILES", 50) or 50)
    return total_mb, single_mb, batch_max_files


def _get_file_size(file_storage) -> int:
    """获取上传文件大小（字节），不消费流。"""
    try:
        stream = file_storage.stream
        if stream is None or not stream.seekable():
            return 0
        current_pos = stream.tell()
        stream.seek(0, os.SEEK_END)
        size = int(stream.tell())
        stream.seek(current_pos)
        return size
    except Exception:
        return 0


def _single_file_size_error(file_storage) -> str:
    """单文件大小校验，返回错误文本（无错误则返回空字符串）。"""
    _, single_mb, _ = _get_upload_limits()
    size = _get_file_size(file_storage)
    if size and size > single_mb * 1024 * 1024:
        return f"单个文件超过限制（{single_mb}MB）：{file_storage.filename}"
    return ""


def _too_large_response():
    """统一 413 响应。"""
    total_mb, single_mb, batch_max_files = _get_upload_limits()
    return (
        jsonify(
            {
                "success": False,
                "error": (
                    "上传失败：请求大小超过限制。"
                    f"当前限制：单文件<={single_mb}MB，"
                    f"单次最多{batch_max_files}个文件，总大小<={total_mb}MB。"
                ),
            }
        ),
        413,
    )


def _forbidden_response():
    return jsonify({"success": False, "error": "没有上传权限"}), 403


def _missing_file_response():
    return jsonify({"success": False, "error": "没有文件"}), 400


def _empty_filename_response():
    return jsonify({"success": False, "error": "没有选择文件"}), 400


def _validate_single_upload(file_storage, allowed_extensions):
    if file_storage is None:
        return _missing_file_response()
    if file_storage.filename == "":
        return _empty_filename_response()
    if not allowed_file(file_storage.filename, allowed_extensions):
        return jsonify({"success": False, "error": "文件类型不支持"}), 400

    size_error = _single_file_size_error(file_storage)
    if size_error:
        return jsonify({"success": False, "error": size_error}), 413

    return None


def _save_upload_file(file_storage):
    filename = secure_filename(file_storage.filename)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{timestamp}_{filename}"
    filepath = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
    file_storage.save(filepath)
    return filename, filepath


def _purge_upload_files(upload_folder: str):
    deleted = 0
    failed = 0
    root = Path(upload_folder)
    if not root.exists():
        return deleted, failed

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        try:
            path.unlink()
            deleted += 1
        except Exception:
            failed += 1
    return deleted, failed


def _parse_batch_file(file_service, filepath: str, batch_type: str, platform: str, warehouse: str):
    """
    Parse one uploaded file and return (ok, parse_type, result_or_error).
    """
    bt = (batch_type or "auto").strip().lower()
    warehouse_options = _supported_warehouses()

    if bt == "platform":
        target = (platform or "").strip().lower()
        if target not in SUPPORTED_PLATFORMS:
            return False, "platform", f"批量模式为平台时，platform 必须是 {SUPPORTED_PLATFORMS}"
        result = file_service.parse_platform_file(filepath, target)
        return True, "platform", result

    if bt == "warehouse":
        target = (warehouse or "").strip()
        if target not in warehouse_options:
            return False, "warehouse", f"批量模式为仓库时，warehouse 必须是 {warehouse_options}"
        result = file_service.parse_warehouse_file(filepath, target)
        return True, "warehouse", result

    # Auto mode: choose candidates by extension first, then fallback.
    filename = os.path.basename(filepath).lower()
    ext = os.path.splitext(filename)[1].lower()

    candidate_parsers = []
    if ext == ".csv":
        candidate_parsers.extend([("platform", p) for p in SUPPORTED_PLATFORMS])
        candidate_parsers.append(("warehouse", "auto"))
    elif ext == ".pdf":
        candidate_parsers.append(("warehouse", "auto"))
    else:
        candidate_parsers.append(("warehouse", "auto"))
        candidate_parsers.extend([("platform", p) for p in SUPPORTED_PLATFORMS])

    # Lightweight filename hints to improve hit rate.
    if "statement" in filename or "tsp" in filename:
        candidate_parsers = [("warehouse", "TSP")] + [c for c in candidate_parsers if c != ("warehouse", "TSP")]
    if "shanghai" in filename or "货盘" in filename:
        candidate_parsers = [("warehouse", "上海货盘")] + [c for c in candidate_parsers if c != ("warehouse", "上海货盘")]
    if "transaction" in filename or "amazon" in filename:
        candidate_parsers = [("platform", "amazon")] + [c for c in candidate_parsers if c != ("platform", "amazon")]

    errors = []
    for parse_type, target in candidate_parsers:
        try:
            if parse_type == "platform":
                result = file_service.parse_platform_file(filepath, target)
            else:
                result = file_service.parse_warehouse_file(filepath, target)
            return True, parse_type, result
        except Exception as e:
            errors.append(f"{parse_type}:{target} -> {str(e)}")

    return False, "auto", "；".join(errors[:3]) if errors else "自动识别失败"


@upload_bp.route("/platform", methods=["POST"])
@login_required
def upload_platform_file():
    """上传平台账单。"""
    try:
        if not current_user.can_edit():
            return _forbidden_response()

        if "file" not in request.files:
            return _missing_file_response()

        file = request.files["file"]
        validation_error = _validate_single_upload(file, {"csv", "xlsx", "xls"})
        if validation_error:
            return validation_error

        platform = request.form.get("platform", "amazon")

        filename, filepath = _save_upload_file(file)

        from ..services.file_service import FileService

        file_service = FileService()
        try:
            result = file_service.parse_platform_file(filepath, platform)
            skipped_due_to_phase2 = bool(result.get("skipped_due_to_phase2"))
            message = (
                "检测到同维度 Phase2 数据，已保留 Phase2 记录，本次上传未覆盖"
                if skipped_due_to_phase2
                else f"文件上传成功，解析了 {result['count']} 条记录"
            )
            return jsonify(
                {
                    "success": True,
                    "message": message,
                    "count": result["count"],
                    "skipped_due_to_phase2": skipped_due_to_phase2,
                    "file": filename,
                }
            )
        except ValueError as e:
            return jsonify({"success": False, "error": str(e)}), 400
        except Exception as e:
            return jsonify({"success": False, "error": f"文件解析失败: {str(e)}"}), 500

    except RequestEntityTooLarge:
        return _too_large_response()
    except Exception as e:
        current_app.logger.exception("平台账单上传失败: %s", e)
        return jsonify({"success": False, "error": f"上传失败: {str(e)}"}), 500


@upload_bp.route("/warehouse", methods=["POST"])
@login_required
def upload_warehouse_file():
    """上传仓库账单。"""
    try:
        if not current_user.can_edit():
            return _forbidden_response()

        if "file" not in request.files:
            return _missing_file_response()

        file = request.files["file"]
        validation_error = _validate_single_upload(file, {"csv", "xlsx", "xls", "pdf"})
        if validation_error:
            return validation_error

        warehouse = request.form.get("warehouse", "")

        filename, filepath = _save_upload_file(file)

        from ..services.file_service import FileService

        file_service = FileService()
        try:
            result = file_service.parse_warehouse_file(filepath, warehouse)
            skipped_due_to_phase2 = bool(result.get("skipped_due_to_phase2"))
            message = (
                "检测到同维度 Phase2 数据，已保留 Phase2 记录，本次上传未覆盖"
                if skipped_due_to_phase2
                else f"文件上传成功，解析了 {result['count']} 条记录"
            )
            return jsonify(
                {
                    "success": True,
                    "message": message,
                    "count": result["count"],
                    "skipped_due_to_phase2": skipped_due_to_phase2,
                    "file": filename,
                }
            )
        except ValueError as e:
            return jsonify({"success": False, "error": str(e)}), 400
        except Exception as e:
            return jsonify({"success": False, "error": f"文件解析失败: {str(e)}"}), 500

    except RequestEntityTooLarge:
        return _too_large_response()
    except Exception as e:
        current_app.logger.exception("仓库账单上传失败: %s", e)
        return jsonify({"success": False, "error": f"上传失败: {str(e)}"}), 500


@upload_bp.route("/phase2-summary", methods=["POST"])
@login_required
def upload_phase2_summary():
    """上传并导入 Phase2 标准化汇总报表（综合损益概览）。"""
    try:
        if not current_user.can_edit():
            return _forbidden_response()

        if "file" not in request.files:
            return _missing_file_response()

        file = request.files["file"]
        validation_error = _validate_single_upload(file, {"xlsx", "xls"})
        if validation_error:
            return validation_error
        if os.path.basename(file.filename).startswith("~$"):
            return (
                jsonify(
                    {
                        "success": False,
                        "error": "检测到Excel临时锁文件（~$开头），请关闭Excel后上传原始报表文件",
                    }
                ),
                400,
            )

        filename, filepath = _save_upload_file(file)

        from ..services.phase2_import_service import Phase2ImportService

        import_result = Phase2ImportService().import_profit_summary(filepath)
        return jsonify(
            {
                "success": True,
                "message": (
                    f"Phase2汇总导入完成：新增 {import_result['inserted']} 条，"
                    f"更新 {import_result['updated']} 条"
                ),
                "file": filename,
                "result": import_result,
            }
        )
    except ValueError as e:
        return jsonify({"success": False, "error": str(e)}), 400
    except RequestEntityTooLarge:
        return _too_large_response()
    except Exception as e:
        current_app.logger.exception("Phase2汇总导入失败: %s", e)
        return jsonify({"success": False, "error": f"导入失败: {str(e)}"}), 500


@upload_bp.route("/reset-data", methods=["POST"])
@login_required
def reset_finance_data():
    """Delete all imported finance records while keeping user accounts."""
    if not current_user.is_admin():
        return jsonify({"success": False, "error": "仅管理员可执行此操作"}), 403

    payload = request.get_json(silent=True) or {}
    confirm_text = str(payload.get("confirm") or "").strip().upper()
    if confirm_text != "RESET":
        return jsonify({"success": False, "error": "确认口令错误，请输入 RESET"}), 400

    clear_upload_files = bool(payload.get("clear_upload_files", False))
    deleted_upload_files = 0
    failed_upload_files = 0

    try:
        deleted_platform_rows = PlatformRevenue.query.delete(synchronize_session=False)
        deleted_cost_rows = WarehouseCost.query.delete(synchronize_session=False)
        deleted_profit_rows = ProfitSummary.query.delete(synchronize_session=False)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception("清空财务数据失败: %s", e)
        return jsonify({"success": False, "error": f"清空失败: {str(e)}"}), 500

    if clear_upload_files:
        deleted_upload_files, failed_upload_files = _purge_upload_files(current_app.config["UPLOAD_FOLDER"])

    try:
        cache.clear()
    except Exception:
        pass

    return jsonify(
        {
            "success": True,
            "message": "财务数据已清空",
            "result": {
                "deleted_platform_rows": int(deleted_platform_rows or 0),
                "deleted_cost_rows": int(deleted_cost_rows or 0),
                "deleted_profit_rows": int(deleted_profit_rows or 0),
                "deleted_upload_files": int(deleted_upload_files),
                "failed_upload_files": int(failed_upload_files),
                "clear_upload_files": clear_upload_files,
            },
        }
    )


@upload_bp.route("/batch", methods=["POST"])
@login_required
def upload_batch_files():
    """批量上传文件。"""
    try:
        if not current_user.can_edit():
            return jsonify({"success": False, "error": "没有上传权限"}), 403

        if "files" not in request.files:
            return jsonify({"success": False, "error": "没有文件"}), 400

        files = request.files.getlist("files")
        if not files or files[0].filename == "":
            return jsonify({"success": False, "error": "没有选择文件"}), 400

        batch_type = request.form.get("batch_type", "auto")
        platform = request.form.get("platform", "")
        warehouse = request.form.get("warehouse", "")

        max_total_mb, max_single_mb, max_batch_files = _get_upload_limits()
        if len(files) > max_batch_files:
            return (
                jsonify(
                    {
                        "success": False,
                        "error": f"单次批量上传最多允许 {max_batch_files} 个文件",
                    }
                ),
                400,
            )

        uploaded_files = []
        failed_files = []
        parsed_files = []
        accepted_files = []
        total_size = 0
        from ..services.file_service import FileService
        file_service = FileService()

        # First pass: validate all files before writing to disk.
        for file in files:
            if not file or not file.filename:
                failed_files.append({"file": "", "error": "无效文件"})
                continue

            if not allowed_file(file.filename, {"csv", "xlsx", "xls", "pdf"}):
                failed_files.append({"file": file.filename, "error": "文件类型不支持"})
                continue

            file_size = _get_file_size(file)
            if file_size and file_size > max_single_mb * 1024 * 1024:
                failed_files.append(
                    {
                        "file": file.filename,
                        "error": f"文件超过单文件限制（{max_single_mb}MB）",
                    }
                )
                continue

            total_size += file_size
            if total_size > max_total_mb * 1024 * 1024:
                return _too_large_response()

            accepted_files.append(file)

        # Second pass: persist accepted files.
        for file in accepted_files:
            try:
                filename, filepath = _save_upload_file(file)
                ok, parse_type, parse_result = _parse_batch_file(
                    file_service=file_service,
                    filepath=filepath,
                    batch_type=batch_type,
                    platform=platform,
                    warehouse=warehouse,
                )
                if ok:
                    uploaded_files.append(filename)
                    parsed_files.append(
                        {
                            "file": filename,
                            "parse_type": parse_type,
                            "count": int(parse_result.get("count", 0)),
                            "year_month": parse_result.get("year_month"),
                            "store_name": parse_result.get("store_name"),
                        }
                    )
                else:
                    failed_files.append({"file": file.filename, "error": f"解析失败: {parse_result}"})
                    try:
                        if os.path.exists(filepath):
                            os.remove(filepath)
                    except Exception:
                        pass
            except Exception as e:
                failed_files.append({"file": file.filename, "error": str(e)})

        all_failed = len(parsed_files) == 0 and len(accepted_files) > 0
        return jsonify(
            {
                "success": not all_failed,
                "uploaded_count": len(uploaded_files),
                "parsed_count": len(parsed_files),
                "failed_count": len(failed_files),
                "uploaded_files": uploaded_files,
                "parsed_files": parsed_files,
                "failed_files": failed_files,
                "batch_type": batch_type,
            }
        ), (400 if all_failed else 200)

    except RequestEntityTooLarge:
        return _too_large_response()
    except Exception as e:
        current_app.logger.exception("批量上传失败: %s", e)
        return jsonify({"success": False, "error": f"批量上传失败: {str(e)}"}), 500
