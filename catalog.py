import csv
import json
import re
from io import BytesIO, StringIO
from pathlib import Path

from openpyxl import load_workbook


ENVIRONMENTS = {
    "Oracle": "oracle",
    "BigQuery": "bigquery",
    "PostgreSQL": "postgresql",
    "SQL Server": "sqlserver",
}
COLUMN_FIELDS = {"name": "컬럼명", "type": "타입", "data_length": "데이터 길이",
                 "description": "설명", "label": "업무 용어"}
CSV_FIELDS = ["table", "table_label", "column", "type", "data_length", "description", "label"]


def cell_text(value):
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if not isinstance(value, (str, int, float)):
        raise ValueError("메타데이터 항목은 텍스트 또는 숫자로 입력하세요.")
    return str(value).strip()


def normalize_columns(raw_columns):
    if not isinstance(raw_columns, list) or not raw_columns:
        raise ValueError("컬럼을 한 개 이상 등록하세요.")

    columns = []
    seen = set()
    for raw in raw_columns:
        if not isinstance(raw, dict):
            raise ValueError("컬럼 정보는 이름과 타입을 가진 항목이어야 합니다.")
        column = {field: cell_text(raw.get(field)) for field in COLUMN_FIELDS}
        column["data_length"] = column["data_length"] or cell_text(raw.get("dataLength"))
        if not column["name"] or not column["type"]:
            raise ValueError("각 컬럼의 컬럼명과 타입을 입력하세요.")
        key = column["name"].casefold()
        if key in seen:
            raise ValueError(f"중복 컬럼명 · {column['name']}")
        seen.add(key)
        if not column["data_length"]:
            declared = re.search(r"\((\s*\d+(?:\s*,\s*\d+)?(?:\s+(?:CHAR|BYTE))?\s*)\)",
                                 column["type"], re.IGNORECASE)
            if declared:
                column["data_length"] = declared[1].strip()
        columns.append(column)
    return columns


def catalog_from_rows(rows):
    normalized_rows = ([cell_text(cell) for cell in row] for row in rows)
    rows = filter(any, normalized_rows)
    headers = next(rows, [])
    while headers and not headers[-1]:
        headers.pop()
    if len(headers) != len(set(headers)) or not {"table", "column", "type"}.issubset(headers):
        raise ValueError("첫 행에 table, column, type 헤더를 각각 한 번씩 입력하세요.")

    tables = {}
    for cells in rows:
        if any(cells[len(headers):]):
            raise ValueError("헤더가 없는 열에 값이 들어 있습니다.")
        row = dict(zip(headers, cells))
        name = row.get("table", "")
        if not name:
            raise ValueError("각 행의 테이블명을 입력하세요.")
        item = tables.setdefault(name, {"name": name, "label": "", "columns": []})
        label = row.get("table_label", "")
        if label and item["label"] and label != item["label"]:
            raise ValueError(f"테이블 업무 용어가 행마다 다릅니다 · {name}")
        if label:
            item["label"] = label
        item["columns"].append({**row, "name": row.get("column", "")})
    return {"tables": list(tables.values()), "joins": []}


def parse_catalog(filename, content):
    extension = Path(filename).suffix.lower()
    if extension == ".xlsx":
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
        try:
            raw = catalog_from_rows(workbook.worksheets[0].iter_rows(values_only=True))
        finally:
            workbook.close()
    elif extension == ".csv":
        raw = catalog_from_rows(csv.reader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True))
    elif extension == ".json":
        raw = json.loads(content.decode("utf-8-sig"))
    else:
        raise ValueError("CSV, XLSX 또는 JSON 파일을 선택하세요.")

    if not isinstance(raw, dict) or not isinstance(raw.get("tables"), list) or not raw["tables"]:
        raise ValueError("등록할 테이블이 없습니다. JSON에는 tables 배열을 넣으세요.")
    tables = {}
    for entry in raw["tables"]:
        if not isinstance(entry, dict):
            raise ValueError("테이블 항목에 name과 columns를 입력하세요.")
        name = cell_text(entry.get("name"))
        if not name or name in tables:
            raise ValueError("테이블명이 비어 있거나 중복되었습니다.")
        tables[name] = {"name": name, "label": cell_text(entry.get("label")),
                        "columns": normalize_columns(entry.get("columns"))}

    joins = raw.get("joins", [])
    if not isinstance(joins, list):
        raise ValueError("JSON의 joins는 배열이어야 합니다.")
    clean_joins = []
    for join in joins:
        if not isinstance(join, dict) or not isinstance(join.get("keys"), list) or not join["keys"]:
            raise ValueError("joins 항목에 from, to, keys를 입력하세요.")
        start, end = (cell_text(join.get(field)) for field in ("from", "to"))
        if not start or not end or any(not isinstance(pair, dict) for pair in join["keys"]):
            raise ValueError("joins 항목의 테이블명과 연결 키를 확인하세요.")
        keys = [{field: cell_text(pair.get(field)) for field in ("from", "to")} for pair in join["keys"]]
        if any(not pair["from"] or not pair["to"] for pair in keys):
            raise ValueError("연결 키에는 양쪽 컬럼명이 필요합니다.")
        clean_joins.append({"from": start, "to": end, "kind": cell_text(join.get("kind")), "keys": keys})
    return {"tables": tables, "joins": clean_joins}


def selected_schema(catalog, names):
    tables = [catalog["tables"][name] for name in names]
    columns = {table["name"]: {col["name"] for col in table["columns"]} for table in tables}
    joins = [join for join in catalog["joins"]
             if join["from"] in columns and join["to"] in columns
             and all(pair["from"] in columns[join["from"]] and pair["to"] in columns[join["to"]]
                     for pair in join["keys"])]
    return {"tables": tables, "joins": joins}


def example_catalog(environment):
    text, amount, integer = {
        "Oracle": ("VARCHAR2", "NUMBER(15,2)", "NUMBER(10)"),
        "BigQuery": ("STRING", "NUMERIC(15,2)", "INT64"),
        "PostgreSQL": ("VARCHAR", "NUMERIC(15,2)", "INTEGER"),
        "SQL Server": ("NVARCHAR", "DECIMAL(15,2)", "INT"),
    }[environment]
    prefix = {"Oracle": "DEMO_CARD.", "BigQuery": "demo-project.card_demo.",
              "PostgreSQL": "demo_card.", "SQL Server": "dbo."}[environment]

    def col(name, label, kind, description, length=""):
        if kind == text and length:
            kind = f"{text}({length})"
        return {"name": name, "label": label, "type": kind, "data_length": length,
                "description": description}

    customer_id = col("customer_id", "고객번호", text, "고객을 구분하는 합성 고객 키", "12")
    merchant_id = col("merchant_id", "가맹점번호", text, "가맹점을 구분하는 합성 가맹점 키", "10")
    tx_id = col("tx_id", "거래번호", text, "거래를 구분하는 합성 거래 키", "16")
    data = {
        "transactions": ("거래 내역", [
            tx_id, customer_id, merchant_id,
            col("tx_date", "거래일", "DATE", "카드 승인일"),
            col("approved_amount", "승인금액", amount, "원화 승인금액", "15,2"),
            col("channel", "거래 채널", text, "ONLINE 또는 OFFLINE", "12"),
        ]),
        "customers": ("고객정보", [
            customer_id,
            col("customer_segment", "고객 등급", text, "STANDARD, GOLD 또는 PLATINUM", "12"),
            col("region", "지역", text, "고객의 활동 지역", "30"),
            col("joined_date", "가입일", "DATE", "고객의 서비스 가입일"),
        ]),
        "merchants": ("가맹점 정보", [
            merchant_id,
            col("merchant_name", "가맹점명", text, "발표용 가상 가맹점명", "80"),
            col("industry", "업종", text, "가맹점 업종 분류", "30"),
        ]),
        "fraud_receivables": ("사고채권 정보", [
            col("case_id", "사고번호", text, "사고채권 건을 구분하는 합성 키", "14"),
            tx_id,
            col("incident_date", "사고 접수일", "DATE", "사고가 접수된 날짜"),
            col("outstanding_amount", "미회수금액", amount, "아직 회수되지 않은 원화 금액", "15,2"),
            col("days_overdue", "연체 일수", integer, "기준일 현재 연체 일수"),
            col("case_status", "채권 상태", text, "OPEN 또는 CLOSED", "12"),
        ]),
    }
    tables = [{"name": prefix + name, "label": label, "columns": columns}
              for name, (label, columns) in data.items()]
    joins = [{"from": prefix + "transactions", "to": prefix + name, "kind": "",
              "keys": [{"from": key, "to": key}]}
             for name, key in [("customers", "customer_id"), ("merchants", "merchant_id"),
                               ("fraud_receivables", "tx_id")]]
    return {"dialect": ENVIRONMENTS[environment], "tables": tables, "joins": joins}


def catalog_csv(schema):
    output = StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=CSV_FIELDS)
    writer.writeheader()
    for table in schema["tables"]:
        for column in table["columns"]:
            writer.writerow({"table": table["name"], "table_label": table["label"], "column": column["name"],
                             **{field: column[field] for field in ("type", "data_length", "description", "label")}})
    return output.getvalue().encode("utf-8-sig")
