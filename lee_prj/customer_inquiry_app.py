from hashlib import sha256
from pathlib import Path

import pandas as pd
import streamlit as st
from openai import APIConnectionError, APIStatusError
from pydantic import ValidationError

from inquiry_analysis import (
    PRIORITIES,
    SENTIMENTS,
    AnalysisError,
    analyze_batch,
    csv_download,
    group_inquiries,
    guess_text_column,
    make_result_table,
    read_csv,
)
from openai_config import MODEL, OpenAIConfigError, api_error_message, open_client


def distribution(values: pd.Series, categories: tuple[str, ...]) -> pd.DataFrame:
    counts = values.value_counts().reindex(categories, fill_value=0)
    return counts.rename_axis("분류").reset_index(name="문의 수")


st.set_page_config(page_title="고객 문의 분석", page_icon=":material/support_agent:", layout="wide")
st.title("고객 문의 분석")

with st.container(border=True):
    uploaded = st.file_uploader("고객 문의 CSV", type="csv", max_upload_size=20)
    if uploaded is None:
        st.caption("첫 행에 열 이름이 있는 CSV를 업로드하세요.")
        st.session_state.pop("analysis", None)
        st.stop()

    data = uploaded.getvalue()
    try:
        frame, encoding = read_csv(data)
    except ValueError as error:
        st.session_state.pop("analysis", None)
        st.error(str(error))
        st.stop()

    if frame.empty:
        st.session_state.pop("analysis", None)
        st.warning("열 이름은 확인했지만 분석할 데이터 행이 없습니다.")
        st.stop()

    encoding_label = {"utf-8-sig": "UTF-8", "cp949": "CP949", "utf-16": "UTF-16"}[encoding]
    with st.expander("데이터 구조와 미리보기", expanded=True):
        st.caption(f"{len(frame):,}행 · {len(frame.columns):,}열 · {encoding_label}")
        st.dataframe(frame.head(5), hide_index=True, width="stretch")
        missing = frame.apply(lambda column: column.str.strip().eq("").sum())
        st.dataframe(
            missing.rename_axis("열 이름").reset_index(name="빈 셀 수"),
            hide_index=True,
            width="stretch",
        )

    file_id = sha256(data).hexdigest()
    body_column = st.selectbox(
        "문의 내용이 있는 열", frame.columns.tolist(),
        index=guess_text_column(frame), key=f"inquiry-column-{file_id}",
    )
    if body_column is None:
        st.stop()

    bodies = frame[body_column].str.strip()
    inquiries = bodies[bodies.ne("")].to_dict()
    selection = (file_id, body_column)
    if st.session_state.get("analysis", {}).get("selection") != selection:
        st.session_state.analysis = {"selection": selection, "results": {}, "failed": set(), "error": ""}
    state = st.session_state.analysis
    results = state["results"]
    failed = state["failed"]
    pending = {row_id: body for row_id, body in inquiries.items() if row_id not in results}

    st.caption(f"분석 대상 {len(inquiries):,}건 · 본문 없음 {len(frame) - len(inquiries):,}건")
    if not inquiries:
        st.warning("선택한 열에 분석할 문의가 없습니다. 다른 열을 선택하세요.")
    else:
        st.caption(f"선택한 열의 본문만 OpenAI의 `{MODEL}` 모델로 전송합니다.")
        label = "남은 문의 분석" if results or failed else "문의 분석 시작"
        if st.button(label, key="analyze-inquiries", type="primary", icon=":material/analytics:", disabled=not pending):
            state["error"] = ""
            progress = st.progress(len(results) / len(inquiries), text="OpenAI 분석 중…")
            try:
                with open_client(timeout=60.0) as client:
                    for batch in group_inquiries(pending):
                        row_ids = {row_id for row_id, _ in batch}
                        try:
                            results.update(analyze_batch(client, batch))
                        except (ValidationError, AnalysisError):
                            failed.update(row_ids)
                        except (APIConnectionError, APIStatusError):
                            failed.update(row_ids)
                            raise
                        else:
                            failed.difference_update(row_ids)
                        progress.progress(
                            len(results) / len(inquiries),
                            text=f"분석 완료 {len(results):,}/{len(inquiries):,}건",
                        )
            except OpenAIConfigError as error:
                state["error"] = str(error)
            except (APIConnectionError, APIStatusError) as error:
                state["error"] = api_error_message(error)
            finally:
                progress.empty()
            st.rerun()

        if state["error"]:
            st.error(state["error"])
        if failed:
            st.warning(f"{len(failed):,}건을 분석하지 못했습니다. 남은 문의만 다시 분석할 수 있습니다.")

if results or failed:
    output, added_columns = make_result_table(frame, inquiries, results, failed)
    sentiment, _, _, priority, _, _ = added_columns
    st.header("분석 결과")
    st.caption(f"{len(inquiries):,}건 중 {len(results):,}건 완료")
    st.download_button(
        "분석 결과 CSV 다운로드", data=csv_download(output),
        file_name=f"{Path(uploaded.name).stem}_analyzed.csv", mime="text/csv",
        icon=":material/download:", on_click="ignore",
    )

    table_tab, chart_tab = st.tabs(["결과 표", "감정·우선도 분포"])
    with table_tab:
        st.dataframe(
            output, hide_index=True, width="stretch",
            column_order=[body_column, *added_columns, *(name for name in frame.columns if name != body_column)],
        )
    with chart_tab:
        if not results:
            st.info("분석을 완료하면 분포를 확인할 수 있습니다.")
        else:
            left, right = st.columns(2)
            with left:
                st.subheader("감정 분포")
                st.bar_chart(distribution(output[sentiment], SENTIMENTS), x="분류", y="문의 수", sort=False, height=220)
            with right:
                st.subheader("처리 우선도 분포")
                st.bar_chart(distribution(output[priority], PRIORITIES), x="분류", y="문의 수", sort=False, height=220)
