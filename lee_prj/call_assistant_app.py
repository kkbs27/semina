from datetime import datetime, timedelta, timezone
from typing import Callable

import streamlit as st

from call_investigation import (
    EXAMPLE_DAY, EXAMPLES, TYPES, CallAnalysisError, analyze_call, example_workbook,
    make_prompt, mask, read_workbooks,
)
from call_live_voice import live_voice
from call_record_pdf import make_record_pdf
from openai_config import MODEL


KST = timezone(timedelta(hours=9))
INPUTS = {"activity": "거래·신청 내역", "findings": "이상 징후·관련 이력", "checks": "직접 확인할 사항"}


def initialize() -> None:
    defaults = {
        "mode": "phishing", "call_id": "", "reference": datetime.now(KST).date(),
        "activity": "", "findings": "", "checks": "", "turns": [], "asked": [],
        "decision": "미결정", "call_notes": "", "send_auto": False,
        "run_analysis": False, "advice": None, "model": "", "analysis_version": None,
        "call_error": "", "example_active": None, "example_index": 0,
        "upload_feedback": "", "imported_rows": {}, "call_epoch": 0, "voice_seen": "",
    }
    for key, default in defaults.items():
        st.session_state.setdefault(key, default)


def reset_call() -> None:
    epoch = st.session_state.call_epoch + 1
    for key in (
        "mode", "call_id", "reference", *INPUTS, "turns", "asked", "decision", "call_notes",
        "send_auto", "run_analysis", "advice", "model", "analysis_version", "call_error",
        "example_active", "example_index", "upload_feedback", "imported_rows", "call_epoch", "voice_seen",
    ):
        st.session_state.pop(key, None)
    initialize()
    st.session_state.call_epoch = epoch


def change_mode() -> None:
    state = st.session_state
    state.asked = []
    state.decision = "미결정"
    state.call_error = ""
    state.example_active = None
    state.call_epoch += 1


def apply_upload(upload_key: str) -> None:
    state = st.session_state
    files = state.get(upload_key) or []
    if not files:
        return
    imported, messages = read_workbooks([(file.name, file.getvalue()) for file in files], state.reference)
    if any(imported.values()):
        for key, value in imported.items():
            previous_rows = set(state.imported_rows.get(key, ()))
            entered = [line for line in state[key].splitlines() if line not in previous_rows]
            state[key] = "\n".join(dict.fromkeys([*entered, *value.splitlines()]))[:8000]
        state.imported_rows = {key: value.splitlines() for key, value in imported.items()}
    state.upload_feedback = " · ".join(messages) or "인식된 데이터가 없습니다. 헤더를 확인하거나 직접 입력하세요."


def register_turn(text: str, signal: str = "") -> None:
    state = st.session_state
    text = text.strip()
    if not text:
        return
    state.turns = [*state.turns, {
        "time": datetime.now(KST).strftime("%H:%M:%S"),
        "text": text[:3000],
        "signal": signal[:200],
    }]
    state.call_error = ""
    state.run_analysis = state.send_auto


def register_voice(event: dict) -> None:
    state = st.session_state
    event_id, text = event.get("id"), event.get("text")
    if not isinstance(event_id, str) or not isinstance(text, str) or event_id == state.voice_seen:
        return
    state.voice_seen = event_id
    signal = event.get("signal")
    register_turn(text, signal if isinstance(signal, str) else "")


def next_example() -> None:
    state = st.session_state
    lines = EXAMPLES[state.example_active][3]
    index = state.example_index
    if index < len(lines):
        register_turn(lines[index])
        state.example_index += 1
        state.run_analysis = True


def load_example(show_result: bool) -> None:
    selected = st.session_state.example_choice
    reset_call()
    state = st.session_state
    _, state.mode, state.checks, _ = EXAMPLES[selected]
    state.call_id = "DEMO-" + selected.upper()
    state.reference = EXAMPLE_DAY
    workbook, feedback = read_workbooks([("가상 사례", example_workbook(selected))], EXAMPLE_DAY)
    state.activity = workbook["activity"]
    state.findings = workbook["findings"]
    state.imported_rows = {key: value.splitlines() for key, value in workbook.items()}
    state.upload_feedback = " · ".join(feedback)
    state.example_active = selected
    if show_result:
        next_example()
        next_example()
        state.run_analysis = True


def remove_turn(index: int) -> None:
    state = st.session_state
    state.turns = [turn for i, turn in enumerate(state.turns) if i != index]
    state.call_error = ""
    state.run_analysis = state.send_auto


def request_analysis() -> None:
    st.session_state.run_analysis = True


def mark_asked(question: str) -> None:
    state = st.session_state
    state.asked = [*state.asked, question]


def record_pdf_loader(advice) -> Callable[[], bytes]:
    state = st.session_state
    basic = [
        ("조사 유형", TYPES[state.mode]), ("상담 관리번호", state.call_id),
        ("조회 기준일", state.reference.isoformat()), ("처리 결과", state.decision),
    ]
    evidence = [(label, state[key]) for key, label in INPUTS.items()]
    turns, asked, notes = list(state.turns), list(state.asked), state.call_notes
    suggestions = [advice.next_question, *advice.ordered_checks[:5]] if advice else []
    return lambda: make_record_pdf(basic, evidence, turns, asked, notes, suggestions)


st.set_page_config(page_title="카드사 조사 상담 지원", layout="wide")
initialize()
state = st.session_state
st.title("카드사 조사 상담 지원")
with st.container(horizontal=True, vertical_alignment="center"):
    st.caption(f"OpenAI · {MODEL} · 등록된 회원 발화로 다음 질문을 생성합니다.")
    with st.popover("새 상담"):
        st.write("현재 입력과 상담 기록을 지우고 새 상담을 시작합니다.")
        st.button("새 상담 시작", on_click=reset_call, type="primary")

with st.expander("가상 사례로 체험", expanded=True, icon=":material/science:"):
    sample = st.selectbox("가상 상담 사례", list(EXAMPLES), format_func=lambda key: EXAMPLES[key][0], key="example_choice")
    with st.container(horizontal=True):
        st.button("예시 결과 바로 보기", type="primary", on_click=load_example, args=(True,))
        st.button("발화 한 줄씩 실습", on_click=load_example, args=(False,))
        st.download_button("샘플 엑셀 받기", data=lambda key=sample: example_workbook(key),
                           file_name=f"sample_{sample}.xlsx", on_click="ignore")
    st.caption("예시 결과 바로 보기를 누르면 가상 조사 내용과 발화 두 건을 AI가 분석합니다. 발화 한 줄씩 실습에서는 다음 발화를 등록할 때마다 결과가 갱신됩니다.")

prep, conversation, output = st.columns([0.95, 1.05, 1.35], gap="medium")
with prep, st.container(border=True):
    st.subheader("사전 조사")
    st.selectbox("조사 유형", list(TYPES), format_func=TYPES.__getitem__, key="mode", on_change=change_mode)
    st.text_input("상담 관리번호", key="call_id", max_chars=80)
    st.date_input("조회 기준일", key="reference", help="엑셀 가져오기는 날짜가 확인되는 카드·가맹점 거래에 최근 3개월 범위를 적용합니다.")
    upload_key = f"call_upload_{state.call_epoch}"
    uploads = st.file_uploader("조사 엑셀", type=["xlsx", "xlsm"], accept_multiple_files=True,
                               key=upload_key, max_upload_size=18)
    if uploads:
        st.button("엑셀 내용 반영", on_click=apply_upload, args=(upload_key,))
    if state.upload_feedback:
        st.caption(state.upload_feedback)
    merchant = state.mode == "merchant"
    st.text_area(INPUTS["activity"], key="activity", max_chars=8000, height=105,
                 placeholder="승인일시·가맹점·금액·품목" if merchant else "카드 사용 내역·대출 신청 시점과 금액")
    st.text_area(INPUTS["findings"], key="findings", max_chars=8000, height=105,
                 placeholder="실제 제공·별도 입금·수수료·환불" if merchant else "상환·악성앱 설치 시점·동시대출 사유")
    st.text_area(INPUTS["checks"], key="checks", max_chars=1000, placeholder="한 줄에 한 항목씩 입력")

with conversation:
    with st.container(border=True):
        st.subheader("통화 입력")
        st.toggle("발화 등록 시 OpenAI로 보내 자동 분석", key="send_auto",
                  help="조사 메모와 회원 발화가 OpenAI API로 전송됩니다. 이 기능을 켜면 확정 발화마다 분석을 요청합니다.")
        if state.example_active:
            title, _, _, example_turns = EXAMPLES[state.example_active]
            st.caption(f"{title} · {state.example_index}/{len(example_turns)}건 등록")
            st.button("다음 예시 발화", on_click=next_example,
                      disabled=state.example_index >= len(example_turns))
        with st.form("call_turn", clear_on_submit=True, border=False):
            utterance = st.text_area("회원 발화", height=98, max_chars=3000,
                                     placeholder="회원 발화를 입력하거나 전사 내용을 붙여넣으세요.")
            submitted = st.form_submit_button("발화 등록", type="primary", icon=":material/add_comment:")
        if submitted:
            register_turn(utterance)
        with st.expander("실시간 음성 입력", icon=":material/mic:", key="voice_panel", on_change="rerun") as voice_panel:
            if voice_panel.open:
                live_voice(key=f"call_voice_{state.call_epoch}", acknowledged=state.voice_seen, on_turn=register_voice)
            st.caption("지원 브라우저의 한국어 기기 내 전사를 사용합니다. 배경음과 피치는 입력 품질 참고입니다.")
    with st.container(border=True):
        st.subheader("발화 기록")
        if not state.turns:
            st.caption("등록된 발화가 없습니다.")
        for index, turn in reversed(list(enumerate(state.turns))):
            with st.expander(f"{turn['time']} · {turn['text'][:42]}", expanded=index == len(state.turns) - 1):
                st.text(turn["text"])
                if turn["signal"]:
                    st.caption(turn["signal"])
                st.button("발화 삭제", key=f"delete_turn_{index}", on_click=remove_turn, args=(index,))
    with st.container(border=True):
        st.subheader("담당자 기록")
        outcomes = ["미결정", "정상 판정", "추가 확인", "내부 검토 이관" if merchant else "대출 취소 처리"]
        st.selectbox("처리 결과", outcomes, key="decision")
        st.text_area("확인한 사실과 처리 근거", key="call_notes", max_chars=6000)

instructions, payload = make_prompt(
    state.mode, state.activity, state.findings, state.checks, state.turns, state.asked,
)
version = (state.mode, state.activity, state.findings, state.checks, tuple(tuple(turn.items()) for turn in state.turns))
with output:
    with st.container(border=True):
        st.subheader("실시간 AI 분석")
        latest = state.turns[-1] if state.turns else None
        if latest:
            st.caption(f"회원 발화 {len(state.turns)}건 반영 · 최신 {latest['time']}")
            st.text(mask(latest["text"]))
        else:
            st.caption("발화가 없을 때는 사전 조사 내용으로 첫 질문을 만들 수 있습니다.")
        st.button("현재 내용으로 AI 분석", type="primary", icon=":material/auto_awesome:",
                  on_click=request_analysis, disabled=not (state.turns or any(state.get(key) for key in INPUTS)))
        with st.expander("실시간 API 프롬프트", icon=":material/data_object:"):
            st.caption("서버가 보내는 조사 자료입니다. 번호 일부를 가리며, 자유 입력에 남은 식별정보는 전송 전에 확인하세요.")
            st.code(f"{payload}\n\n{instructions}", language=None, wrap_lines=True, height=210)
        if state.run_analysis:
            state.run_analysis = False
            state.call_error = ""
            if state.turns or any(state.get(key) for key in INPUTS):
                with st.spinner("OpenAI가 확인 질문과 대응 멘트를 생성하고 있습니다…"):
                    try:
                        state.advice, state.model = analyze_call(instructions, payload)
                        state.analysis_version = version
                    except CallAnalysisError as error:
                        state.call_error = str(error)
    advice = state.advice if state.analysis_version == version and not state.call_error else None
    if state.call_error:
        st.error(state.call_error)
    if advice:
        with st.container(border=True):
            st.subheader("지금 읽을 질문")
            st.info(advice.next_question)
            st.caption(f"AI 응답 · {state.model}")
            st.markdown("**제안 근거**")
            st.text(advice.reason)
            st.button("질문함", on_click=mark_asked, args=(advice.next_question,),
                      disabled=advice.next_question in state.asked)
            if advice.followups:
                st.markdown("**답변별 후속 멘트**")
                for item in advice.followups[:2]:
                    st.caption(item.condition)
                    st.text(item.line)
        with st.container(border=True):
            st.subheader("확인 순서와 발화 상태")
            for index, check in enumerate(advice.ordered_checks[:5],1):
                st.text(f"{index}. {check}")
            for observation in advice.observations[:5]:
                st.text("• " + observation)
            st.caption(advice.member_expressed_state)
    elif state.advice and not state.call_error:
        st.info("조사 내용이나 발화가 바뀌었습니다. 현재 내용으로 다시 분석할 수 있습니다.")
    st.download_button("상담 기록 PDF", data=record_pdf_loader(advice), file_name="call_investigation_record.pdf",
                       mime="application/pdf", on_click="ignore", icon=":material/download:")
