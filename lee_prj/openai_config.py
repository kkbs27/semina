from pathlib import Path
import os

from dotenv import dotenv_values
from openai import APIConnectionError, APIStatusError, OpenAI
import streamlit as st


MODEL = "gpt-6-luna"
ENV_FILE = Path(__file__).with_name(".env")


class OpenAIConfigError(Exception):
    """An API configuration error that can be displayed to the user."""


def open_client(*, timeout: float) -> OpenAI:
    try:
        api_key = str(st.secrets.get("OPENAI_API_KEY", "")).strip()
    except FileNotFoundError:
        api_key = ""
    api_key = api_key or os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key and ENV_FILE.is_file():
        try:
            settings = dotenv_values(ENV_FILE, encoding="utf-8-sig", interpolate=False)
            api_key = (settings.get("OPENAI_API_KEY") or "").strip()
        except (OSError, UnicodeError):
            raise OpenAIConfigError(".env 파일을 읽을 수 없습니다. 파일 권한과 UTF-8 인코딩을 확인하세요.") from None
    if not api_key:
        shared_file = ENV_FILE.parent.parent / ".env"
        if shared_file.is_file():
            try:
                source = shared_file.read_text(encoding="utf-8-sig").strip()
                if source.startswith("sk-") and "\n" not in source:
                    api_key = source
                else:
                    api_key = (dotenv_values(shared_file, encoding="utf-8-sig").get("OPENAI_API_KEY") or "").strip()
            except (OSError, UnicodeError):
                raise OpenAIConfigError("공통 .env 파일을 읽을 수 없습니다.") from None
    if not api_key:
        raise OpenAIConfigError(".env 파일 또는 배포 환경의 Secrets에 OPENAI_API_KEY를 설정하세요.")
    return OpenAI(
        api_key=api_key,
        base_url="https://api.openai.com/v1",
        timeout=timeout,
        max_retries=0,
    )


def api_error_message(error: APIConnectionError | APIStatusError) -> str:
    if isinstance(error, APIConnectionError):
        return "OpenAI API에 연결할 수 없거나 요청 시간이 초과되었습니다."
    hints = {
        401: "API 키를 확인하세요.",
        403: "프로젝트의 API 권한을 확인하세요.",
        404: f"프로젝트에서 {MODEL} 모델을 사용할 수 있는지 확인하세요.",
        429: "API 사용량 한도와 결제 설정을 확인하세요.",
    }
    hint = hints.get(error.status_code, "OpenAI API가 요청을 처리하지 못했습니다.")
    return f"HTTP {error.status_code} · {hint}"
