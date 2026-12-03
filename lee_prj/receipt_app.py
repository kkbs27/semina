from collections import Counter
from hashlib import sha256
from pathlib import Path

import pandas as pd
import streamlit as st
from openai import APIConnectionError, APIStatusError
from pydantic import ValidationError

from inquiry_analysis import AnalysisError, append_csv_columns, csv_download, group_inquiries, read_csv
from openai_config import MODEL, OpenAIConfigError, api_error_message, open_client
from receipt_analysis import CATEGORIES, analyze_receipt_batch, parse_won, receipt_payload


def suggested_column(columns: list[str], aliases: tuple[str, ...]) -> int | None:
    normalized = {"".join(column.casefold().split()): index for index, column in enumerate(columns)}
    return next((normalized[name] for name in aliases if name in normalized), None)


st.set_page_config(page_title="영수증 분석", page_icon=":material/receipt_long:", layout="wide")
st.title("영수증 분석")

sample = Path(__file__).with_name("sample_receipts.csv")
with st.container(border=True):
    uploaded = st.file_uploader("영수증 CSV", type="csv", max_upload_size=20)
    if uploaded is None:
        st.caption("영수증당 한 행으로 작성하고, 가맹점과 결제 금액 열을 포함하세요. 금액은 원화(KRW) 기준입니다.")
        st.download_button("샘플 CSV 다운로드", sample.read_bytes(), sample.name, "text/csv", on_click="ignore")
        st.session_state.pop("receipt_analysis", None)
        st.stop()

    data = uploaded.getvalue()
    file_id = sha256(data).hexdigest()
    try:
        frame, _ = read_csv(data)
    except ValueError as error:
        st.error(str(error))
        st.stop()
    if frame.empty:
        st.warning("CSV에 분석할 영수증 행이 없습니다.")
        st.stop()

    with st.expander("데이터 구조와 미리보기", expanded=True):
        st.caption(f"{len(frame):,}행 · {len(frame.columns):,}열")
        st.dataframe(frame.head(5), hide_index=True, width="stretch")

    columns = frame.columns.tolist()
    with st.container(horizontal=True):
        merchant_column = st.selectbox(
            "가맹점 열", columns, placeholder="가맹점 열 선택",
            index=suggested_column(columns, ("가맹점", "상호", "상호명", "매장명", "merchant", "vendor")),
            key=f"receipt-merchant-{file_id}",
        )
        amount_column = st.selectbox(
            "결제 금액 열 (원)", columns, placeholder="결제 금액 열 선택",
            index=suggested_column(columns, ("결제금액", "총액", "합계", "금액", "total", "amount", "amount_krw")),
            key=f"receipt-amount-{file_id}",
        )
        detail_column = st.selectbox(
            "구매 내역 열 (선택)", columns, placeholder="구매 내역 열 선택",
            index=suggested_column(columns, ("구매내역", "품목", "상세내역", "내역", "items", "details", "description")),
            key=f"receipt-detail-{file_id}",
        )
    if merchant_column is None or amount_column is None:
        st.info("가맹점 열과 결제 금액 열을 선택하세요.")
        st.stop()
    selected = [column for column in (merchant_column, amount_column, detail_column) if column is not None]
    if len(set(selected)) != len(selected):
        st.warning("가맹점, 결제 금액, 구매 내역에 서로 다른 열을 선택하세요.")
        st.stop()

amounts = [parse_won(raw) for raw in frame[amount_column]]
merchants = frame[merchant_column].str.strip()
details = frame[detail_column].str.strip() if detail_column else [""] * len(frame)
payloads = {
    index: receipt_payload(index, merchant, detail, amount)
    for index, (merchant, detail, amount) in enumerate(zip(merchants, details, amounts))
    if amount is not None and (merchant or detail)
}
valid_amounts = [amount for amount in amounts if amount is not None]
with st.container(horizontal=True):
    st.metric("결제 합계", f"{sum(amount for amount in valid_amounts if amount > 0):,}원", border=True)
    st.metric("환불 합계", f"{-sum(amount for amount in valid_amounts if amount < 0):,}원", border=True)
    st.metric("순지출", f"{sum(valid_amounts):,}원", border=True)
if len(valid_amounts) < len(frame):
    st.warning(f"금액이 비어 있거나 형식이 맞지 않는 {len(frame) - len(valid_amounts):,}건은 합계에서 제외했습니다.")
if len(valid_amounts) > len(payloads):
    st.caption(f"가맹점과 구매 내역이 모두 비어 있는 {len(valid_amounts) - len(payloads):,}건은 금액 집계에만 반영했습니다.")

selection = (file_id, merchant_column, amount_column, detail_column)
if st.session_state.get("receipt_analysis", {}).get("selection") != selection:
    st.session_state.receipt_analysis = {"selection": selection, "results": {}, "failed": set(), "error": ""}
state = st.session_state.receipt_analysis
results = state["results"]
failed = state["failed"]
pending = {index: payload for index, payload in payloads.items() if index not in results}

st.caption(f"분류를 시작하면 선택한 가맹점·구매 내역과 원화 결제 금액을 `{MODEL}`에 전송합니다.")
label = "남은 영수증 분석" if results or failed else "영수증 분석 시작"
if st.button(label, key="analyze-receipts", type="primary", icon=":material/analytics:", disabled=not pending):
    state["error"] = ""
    progress = st.progress(len(results) / len(payloads), text="영수증 분석 중…")
    try:
        with open_client(timeout=60.0) as client:
            for batch in group_inquiries(pending):
                row_ids = {row_id for row_id, _ in batch}
                try:
                    results.update(analyze_receipt_batch(client, batch))
                except (ValidationError, AnalysisError):
                    failed.update(row_ids)
                except (APIConnectionError, APIStatusError):
                    failed.update(row_ids)
                    raise
                else:
                    failed.difference_update(row_ids)
                progress.progress(len(results) / len(payloads), text=f"분석 완료 {len(results):,}/{len(payloads):,}건")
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
    st.warning(f"{len(failed):,}건을 분석하지 못했습니다. 남은 영수증만 다시 분석할 수 있습니다.")

rows = []
spending = Counter()
for index, amount in enumerate(amounts):
    result = results.get(index)
    normalized = "" if amount is None else str(amount)
    if result:
        rows.append((normalized, result.category, result.summary, result.review, "완료"))
        spending[result.category] += amount
    else:
        if amount is None:
            status = "금액 확인 필요"
        elif index not in payloads:
            status = "구매 정보 없음"
        elif index in failed:
            status = "실패"
        else:
            status = "미분석"
        rows.append((normalized, "", "", "", status))

output, added = append_csv_columns(frame, ("원화 금액", "지출 분류", "구매 요약", "검토 메모", "분석 상태"), rows)
st.header("영수증 결과")
st.caption(f"분류 대상 {len(payloads):,}건 중 {len(results):,}건 완료")
st.download_button(
    "영수증 결과 CSV 다운로드", data=csv_download(output),
    file_name=f"{Path(uploaded.name).stem}_analyzed.csv", mime="text/csv",
    icon=":material/download:", on_click="ignore",
)
table_tab, chart_tab = st.tabs(["결과 표", "분류별 순지출"])
with table_tab:
    st.dataframe(
        output, hide_index=True, width="stretch",
        column_order=[merchant_column, *added, *(name for name in columns if name != merchant_column)],
    )
with chart_tab:
    if results:
        chart_data = pd.DataFrame([(name, spending[name]) for name in CATEGORIES if name in spending], columns=["지출 분류", "순지출 (원)"])
        st.bar_chart(chart_data, x="지출 분류", y="순지출 (원)", horizontal=True, sort=False)
        st.caption("분류가 완료된 영수증의 결제 금액에서 환불 금액을 뺀 값입니다.")
    else:
        st.info("영수증을 분류하면 순지출 차트가 표시됩니다.")
