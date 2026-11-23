#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""修复部分 xlsx 中导致 openpyxl 无法读取的非法 dataValidation XML。

某些 TRPG 人物卡模板使用较旧或非标准的 dataValidation type，openpyxl 的
校验集合为 {'decimal','time','textLength','whole','date','custom','list'}，
遇到其他值会抛出 ValueError。本模块直接移除 worksheet 中所有 dataValidation
元素，从而保留单元格格式、公式、合并单元格等内容，同时让 openpyxl 能正常加载。
"""

import os
import shutil
import tempfile
import zipfile
import xml.etree.ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def _remove_data_validations(path: str) -> bool:
    """从 worksheet xml 中移除所有 dataValidation 元素；返回是否修改过。"""
    try:
        tree = ET.parse(path)
    except ET.ParseError:
        return False
    root = tree.getroot()
    changed = False
    # 建立 parent 映射（ElementTree 的 find("..") 在带命名空间文档中不可靠）
    parent_map = {child: parent for parent in root.iter() for child in parent}
    # 先移除单个 dataValidation 元素
    for dv in root.findall(".//m:dataValidation", NS):
        parent = parent_map.get(dv)
        if parent is not None:
            parent.remove(dv)
            changed = True
    # 再移除空的 dataValidations 容器
    for dvs in root.findall(".//m:dataValidations", NS):
        parent = parent_map.get(dvs)
        if parent is not None:
            parent.remove(dvs)
            changed = True
    if changed:
        tree.write(path, xml_declaration=True, encoding="UTF-8")
    return changed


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
