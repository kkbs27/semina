import csv
import json
import sys
from pathlib import Path
from uuid import uuid4
from zipfile import BadZipFile

import pandas as pd
import streamlit as st
from openai import APIConnectionError, APIError, APIStatusError, APITimeoutError
from openpyxl.utils.exceptions import InvalidFileException

from about import show_intro
from catalog import (COLUMN_FIELDS, ENVIRONMENTS, catalog_csv, example_catalog,
                     normalize_columns, parse_catalog, selected_schema)
from query_generator import MODEL, generate_query, local_api_key


EXAMPLE_REQUEST = "거래 내역에 가맹점 정보를 연결하고, 업종별 거래 건수와 승인금액 합계를 집계해 승인금액 합계가 큰 순서로 보여줘."
MAX_UPLOAD_MB = 10


def api_key():
    try:
        return str(st.secrets.get("OPENAI_API_KEY", "")).strip() or local_api_key()
    except FileNotFoundError:
        return local_api_key()


def add_catalog(environment, catalog, *, overwrite):
    target = st.session_state.catalogs[environment]
    incoming = catalog["tables"]
    names = set(incoming) if overwrite else incoming.keys() - target["tables"].keys()
    target["tables"].update({name: table for name, table in incoming.items() if name in names})
    if overwrite:
        target["joins"] = [join for join in target["joins"]
                           if join["from"] not in names and join["to"] not in names]
    for join in catalog["joins"]:
        if (overwrite or join["from"] in names or join["to"] in names) and join not in target["joins"]:
            target["joins"].append(join)
    if names:
        selection_key = f"selected_tables_{environment}"
        if selection_key in st.session_state:
            previous = st.session_state[selection_key]
            st.session_state[selection_key] = list(dict.fromkeys([*previous, *(name for name in incoming if name in names)]))
        st.session_state.revision += 1
    return len(names)


def load_examples():
    count = 0
    for environment in ENVIRONMENTS:
        content = json.dumps(example_catalog(environment), ensure_ascii=False).encode("utf-8")
        count += add_catalog(environment, parse_catalog("example.json", content), overwrite=False)
    st.session_state.catalog_notice = f"예시 테이블 {count}개를 추가했습니다." if count else "예시 테이블이 이미 등록되어 있습니다."
    if not st.session_state.get("query_request", "").strip():
        st.session_state.query_request = EXAMPLE_REQUEST


def edit_table(environment, table):
    heading = table["label"] or table["name"]
    with st.expander(f"컬럼 정보 · {heading}", expanded=True):
        st.caption(table["name"])
        st.caption("데이터 길이에는 12, 15,2처럼 선언 길이 또는 정밀도·스케일을 입력합니다.")
        form_key = f"columns_{environment}_{table['name']}_{st.session_state.revision}"
        with st.form(form_key):
            edited = st.data_editor(
                pd.DataFrame(table["columns"], columns=list(COLUMN_FIELDS)),
                hide_index=True,
                num_rows="dynamic",
                width="stretch",
                column_config={field: st.column_config.TextColumn(label, required=field in {"name", "type"})
                               for field, label in COLUMN_FIELDS.items()},
            )
            applied = st.form_submit_button("컬럼 변경 저장")
        if applied:
            try:
                table["columns"] = normalize_columns(edited.fillna("").to_dict("records"))
            except ValueError as error:
                st.error(str(error))
            else:
                st.session_state.revision += 1
                st.session_state.catalog_notice = "컬럼 정보를 저장했습니다."
                st.rerun()


def upload_catalog(active_environment):
    with st.expander("테이블 정보 일괄등록"):
        with st.form("catalog_upload"):
            environment = st.selectbox("등록할 개발환경", list(ENVIRONMENTS),
                                       index=list(ENVIRONMENTS).index(active_environment))
            upload = st.file_uploader("테이블 정의 파일", type=["csv", "xlsx", "json"],
                                      max_upload_size=MAX_UPLOAD_MB)
            st.caption("CSV·XLSX 필수 열은 table, column, type입니다. 데이터 길이는 data_length에 입력하세요. 같은 이름의 테이블은 등록한 파일로 갱신됩니다.")
            submitted = st.form_submit_button("테이블 등록")
        if submitted:
            if upload is None or not upload.size:
                st.error("내용이 있는 테이블 정의 파일을 선택하세요.")
            else:
                try:
                    uploaded = parse_catalog(upload.name, upload.getvalue())
                except UnicodeDecodeError:
                    st.error("CSV와 JSON은 UTF-8로 저장해 주세요.")
                except json.JSONDecodeError:
                    st.error("JSON 파일의 문법을 확인해 주세요.")
                except (BadZipFile, InvalidFileException, OSError, KeyError, IndexError, SyntaxError):
                    st.error("XLSX 파일 또는 첫 번째 워크시트를 읽을 수 없습니다.")
                except (ValueError, csv.Error) as error:
                    st.error(str(error))
                else:
                    count = add_catalog(environment, uploaded, overwrite=True)
                    st.success(f"{environment}에 테이블 {count}개를 등록했습니다.")

        example = example_catalog(active_environment)
        csv_download, json_download = st.columns(2)
        csv_download.download_button("예제 CSV", catalog_csv(example), "schema_example.csv", "text/csv")
        json_download.download_button("예제 JSON", json.dumps(example, ensure_ascii=False, indent=2),
                                      "schema_example.json", "application/json")


def table_panel():
    st.subheader("테이블 정보")
    environment = st.selectbox("개발환경", list(ENVIRONMENTS), key="active_environment")
    filters = st.container()
    upload_catalog(environment)
    catalog = st.session_state.catalogs[environment]
    tables = catalog["tables"]

    def table_label(name):
        label = tables[name]["label"]
        return f"{label} · {name}" if label else name

    notice = st.session_state.pop("catalog_notice", "")
    if notice:
        st.success(notice)
    selection_key = f"selected_tables_{environment}"
    if selection_key not in st.session_state:
        st.session_state[selection_key] = list(tables)
    names = filters.multiselect("테이블 선택", list(tables), format_func=table_label,
                                disabled=not tables, key=selection_key,
                                help="SQL 생성에 사용할 테이블입니다. JOIN에 사용할 테이블을 함께 선택하세요.")
    if not tables:
        st.info("일괄등록으로 테이블을 추가하거나 예시 데이터를 불러오세요.")
    if names:
        viewed = st.selectbox("컬럼 정보를 볼 테이블", names, format_func=table_label,
                              key=f"view_table_{environment}") if len(names) > 1 else names[0]
        edit_table(environment, tables[viewed])
    if tables:
        export = {"dialect": ENVIRONMENTS[environment], **selected_schema(catalog, tables)}
        st.download_button("등록 테이블 JSON 저장", json.dumps(export, ensure_ascii=False, indent=2),
                           f"{ENVIRONMENTS[environment]}_schema.json", "application/json")
    return environment, selected_schema(catalog, names)


def run_generation(environment, schema, request, clarifications=()):
    try:
        key = api_key()
        if not key:
            st.error("로컬 .env 또는 배포 환경의 Secrets에 OPENAI_API_KEY를 설정해 주세요.")
            return None
        with st.spinner(f"{environment} 쿼리 요청을 확인하는 중입니다."):
            return generate_query(key, environment, schema, request, clarifications)
    except APITimeoutError:
        st.error("OpenAI API 응답 시간이 초과되었습니다. 다시 시도해 주세요.")
    except APIConnectionError:
        st.error("OpenAI API에 연결할 수 없습니다. 네트워크 연결을 확인해 주세요.")
    except APIStatusError as error:
        messages = {
            401: "OpenAI API 키 인증에 실패했습니다. API 키를 확인해 주세요.",
            403: f"API 프로젝트의 {MODEL} 모델 사용 권한을 확인해 주세요.",
            404: f"API 프로젝트에서 {MODEL} 모델을 사용할 수 있는지 확인해 주세요.",
            429: "OpenAI API 사용량 한도 또는 프로젝트 결제 상태를 확인해 주세요.",
        }
        st.error(messages.get(error.status_code, f"OpenAI API 요청이 실패했습니다. (HTTP {error.status_code})"))
    except APIError:
        st.error("OpenAI API 응답을 처리할 수 없습니다. 다시 시도해 주세요.")
    except (ValueError, OSError) as error:
        st.error(str(error))
    return None


def show_results(environment, schema, result):
    st.caption(f"{environment} · {MODEL}")
    st.text(result.summary)
    sql = result.sql
    st.code(sql, language="sql")
    st.download_button("SQL 다운로드", sql, "query.sql", "text/plain")
    st.markdown("#### 가상 데이터 미리보기")
    st.caption("생성된 SQL의 출력 형식과 조건을 바탕으로 만든 가상 예시입니다.")
    if result.preview_rows:
        registered_labels = {(table["name"], column["name"]): column["label"]
                             for table in schema["tables"] for column in table["columns"]}
        headers = {}
        for column in result.preview_columns:
            source = column.source
            label = registered_labels.get((source.table, source.column)) if source else None
            headers[column.name] = label or column.label.strip()
        frame = pd.DataFrame([row.cells for row in result.preview_rows], columns=list(headers))
        st.dataframe(frame, hide_index=True, width="stretch", column_config=headers)
    else:
        st.info("표시할 가상 결과 행이 없습니다.")
    if result.join_review:
        with st.expander("JOIN 키 검토"):
            for note in result.join_review:
                st.text(note)


def numbered_questions(questions):
    return "\n\n".join(f"{number}) {question}" for number, question in enumerate(questions, start=1))


def show_clarification(environment, schema, request, generation):
    history = generation["clarifications"]
    if history:
        with st.expander("이전 문답"):
            for index, turn in enumerate(history, start=1):
                st.text(f"{index}차 질문\n{numbered_questions(turn['questions'])}")
                st.text(f"답변\n{turn['answer']}")

    questions = generation["result"].questions
    st.markdown("#### 확인할 사항")
    st.text(numbered_questions(questions))
    with st.form(f"clarification_{generation['id']}_{len(history)}"):
        answer = st.text_area("답변", placeholder="1) 첫 번째 질문에 대한 답변\n2) 두 번째 질문에 대한 답변"
                              if len(questions) > 1 else "위 질문에 답변해 주세요.",
                              max_chars=4000).strip()
        submitted = st.form_submit_button("답변 보내기", type="primary")
    if submitted:
        if not answer:
            st.warning("답변을 입력해 주세요.")
            return
        updated_history = [*history, {"questions": questions, "answer": answer}]
        result = run_generation(environment, schema, request, updated_history)
        if result is not None:
            st.session_state.generation = {**generation, "result": result, "clarifications": updated_history}
            st.rerun()


def query_page():
    if "catalogs" not in st.session_state:
        st.session_state.catalogs = {name: {"tables": {}, "joins": []} for name in ENVIRONMENTS}
        st.session_state.revision = 0

    for key, value in st.session_state.get("query_page_state", {}).items():
        if key not in st.session_state:
            st.session_state[key] = value

    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center"):
        st.title("쿼리 생성기", width="content")
        st.button("예시 데이터", on_click=load_examples, help="개발환경마다 발표용 테이블 4개를 추가합니다.")
    st.caption("개발환경과 테이블을 선택하고, 조회할 내용을 입력하면 GPT-6 Luna가 SQL을 작성합니다.")
    input_panel, output_panel = st.columns([1, 1.25], gap="large")
    with input_panel:
        environment, schema = table_panel()
        st.divider()
        st.subheader("쿼리 요청")
        request = st.text_area("무엇을 조회할까요?", placeholder=EXAMPLE_REQUEST,
                               key="query_request", height=180, max_chars=4000).strip()
        # Preserve the query inputs while the introduction page is open.
        query_keys = ("active_environment", f"selected_tables_{environment}", "query_request")
        st.session_state.query_page_state = {key: st.session_state[key] for key in query_keys}
        if not schema["tables"]:
            st.caption("위의 테이블 정보에서 사용할 테이블을 선택하면 SQL을 생성할 수 있습니다.")
        clicked = st.button("SQL 생성", type="primary", disabled=not request or not schema["tables"])
        signature = (environment, json.dumps(schema, ensure_ascii=False, sort_keys=True), request)
        saved = st.session_state.get("generation")
        if saved and saved["signature"] != signature:
            st.session_state.pop("generation")
        if clicked:
            st.session_state.pop("generation", None)
            result = run_generation(environment, schema, request)
            if result is not None:
                st.session_state.generation = {"signature": signature, "id": uuid4().hex,
                                               "result": result, "clarifications": []}

    saved = st.session_state.get("generation")
    with output_panel:
        st.subheader("쿼리 결과")
        if saved is None:
            st.info("SQL을 생성하면 여기에 쿼리와 가상 결과가 표시됩니다.")
        elif saved["result"].status == "needs_clarification":
            show_clarification(environment, schema, request, saved)
        else:
            show_results(environment, schema, saved["result"])


def main():
    st.set_page_config(page_title="쿼리, 스크립트 생성기", layout="wide")
    project_path = str(Path(__file__).resolve().parent / "lee_prj")
    if project_path not in sys.path:
        sys.path.insert(0, project_path)
    query_tool = st.Page(query_page, title="쿼리 생성기", url_path="query")
    script_tool = st.Page("lee_prj/call_assistant_app.py", title="조사 상담 지원", url_path="script")

    def intro_page():
        show_intro(query_tool, script_tool)

    intro = st.Page(intro_page, title="도구 소개", default=True)
    st.navigation([intro, query_tool, script_tool,
                   st.Page("lee_prj/customer_inquiry_app.py", title="고객 문의 분석"),
                   st.Page("lee_prj/receipt_app.py", title="영수증 분석")], position="top").run()


if __name__ == "__main__":
    main()
