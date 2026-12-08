#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Normalize unrestricted XLSX validation types while preserving standard validations."""

import os
import re
import shutil
import tempfile
import zipfile


def _remove_data_validations(path: str) -> bool:
    """Normalize unsupported any validations. Updated 2026-12-02.

    Input: path (str) to worksheet XML. Output: bool indicating a change.
    """
    with open(path, "rb") as source:
        original = source.read()
    # Missing type represents unrestricted input and is accepted by openpyxl.
    def normalize(match):
        """Normalize one validation tag. Updated 2026-12-02. Input: regex match; output: bytes."""
        return re.sub(rb'\s+type\s*=\s*([\x22\x27])any\1', b'', match.group(0))
    updated = re.sub(rb'<(?:[\w.-]+:)?dataValidation\b[^>]*>', normalize, original)
    if updated != original:
        with open(path, "wb") as destination:
            destination.write(updated)
        return True
    return False


def repair_xlsx(input_path: str, output_path: str | None = None) -> str:
    """修复 input_path 并返回修复后的临时/目标文件路径。

    如果 output_path 为 None，则写入一个临时文件并返回其路径。
    调用方负责删除返回的临时文件。
    """
    if output_path is None:
        tmp_dir = tempfile.mkdtemp(prefix="xlsx_fix_")
        output_path = os.path.join(tmp_dir, os.path.basename(input_path))
    else:
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    tmp = tempfile.mkdtemp(prefix="xlsx_fix_unzip_")
    try:
        with zipfile.ZipFile(input_path, "r") as z:
            z.extractall(tmp)
        ws_dir = os.path.join(tmp, "xl", "worksheets")
        if os.path.isdir(ws_dir):
            for fn in os.listdir(ws_dir):
                if fn.endswith(".xml"):
                    _remove_data_validations(os.path.join(ws_dir, fn))
        with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for root, _dirs, files in os.walk(tmp):
                for fn in files:
                    abs_path = os.path.join(root, fn)
                    arcname = os.path.relpath(abs_path, tmp)
                    zout.write(abs_path, arcname)
        return output_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def load_workbook_repaired(input_path: str, data_only: bool = False):
    """使用 openpyxl 加载修复后的工作簿；返回 (workbook, repaired_path)。

    返回的 repaired_path 是临时文件路径，调用方如需要保留应自行复制。
    """
    from openpyxl import load_workbook

    repaired = repair_xlsx(input_path)
    return load_workbook(repaired, data_only=data_only), repaired
