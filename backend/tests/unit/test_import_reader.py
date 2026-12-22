"""Offline file imports must preserve row numbers without echoing rejected inputs."""

import json
import unittest
from collections.abc import Sequence
from datetime import date, datetime
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook  # type: ignore[import-untyped]

from marketing_platform.adapters.import_reader import ImportFileError, read_file


def workbook(*rows: Sequence[object]) -> bytes:
    output = BytesIO()
    book = Workbook()
    for row in rows:
        book.active.append(row)
    book.save(output)
    return output.getvalue()


class ReadFileTests(unittest.TestCase):
    def test_chinese_csv_preserves_identifiers_and_drops_extra_fields(self) -> None:
        data = '平台,外部编号,需求原文,修订号,联系人电话\r\n论坛,0005,"样品,\n报价",2,私密'.encode(
            "utf-8-sig"
        )
        self.assertEqual(
            read_file("数据.CSV", data),
            [
                {
                    "row": 2,
                    "values": {
                        "channel": "论坛",
                        "external_id": "0005",
                        "text": "样品,\n报价",
                        "revision": 2,
                    },
                    "error": None,
                }
            ],
        )

    def test_windows_csv_maps_source_names_and_normalizes_scalars(self) -> None:
        data = (
            " 发言者 ,出处,发布时间,截止时间,已撤销,行业,职务,地区,规模,客户名称,账号标识,需求列\n"
            "张三,https://example.invalid,2026-12-22T16:30:00Z,2026-12-30,否,零售,采购,"
            "浙江,010,客户甲,001, 报价 "
        ).encode("gb18030")
        self.assertEqual(
            read_file("数据.csv", data, {"需求列": "text"})[0]["values"],
            {
                "author": "张三",
                "url": "https://example.invalid",
                "published_at": "2026-12-23T00:30:00+08:00",
                "expires_at": "2026-12-30",
                "withdrawn": False,
                "industry": "零售",
                "role": "采购",
                "region": "浙江",
                "size": 10,
                "customer": "客户甲",
                "account": "001",
                "text": "报价",
            },
        )

    def test_csv_mapping_precedes_aliases_and_preserves_physical_row_numbers(self) -> None:
        data = (
            b'Message,Name,External ID,Published At\r\n"line 1\r\nline 2",,01,2026-12-22 16:00\r\n'
            b"\r\nprice,A,,2026-12-22T10:00:00-06:00"
        )
        first, second = read_file("a.csv", data, {"Message": "text", "Name": "customer"})
        self.assertEqual(first["row"], 2)
        self.assertEqual(
            first["values"],
            {
                "text": "line 1\r\nline 2",
                "external_id": "01",
                "published_at": "2026-12-22T16:00:00+08:00",
            },
        )
        self.assertEqual(
            second,
            {
                "row": 5,
                "values": {
                    "text": "price",
                    "customer": "A",
                    "published_at": "2026-12-23T00:00:00+08:00",
                },
                "error": None,
            },
        )

    def test_csv_mixed_quality_reports_safe_row_errors_and_keeps_valid_records(self) -> None:
        data = (
            "content,revision,size,withdrawn,published_at\n"
            "private,0,,,\nprivate,,1.5,,\nprivate,,,maybe,\nprivate,,,,2025-02-29\n"
            "private,,,,,extra\n=private,,,,\n,,10,是,\nlast,03,,0,"
        ).encode()
        rows = read_file("a.csv", data)
        self.assertEqual(len(rows), 8)
        for number, row in enumerate(rows[:6], 2):
            self.assertRejected(row, number)
        self.assertEqual(rows[6]["values"], {"size": 10, "withdrawn": True})
        self.assertEqual(
            rows[7],
            {
                "row": 9,
                "values": {"text": "last", "revision": 3, "withdrawn": False},
                "error": None,
            },
        )

    def assertRejected(self, row: dict[str, object], number: int) -> None:
        self.assertEqual(row["row"], number)
        self.assertEqual(row["values"], {})
        self.assertRegex(str(row["error"]), r"[\u4e00-\u9fff]")
        self.assertNotIn("private", str(row))

    def test_bad_files_fail_with_safe_messages(self) -> None:
        cases = [
            ("a.txt", b"text\nprivate"),
            ("a.csv", b""),
            ("a.csv", b"text\n"),
            ("a.csv", b"text\nprivate\x00"),
            ("a.csv", b"text\nprivate\xff"),
            ("a.csv", b'text\n"private'),
            ("a.csv", b"text, TEXT \nprivate,2"),
            ("a.csv", b"text,content\nprivate,2"),
            ("a.csv", b"text,,a\nprivate,2,1"),
            ("a.csv", b"text," + b",".join(str(i).encode() for i in range(100))),
            ("a.csv", b"text\n" + b"private\n" * 201),
            ("a.csv", b"text\n" + b"private" * 300000),
            ("a.jsonl", b"\xffprivate"),
            ("a.jsonl", b'{"text":"private"}\n' * 201),
            ("a.xlsx", b"private"),
        ]
        for filename, data in cases:
            with self.subTest(filename=filename, length=len(data)):
                with self.assertRaises(ImportFileError) as exc:
                    read_file(filename, data)
                self.assertRegex(str(exc.exception), r"[\u4e00-\u9fff]")
                self.assertNotIn("private", str(exc.exception))

    def test_rejects_unrecognized_or_conflicting_mapping_destinations(self) -> None:
        for mapping in ({"a": "private"}, {"a": "text"}, {"a": "author", " A ": "account"}):
            with self.subTest(mapping=mapping), self.assertRaises(ImportFileError):
                read_file("a.csv", b"a,text\nprivate,ok", mapping)

    def test_two_hundred_data_rows_are_inclusive(self) -> None:
        self.assertEqual(len(read_file("a.csv", b"text\n" + b"ok\n" * 200)), 200)

    def test_jsonl_mixed_data_keeps_line_numbers_and_rejects_ambiguous_values(self) -> None:
        lines = [
            '{"正文列":"ok","platform":"论坛","external_id":71,"withdrawn":true,"ignore":{"a":1}}',
            "",
            '{"text":"private",',
            '{"text":"private","text":"override"}',
            '{"text":"private","需求原文":"override"}',
            '{"text":["private"]}',
            '["private"]',
            '{"text":"private","revision":true}',
            '{"text":"private","size":-1}',
            '{"text":"private","size":NaN}',
            '{"text":"private","account":"\\u0000"}',
            '{"text":"private","author":"\\ud800"}',
            '{"text":"private","published_at":"9999-12-31T23:59:59Z"}',
            '{"text":"last","revision":1,"role":null,"withdrawn":"NO"}',
        ]
        rows = read_file("a.jsonl", "\n".join(lines).encode("utf-8-sig"), {"正文列": "text"})
        self.assertEqual(len(rows), 13)
        self.assertEqual(
            rows[0],
            {
                "row": 1,
                "values": {"text": "ok", "channel": "论坛", "external_id": "71", "withdrawn": True},
                "error": None,
            },
        )
        for number, row in enumerate(rows[1:-1], 3):
            self.assertRejected(row, number)
        self.assertEqual(
            rows[-1],
            {
                "row": 14,
                "values": {"text": "last", "revision": 1, "withdrawn": False},
                "error": None,
            },
        )

    def test_jsonl_invalid_depth_and_column_count_do_not_discard_other_rows(self) -> None:
        large = json.dumps({str(i): i for i in range(100)})
        data = ("[" * 2000 + "]\n" + large + '\n{"text":"ok"}').encode()
        first, second, third = read_file("a.jsonl", data)
        self.assertRejected(first, 1)
        self.assertRejected(second, 2)
        self.assertEqual(third["values"], {"text": "ok"})

    def test_jsonl_rejects_invalid_numbers_even_inside_unmapped_metadata(self) -> None:
        rows = read_file("a.jsonl", b'{"text":"private","other":{"number":Infinity}}\n')
        self.assertRejected(rows[0], 1)

    def test_rejects_bare_extension_and_missing_header(self) -> None:
        with self.assertRaises(ImportFileError):
            read_file("csv", b"text\nok")
        with self.assertRaises(ImportFileError):
            read_file("a.csv", b"name,external_id\nok,1")

    def test_xlsx_date_cells_empty_columns_and_formula_errors(self) -> None:
        data = workbook(
            ["需求内容", "外部编号", "发布时间", "截止时间", "已撤销", "备用"],
            ["报价", "0002", datetime(2026, 12, 22, 16, 10), date(2026, 12, 22), True, "private"],
            ["=private()"],
            [],
            ["private", "#REF!"],
            ["正常", 99],
        )
        first, formula, bad_cell, last = read_file("a.xlsx", data, {"需求内容": "text"})
        self.assertEqual(
            first,
            {
                "row": 2,
                "values": {
                    "text": "报价",
                    "external_id": "0002",
                    "published_at": "2026-12-22T16:10:00+08:00",
                    "expires_at": "2026-12-22",
                    "withdrawn": True,
                },
                "error": None,
            },
        )
        self.assertRejected(formula, 3)
        self.assertRejected(bad_cell, 5)
        self.assertEqual(
            last, {"row": 6, "values": {"text": "正常", "external_id": "99"}, "error": None}
        )

    def test_xlsx_simple_zero_padded_number_format_preserves_visible_id(self) -> None:
        book = Workbook()
        book.active.append(["text", "external_id"])
        book.active.append(["ok", 42])
        book.active["B2"].number_format = "00000"
        output = BytesIO()
        book.save(output)
        self.assertEqual(
            read_file("a.xlsx", output.getvalue())[0]["values"],
            {"text": "ok", "external_id": "00042"},
        )

    def test_xlsx_reads_actual_rows_and_rejects_xml_entities(self) -> None:
        original = workbook(["text"], ["first"], ["last"])
        for entity in (False, True):
            output = BytesIO()
            with ZipFile(BytesIO(original)) as source, ZipFile(output, "w") as target:
                for entry in source.infolist():
                    content = source.read(entry)
                    if entry.filename == "xl/worksheets/sheet1.xml":
                        content = content.replace(b"A1:A3", b"A1:A1")
                        if entity:
                            declaration = b'<!DOCTYPE worksheet [<!ENTITY x "private">]>'
                            content = declaration + content.replace(b"first", b"&x;")
                    target.writestr(entry, content)
            if entity:
                with self.assertRaises(ImportFileError) as exc:
                    read_file("a.xlsx", output.getvalue())
                self.assertNotIn("private", str(exc.exception))
            else:
                rows = read_file("a.xlsx", output.getvalue())
                self.assertEqual(
                    [row["values"] for row in rows], [{"text": "first"}, {"text": "last"}]
                )

    def test_invalid_workbook_structures_are_not_silently_truncated(self) -> None:
        multiple = BytesIO()
        book = Workbook()
        book.active.append(["text"])
        book.active.append(["ok"])
        book.create_sheet().append(["private"])
        book.save(multiple)
        oversized = BytesIO(workbook(["text"], ["ok"]))
        with ZipFile(oversized, "a", compression=ZIP_DEFLATED) as archive:
            archive.writestr("xl/unused.xml", b"a" * (18 * 1024 * 1024))
        for data in (
            multiple.getvalue(),
            oversized.getvalue(),
            workbook(),
            workbook(["text", "需求原文"], ["ok", "private"]),
            workbook(["=private()"], ["ok"]),
            workbook(["text"], *([["ok"]] * 201)),
            workbook(["text"] + [f"x{i}" for i in range(100)], ["ok"]),
        ):
            with self.subTest(size=len(data)), self.assertRaises(ImportFileError):
                read_file("a.xlsx", data)
