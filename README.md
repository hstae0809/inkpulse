# InkPulse — 웹소설·연재글 작가 전용 글쓰기 스튜디오

Python(Flask) + SQLite + Vanilla JS로 제작한 **웹소설·연재글 작가 전용 글쓰기 보조 웹 애플리케이션**입니다.
작가가 집필에만 집중할 수 있도록 **실시간 글자수·플랫폼 분량 기준 시각화**, **확장 가능한 한국어 맞춤법·문체 검사**, **업로드 예약 카운트다운 및 브라우저 알람**을 하나의 워크스페이스에 통합했습니다.

---

## 주요 기능

1. **작품 / 회차 관리 및 집중 집필 에디터**
   - 좌측 사이드바에서 작품(Project) 및 회차(Episode) CRUD 지원
   - 실시간 **공백 포함 글자수 / 공백 제외 글자수 / 줄 수** 계산
   - 입력 중단 후 **3초 자동 저장(Auto-save)** 및 수동 저장(`Ctrl+S`), 라이트/다크 모드 지원
2. **플랫폼별 회차 기준 길이 확인 및 프리셋**
   - 기본 프리셋(공백 포함): 문피아(5,000~5,500), 네이버 시리즈(5,000~5,500), 카카오페이지(5,000~5,500), 노벨피아(3,000~5,000), 조아라(5,000~5,500)
   - 설정 모달에서 사용자 정의 플랫폼 프리셋 추가·수정·삭제(DB 저장)
   - 최소 기준 미달 / 적정 / 권장 달성 상태를 **색상 프로그레스 바**로 실시간 표시
3. **확장 가능한 한국어 맞춤법·문체 검사 (`services/spellcheck_service.py`)**
   - `BaseSpellChecker` 추상 인터페이스로 검사 엔진을 라우트·UI와 완전 분리
   - 1차 구현: 비공식 크롤링 라이브러리 없이 동작하는 로컬 규칙 기반 검사기 (`되/돼`, `안/않`, `왠지/웬지`, `-던지/-든지`, 중복 공백, 말줄임표 통일 등)
   - 우측 패널에서 원문 위치 선택(`위치 보기`), 원클릭 `수정 적용`, `모두 수정` 지원
4. **업로드 예약 시간 설정 및 알람**
   - 회차별 업로드 목표 일시(`scheduled_at`) 저장 및 상단 최단 예정 업로드 실시간 카운트다운
   - **Web Notification API + Web Audio API** 내장 알림음으로 예정 시각 **10분 전** 및 **정각** 알림

---

## 기술 스택 및 디렉토리 구조

- **Backend**: Python 3.10+, Flask, Flask-SQLAlchemy (SQLite), python-dotenv
- **Frontend**: HTML5, CSS3 (CSS Variables 다크모드), Vanilla JavaScript (Fetch API, Web Notification API, Web Audio API)
- **Testing**: pytest

```text
inkpulse/
├── app.py                        # Flask 앱 팩토리(create_app) 및 진입점
├── config.py                     # 환경 설정 (SQLite URI, SECRET_KEY)
├── models.py                     # Project, Episode, PlatformPreset 모델 + 시드 데이터
├── routes/
│   ├── web.py                    # 메인 에디터 뷰 블루프린트
│   └── api.py                    # REST API 블루프린트
├── services/
│   └── spellcheck_service.py     # BaseSpellChecker 추상화 + 규칙 기반 한국어 검사기
├── templates/index.html          # 3패널 모던 에디터 UI + 플랫폼 설정 모달
├── static/
│   ├── css/style.css             # 라이트/다크 모드 스타일시트
│   └── js/editor.js              # CRUD, 3초 자동저장, 맞춤법 적용, 알람 로직
└── tests/test_inkpulse.py        # API 및 맞춤법 검사기 테스트
```

---

## 로컬 실행 및 테스트 방법 (Windows PowerShell)

```powershell
cd C:\Users\Hst\inkpulse
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 서버 실행 (http://127.0.0.1:5000)
python app.py

# 자동화 테스트 실행
pytest -v
```

---

## 고도화 로드맵 및 실사용자 피드백 반영 내역

### 실사용자 피드백 반영 개선 내역 (v1.1)
실제 웹소설 작성 테스트 중 수집된 피드백 DB 내역을 기반으로 아래 기능을 개선했습니다:
- **개인화 워크스페이스 격리**: 로그인/회원가입 첫 화면 및 유저별 고유 토큰(`/w/<workspace_token>`)을 발급해 타인과 작품·회차가 공유되지 않도록 완전 분리
- **작품 관리 UX 개선** *(피드백: "새 작품 등록 시 팝업 창이 오류 같다, 리스트에서 바로 이름 수정 및 정리")*: 브라우저 `prompt()` 제거, `+ 새 작품` 클릭 즉시 생성 + 사이드바 인라인 제목 수정 + 작품별 접기/펼치기 아코디언 도입
- **주간 요일·시간 연재 예약** *(피드백: "작가는 특정 날짜보다 요일+시간(예: 월 오후 9시)을 사용")*: 월~일 요일 체크 칩 + 시간 선택기로 다음 연재 시각 자동 계산 및 10분 전/정각 알람 연동
- **맞춤법·문체 검사기 v2 보강** *(피드백: "맞춤법 검사 실행 체감 및 탐지율 부족")*: 45+ 실전 웹소설 오탈자·띄어쓰기 규칙(쌍시옷 받침 누락, `할 수 있/것 같`, `안 돼요` 등) 확장 및 중복 매칭 제거, 실행 중 로딩/토스트 피드백 추가

### 향후 고도화 계획 (Phase 2)
- [ ] **맞춤법 검사기 고도화**: `BaseSpellChecker` 구현체로 Gemini API 또는 외부 맞춤법 API를 추가해 문맥 기반 교정 지원
