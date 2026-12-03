# Streamlit 배포

이 폴더를 GitHub 저장소의 루트로 올리고 Streamlit Community Cloud에서 해당 저장소를 선택합니다. 앱 파일 경로는 `app.py`, Python 버전은 3.12로 설정합니다.

배포 설정의 Secrets에 다음 항목을 입력합니다.

```toml
OPENAI_API_KEY = "발급받은 API 키"
```

배포가 끝나면 생성된 Streamlit 주소를 공유할 수 있습니다. 기존 저장소의 하위 폴더로 올리는 경우 앱 파일 경로는 `streamlit_deploy/app.py`입니다.
