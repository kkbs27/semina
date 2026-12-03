from pathlib import Path
from typing import Callable

import streamlit as st


_VOICE = st.components.v2.component(
    "investigation_local_voice",
    html="""
    <div class="controls">
        <label>입력 <select id="source"><option value="mic">마이크 / 운영체제 통화 입력</option>
        <option value="tab">브라우저 탭 공유 오디오</option></select></label>
        <label><input id="auto" type="checkbox"> 확정 전사 자동 등록</label>
        <button id="start" type="button">청취 시작</button>
        <button id="stop" type="button">중지</button>
        <button id="install" type="button">한국어 음성팩 설치</button>
    </div>
    <p id="status" role="status">회원 음성만 연결하거나, 전사를 확인한 후 등록하세요.</p>
    <p id="signal"></p>
    <label for="review">확정된 전사 (수정 가능)</label>
    <textarea id="review" rows="2" maxlength="3000"></textarea>
    <button id="submit" type="button">전사 등록</button>
    """,
    css="""
    .controls{display:flex;align-items:center;gap:.5rem;flex-wrap:wrap}
    #status,#signal{font-size:.88rem;margin:.4rem 0;color:var(--st-text-color)}
    button,select,textarea{font:inherit;color:var(--st-text-color);background:var(--st-background-color);border:1px solid var(--st-border-color, #9ba7ad);border-radius:.4rem;padding:.35rem .6rem}
    textarea{display:block;width:100%;margin:.3rem 0;box-sizing:border-box}
    """,
    js=Path(__file__).with_name("call_live_voice.js").read_text(encoding="utf-8"),
)


def live_voice(*, key: str, acknowledged: str, on_turn: Callable[[dict], None]) -> None:
    def receive() -> None:
        event = st.session_state[key].turn
        if isinstance(event, dict):
            on_turn(event)

    _VOICE(key=key, data={"ack": acknowledged}, on_turn_change=receive)
