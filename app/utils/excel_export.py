"""
报表 xlsx 导出公共工具。

列表类报表按当前筛选条件导出，最多 EXPORT_MAX_ROWS 行。
"""
from datetime import datetime
from io import BytesIO

from flask import Response, jsonify
from openpyxl import Workbook
import re

EXPORT_MAX_ROWS = 5000
XLSX_MIMETYPE = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def cell(value):
    if value is None:
        return ''
    if isinstance(value, bool):
        return '是' if value else '否'
    return value


def build_xlsx(sheet_title, headers, rows):
    wb = Workbook()
    ws = wb.active
    ws.title = (sheet_title or 'Sheet')[:31]
    ws.append(list(headers))
    for row in rows:
        ws.append([cell(v) for v in row])
    bio = BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio.getvalue()


def stamp_filename(prefix):
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    return f'{prefix}_{stamp}.xlsx'


def xlsx_attachment(content, filename):
    return Response(
        content,
        mimetype=XLSX_MIMETYPE,
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )


def xlsx_or_error(success, msg, content, filename, bad_keys=()):
    if success:
        return xlsx_attachment(content, filename)
    status = 400 if any(k in (msg or '') for k in bad_keys) else 500
    return jsonify({'code': status, 'msg': msg, 'data': None}), status


def from_page_payload(success, msg, payload, headers, row_mapper, sheet_title):
    """
    将分页查询结果写成 xlsx。
    成功返回 (True, note, bytes)；失败返回 (False, msg, None)。
    """
    if not success:
        return False, msg, None
    items = (payload or {}).get('items') or []
    total = int((payload or {}).get('total') or 0)
    content = build_xlsx(sheet_title, headers, [row_mapper(it) for it in items])
    note = msg or '导出成功'
    if total > len(items):
        note = f'{note}（共 {total} 条，已导出前 {len(items)} 条）'
    return True, note, content

def _wafer_sort_key(wafer):
    text = str(wafer)
    if text.isdigit():
        return (0, int(text))
    return (1, text)


def parse_wafer_list(raw_wafer_list: str):
    """按空格拆子批，括号内逗号分隔，'-' 表示闭区间。一个子批一个 lot。"""
    try:
        parsed_wafer_list = {}
        for sub_lot in (raw_wafer_list or '').split(' '):
            sub_lot = sub_lot.strip()
            if not sub_lot:
                continue
            matched = re.search(r'\((.*?)\)', sub_lot)
            if not matched:
                raise ValueError(f'wafer list 格式错误: {sub_lot}')
            lot_id = sub_lot[:matched.start()].strip()
            if not lot_id:
                raise ValueError(f'wafer list 格式错误: {sub_lot}')

            wafer_list = []
            for token in matched.group(1).split(','):
                token = token.strip()
                if not token:
                    continue
                if '-' not in token:
                    wafer_list.append(str(int(token)) if token.isdigit() else token)
                    continue
                start, end = token.split('-')[0].strip(), token.split('-')[-1].strip()
                if not start.isdigit() or not end.isdigit():
                    raise ValueError(f'wafer list 格式错误: {sub_lot}')
                start_no, end_no = int(start), int(end)
                if start_no > end_no:
                    raise ValueError('wafer list 格式错误')
                wafer_list.extend(str(no) for no in range(start_no, end_no + 1))

            merged = list(parsed_wafer_list.get(lot_id, []))
            merged.extend(wafer_list)
            unique = list(set(merged))
            unique.sort(key=_wafer_sort_key)
            parsed_wafer_list[lot_id] = unique
        return parsed_wafer_list
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('不能解析的wafer list ') from exc
