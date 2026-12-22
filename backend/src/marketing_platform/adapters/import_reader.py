"""Read bounded offline imports. Business requirements are validated by the caller."""

import csv
import json
import math
import re
from collections.abc import Iterable, Iterator
from contextlib import closing
from datetime import date, datetime
from io import BytesIO, StringIO
from pathlib import PureWindowsPath
from typing import Any, Never
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile
from zoneinfo import ZoneInfo

from openpyxl import DEFUSEDXML, load_workbook  # type: ignore[import-untyped]
from openpyxl.styles.numbers import is_datetime  # type: ignore[import-untyped]

_BEIJING = ZoneInfo("Asia/Shanghai")
_MAX_ROWS = 200
_MAX_COLUMNS = 64
_INVALID_CELL = object()
_FIELDS = {
    "channel": ("平台", "渠道", "来源平台", "platform"),
    "external_id": ("外部编号", "外部ID", "原始编号", "编号", "id"),
    "revision": ("修订号", "修订", "版本号", "版本", "version"),
    "text": ("需求原文", "原文", "正文", "内容", "需求", "需求内容", "content", "message"),
    "author": ("发言者", "作者", "发布人", "昵称", "name"),
    "url": ("出处", "链接", "来源链接", "原文链接", "网址", "link", "source_url"),
    "published_at": ("发布时间", "发表时间", "发布日期", "publish_time"),
    "expires_at": ("截止时间", "截止日期", "过期时间", "有效期至", "deadline"),
    "withdrawn": ("已撤销", "撤销", "是否撤销", "已撤回", "撤回", "is_withdrawn"),
    "industry": ("行业", "所属行业"),
    "role": ("职务", "职位", "岗位", "job_title"),
    "region": ("地区", "区域", "所在地", "location"),
    "size": ("规模", "企业规模", "人数", "员工人数", "company_size"),
    "customer": ("客户名称", "客户", "公司名称", "公司", "customer_name", "company"),
    "account": ("账号标识", "账号", "帐号", "账号ID", "account_id"),
}
type _Row = dict[str, object]
type _Table = Iterable[tuple[int, list[object]]]


class ImportFileError(ValueError):
    """A safe, user-facing file error."""


def _key(name: str) -> str:
    return re.sub(r"[\s_-]+", "", name).casefold()


def _aliases(mapping: dict[str, str] | None) -> dict[str, str]:
    aliases = {_key(name): field for field, names in _FIELDS.items() for name in (field, *names)}
    custom: dict[str, str] = {}
    for source, field in (mapping or {}).items():
        key = _key(source)
        if not key or key in custom or field not in _FIELDS:
            raise ImportFileError("字段映射存在空列名、重复列名或不支持的目标字段")
        custom[key] = field
    return aliases | custom


def _columns(names: list[object], aliases: dict[str, str]) -> list[str | None]:
    if len(names) > _MAX_COLUMNS:
        raise ImportFileError("每行最多支持 64 列")
    keys = [_key(name) if isinstance(name, str) else "" for name in names]
    if any(not key or key.startswith("=") for key in keys):
        raise ImportFileError("表头应为非空文本，不能使用公式")
    fields = [aliases.get(key) for key in keys]
    used = [field for field in fields if field]
    if len(set(keys)) != len(keys) or len(set(used)) != len(used):
        raise ImportFileError("表头重复，或多列映射到了同一字段")
    return fields


def _time(value: str) -> str:
    value = value.replace("/", "-")
    try:
        if len(value) == 10:
            return date.fromisoformat(value).isoformat()
        instant = datetime.fromisoformat(value)
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=_BEIJING)
        return instant.astimezone(_BEIJING).isoformat()
    except (ValueError, OverflowError):
        raise ImportFileError("发布时间或截止时间格式无效") from None


def _scalar(field: str, value: object) -> object:
    if value is _INVALID_CELL:
        raise ImportFileError("单元格包含公式或错误，请修正后粘贴为值")
    if not isinstance(value, (str, int, float, date)) or (
        isinstance(value, float) and not math.isfinite(value)
    ):
        raise ImportFileError("字段应为有效的单个值")
    text = str(value).strip()
    if "\x00" in text or re.search(r"[\ud800-\udfff]", text):
        raise ImportFileError("字段包含无效字符")
    if text.startswith("="):
        raise ImportFileError("不支持公式，请粘贴为值后再导入")
    if field == "withdrawn":
        if text.casefold() in {"1", "true", "yes", "y", "是", "已撤销", "已撤回"}:
            return True
        if text.casefold() in {"0", "false", "no", "n", "否", "未撤销", "未撤回"}:
            return False
        raise ImportFileError("已撤销应填写是或否")
    if field in {"revision", "size"}:
        if not re.fullmatch(r"[0-9]{1,10}", text) or not 0 < int(text) <= 2147483647:
            raise ImportFileError("修订号和规模应为正整数")
        return int(text)
    if field in {"published_at", "expires_at"}:
        return _time(text)
    return text


def _error(number: int, reason: str) -> _Row:
    return {"row": number, "values": {}, "error": reason}


def _row(number: int, fields: list[str | None], cells: list[object]) -> _Row:
    if len(cells) > len(fields):
        return _error(number, "数据列数多于表头")
    try:
        values = {
            field: _scalar(field, value)
            for field, value in zip(fields, cells)
            if field and value is not None and (not isinstance(value, str) or value.strip())
        }
    except ImportFileError as exc:
        return _error(number, str(exc))
    return {"row": number, "values": values, "error": None}


def _table(rows: _Table, aliases: dict[str, str]) -> Iterator[_Row]:
    fields = None
    for number, cells in rows:
        if not any(value is not None and value != "" for value in cells):
            continue
        if fields is None:
            fields = _columns(cells, aliases)
            if "text" not in fields and "withdrawn" not in fields:
                raise ImportFileError("缺少需求原文列，请检查表头或字段映射")
        else:
            yield _row(number, fields, cells)


def _csv(text: str) -> Iterator[tuple[int, list[object]]]:
    reader = csv.reader(StringIO(text, newline=""), strict=True)
    number = 1
    try:
        for cells in reader:
            yield number, list(cells)
            number = reader.line_num + 1
    except csv.Error:
        raise ImportFileError("CSV 格式错误或单元格过长") from None


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def _invalid_constant(_: str) -> Never:
    raise ValueError


def _jsonl(text: str, aliases: dict[str, str]) -> Iterator[_Row]:
    for number, line in enumerate(StringIO(text, newline=""), 1):
        if not line.strip():
            continue
        try:
            obj = json.loads(line, object_pairs_hook=_unique, parse_constant=_invalid_constant)
            if not isinstance(obj, dict):
                raise ImportFileError("每行应为一个 JSON 对象")
            fields = _columns(list(obj), aliases)
        except ImportFileError as exc:
            yield _error(number, str(exc))
        except (ValueError, RecursionError):
            yield _error(number, "每行应为字段名不重复的 JSON 对象")
        else:
            yield _row(number, fields, list(obj.values()))


def _cell(cell: Any) -> object:
    value = cell.value
    if cell.data_type in {"f", "e"}:
        return _INVALID_CELL
    if isinstance(value, datetime) and is_datetime(cell.number_format) == "date":
        return value.date()
    if type(value) is int and re.fullmatch("0{2,64}", cell.number_format):
        return str(value).zfill(len(cell.number_format))
    return value


def _xlsx(data: bytes) -> Iterator[tuple[int, list[object]]]:
    try:
        with ZipFile(BytesIO(data)) as archive:
            files = archive.infolist()
            if (
                not DEFUSEDXML
                or len(files) > 128
                or sum(f.file_size for f in files) > 16 * 1024 * 1024
                or any(f.compress_type not in {ZIP_STORED, ZIP_DEFLATED} for f in files)
            ):
                raise ImportFileError("工作簿过大或压缩格式不受支持")
        with closing(load_workbook(BytesIO(data), read_only=True, keep_links=False)) as book:
            if len(book.worksheets) != 1:
                raise ImportFileError("请使用只含一个工作表的文件")
            sheet = book.worksheets[0]
            # Avoid trusting cached sheet bounds, which may hide rows or allocate huge gaps.
            sheet.reset_dimensions()
            for number, row in enumerate(sheet.iter_rows(), 1):
                if number > 10000 or len(row) > _MAX_COLUMNS:
                    raise ImportFileError("工作表空行过多或超过 64 列")
                yield number, [_cell(cell) for cell in row]
    except ImportFileError:
        raise
    except Exception:  # noqa: BLE001 - ZIP, XML and workbook errors can include source data.
        raise ImportFileError("工作簿损坏或不支持，请使用有效的 XLSX 文件") from None


def _decode(data: bytes, csv_file: bool) -> str:
    if b"\x00" in data:
        raise ImportFileError("文件含空字符，请检查文本编码")
    for encoding in ("utf-8-sig", "gb18030") if csv_file else ("utf-8-sig",):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ImportFileError("无法读取文件编码，请另存为 UTF-8")


def read_file(
    filename: str, data: bytes, mapping: dict[str, str] | None = None
) -> list[dict[str, object]]:
    """Map source headers to canonical names. Return physical row numbers and safe errors."""
    if len(data) > 2 * 1024 * 1024:
        raise ImportFileError("文件不能超过 2 MiB")
    aliases = _aliases(mapping)
    match PureWindowsPath(filename).suffix.casefold():
        case ".csv":
            source = _table(_csv(_decode(data, True)), aliases)
        case ".jsonl":
            source = _jsonl(_decode(data, False), aliases)
        case ".xlsx":
            source = _table(_xlsx(data), aliases)
        case _:
            raise ImportFileError("仅支持 CSV、JSONL 和 XLSX 文件")
    results: list[_Row] = []
    for row in source:
        if len(results) >= _MAX_ROWS:
            raise ImportFileError("每次最多导入 200 条记录")
        results.append(row)
    if not results:
        raise ImportFileError("未找到可导入的数据行")
    return results
