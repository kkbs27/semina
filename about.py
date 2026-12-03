from base64 import b64encode
from pathlib import Path

import streamlit as st


LOGO_PATH = Path(__file__).with_name("hyundai-card-logo.png")
INTRO_STYLE = """
<style>
.stApp:has(.st-key-intro_page) {
    color-scheme: dark;
    background: #050505;
    color: #f7f7f7;
}
.stApp:has(.st-key-intro_page) [data-testid="stHeader"] {
    background: #050505;
    border-bottom: 1px solid #242424;
    color: #f7f7f7;
}
.stApp:has(.st-key-intro_page) [data-testid="stHeader"] a,
.stApp:has(.st-key-intro_page) [data-testid="stHeader"] button,
.stApp:has(.st-key-intro_page) [data-testid="stTopNavLink"] span,
.stApp:has(.st-key-intro_page) [data-testid="stExpandSidebarButton"] span {
    color: #f7f7f7;
}
.stApp:has(.st-key-intro_page) [data-testid="stTopNavLink"][aria-current="page"],
.stApp:has(.st-key-intro_page) [data-testid="stTopNavLink"]:hover {
    background: #252525;
}
.st-key-intro_page {
    max-width: 76rem;
    margin: 0 auto;
    padding: clamp(4rem, 11vh, 9rem) 0 4rem;
    position: relative;
    isolation: isolate;
    overflow: hidden;
}
.intro-hero {
    position: relative;
    padding: 0 0 0.75rem;
}
.intro-hero::after {
    content: "";
    position: absolute;
    z-index: -1;
    top: 50%;
    right: clamp(1rem, 3.4vw, 4rem);
    width: clamp(12rem, 26vw, 25rem);
    aspect-ratio: 1.62;
    transform: translateY(-24%) rotate(-16deg);
    border-radius: clamp(0.9rem, 1.5vw, 1.5rem);
    border: 1px solid #414956;
    box-shadow: 11px -11px 0 -1px #050505, 11px -11px 0 0 #2a313b,
                22px -22px 0 -1px #050505, 22px -22px 0 0 #171b21;
    background: linear-gradient(145deg, #171b23, #090a0c 72%);
    pointer-events: none;
}
.intro-logo {
    display: block;
    width: clamp(9rem, 14vw, 12rem);
    height: auto;
    filter: brightness(0) invert(1);
    margin-bottom: clamp(2.25rem, 6vw, 4.5rem);
}
.intro-hero h1 {
    color: #fafafa;
    font-size: clamp(3rem, 8vw, 7.5rem);
    font-weight: 800;
    letter-spacing: -0.075em;
    line-height: 1.06;
    margin: 0 0 1.55rem;
    padding: 0;
}
.intro-hero p {
    color: #bcbcc3;
    font-size: clamp(1rem, 1.55vw, 1.2rem);
    line-height: 1.8;
    margin: 0;
    max-width: 41rem;
    word-break: keep-all;
}
.st-key-open_query_tool button, .st-key-open_script_tool button {
    min-height: 3rem;
    padding: 0.65rem 1.4rem;
    border-radius: 0.3rem;
    background: #f5f5f5;
    border-color: #f5f5f5;
    color: #111;
    font-weight: 700;
}
.st-key-open_query_tool button:hover, .st-key-open_script_tool button:hover {
    background: #dce6f6;
    border-color: #dce6f6;
    color: #111;
}
.st-key-open_query_tool button:focus-visible, .st-key-open_script_tool button:focus-visible {
    outline: 2px solid #9fbeff;
    outline-offset: 4px;
}
@media (max-width: 900px) {
    .intro-hero::after { opacity: 0.37; }
}
@media (max-width: 640px) {
    .intro-hero::after { display: none; }
}
</style>
"""


def show_intro(query_tool, script_tool):
    logo = b64encode(LOGO_PATH.read_bytes()).decode("ascii")
    with st.container(key="intro_page"):
        st.html(f"""
            {INTRO_STYLE}
            <section class="intro-hero" aria-labelledby="intro-title">
                <img class="intro-logo" src="data:image/png;base64,{logo}" alt="현대카드">
                <h1 id="intro-title">쿼리, 스크립트 생성기</h1>
                <p>쿼리 생성기로 거래와 고객 정보를 필요한 기준에 맞춰 조회하고 업무 분석에 활용합니다.</p>
                <p>스크립트 생성기로 조사 상담에 필요한 질문을 준비하고 고객 응대에 활용합니다.</p>
            </section>
        """)
        with st.container(horizontal=True):
            if st.button("쿼리 생성 시작", key="open_query_tool"):
                st.switch_page(query_tool)
            if st.button("스크립트 생성 시작", key="open_script_tool"):
                st.switch_page(script_tool)
