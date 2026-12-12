# 똑똑하마 Backend

하루 하나의 상식을 정확하게 배우고, 주기적인 복습을 통해 장기 기억으로 연결하는 학습 서비스 **똑똑하마**의 백엔드입니다.

FastAPI를 기반으로 퀴즈 조회 및 채점, 출석, 복습 일정 관리, 코인 보상 기능을 제공하며 Supabase와 Gemini API를 활용합니다.

## 1. 서비스 주소

- Backend: https://hama-backend-oaua.onrender.com
- Swagger UI: https://hama-backend-oaua.onrender.com/docs
- OpenAPI: https://hama-backend-oaua.onrender.com/openapi.json
- Repository: https://github.com/team-hippocrates/hama-backend

## 2. 기술 스택

| 구분 | 기술 |
| --- | --- |
| Language | Python 3.14 |
| Backend | FastAPI, Uvicorn |
| Data Validation | Pydantic |
| Database | Supabase (PostgreSQL) |
| Authentication | Supabase Auth, Bearer Token |
| AI | Google Gemini API, Google Search Grounding |
| Package Manager | uv |
| Deployment | Render |
| Frontend | Flutter (별도 프로젝트) |
| Version Control | Git, GitHub |

## 3. 주요 기능

### 회원 인증
- Supabase Auth를 이용한 이메일 기반 회원가입 및 로그인
- Access Token을 통한 사용자 인증 및 보호된 API 접근
- 사용자 프로필 조회

### 퀴즈
- 역사, 문화, 일반상식, 직장생활 예의 카테고리
- OX 및 4지선다 객관식 퀴즈
- 검증 완료된 신규 문제 조회 및 완료한 문제 제외
- 진행 중인 문제 우선 반환, 오답 시 동일 문제 재도전
- 정답 제출 시 학습 완료 처리 및 해설 제공
- PostgreSQL RPC, 인덱스, Advisory Lock을 활용한 조회 최적화 및 동시 요청 제어

### 출석 및 복습
- 한국 시간(Asia/Seoul) 기준 일반 퀴즈 최초 정답 시 당일 출석 인정
- 전체 출석 일수 및 연속 출석 일수 조회
- 최초 학습 완료일 기준 3일, 7일, 14일, 30일 복습 일정 생성
- 복습 오답 후 같은 단계에서 정답을 맞히면 그날을 기준으로 복습 일정 재설정
- 기한이 도래한 미완료 복습 조회 및 정답 제출

### 코인

| 지급 조건 | 지급량 |
| --- | ---: |
| 일반 퀴즈 최초 정답 | 1 코인 |
| 당일 최초 출석 | 5 코인 |
| 복습 일정별 최초 정답 | 1 코인 |
| 오답 또는 중복 지급 요청 | 0 코인 |

코인 지급 내역과 잔액을 관리하며, RPC 및 고유 제약조건으로 동일 보상의 중복 지급을 방지합니다.

## 4. 프로젝트 구조

```text
hama-backend/
├── app/
│   ├── main.py                 # FastAPI 앱 및 라우터 등록
│   ├── core/
│   │   ├── config.py           # 환경변수 설정
│   │   └── security.py         # 사용자 인증
│   ├── db/
│   │   └── supabase.py         # Supabase 클라이언트
│   ├── routers/
│   │   ├── quizzes.py          # 퀴즈 API
│   │   ├── attendance.py       # 출석 API
│   │   ├── reviews.py          # 복습 API
│   │   └── coins.py            # 코인 API
│   ├── schemas/                # Pydantic 데이터 모델
│   └── services/
│       ├── quiz_generator.py   # AI 퀴즈 생성 및 검증
│       ├── review_service.py   # 복습 일정 생성
│       └── coin_service.py     # 코인 지급
├── .github/                    # GitHub 관련 설정
├── .python-version
├── .gitignore
├── pyproject.toml
├── uv.lock
└── README.md
```

주요 파일만 표시했으며 로컬 환경 파일과 테스트용 개인 스크립트는 생략했습니다.

## 5. 로컬 실행 방법

### 저장소 복제 및 의존성 설치

Python 3.14 및 [uv](https://docs.astral.sh/uv/)가 필요합니다.

```bash
git clone https://github.com/team-hippocrates/hama-backend.git
cd hama-backend
git switch develop
uv python install 3.14
uv sync --locked
```

### 환경변수 설정

프로젝트 루트에 `.env` 파일을 생성합니다.

```dotenv
SUPABASE_URL=https://YOUR_PROJECT.supabase.co
SUPABASE_SECRET_KEY=YOUR_SUPABASE_SECRET_KEY
SUPABASE_PUBLISHABLE_KEY=YOUR_SUPABASE_PUBLISHABLE_KEY
GEMINI_API_KEY=YOUR_GEMINI_API_KEY
GEMINI_MODEL=YOUR_GEMINI_MODEL
```

`SUPABASE_URL`과 `SUPABASE_SECRET_KEY`는 서버 실행에 필수입니다. Gemini 관련 설정은 AI 퀴즈 생성에 사용합니다. 실제 키는 GitHub에 커밋하지 않으며 Secret Key는 프런트엔드에 제공하지 않습니다.

기존 Supabase 프로젝트의 테이블, 인증 설정, RLS 정책 및 RPC 함수가 준비되어 있어야 합니다. 새 Supabase 프로젝트를 사용할 경우 별도의 DB 초기화 작업이 필요합니다.

### 서버 실행

```bash
uv run uvicorn app.main:app --reload
```

- Local API: http://127.0.0.1:8000
- Swagger UI: http://127.0.0.1:8000/docs
- DB 연결 확인: http://127.0.0.1:8000/api/v1/db-test

## 6. API 명세

기본 경로: `/api/v1` (루트 상태 확인 API 제외)

| Method | Endpoint | 설명 | 인증 |
| --- | --- | --- | --- |
| GET | `/` | 서버 실행 확인 | 불필요 |
| GET | `/api/v1/db-test` | DB 연결 확인 | 불필요 |
| GET | `/api/v1/users/me` | 내 프로필 조회 | 필요 |
| GET | `/api/v1/quizzes/types` | 퀴즈 유형 조회 | 불필요 |
| GET | `/api/v1/quizzes/next` | 다음 퀴즈 조회 | 필요 |
| POST | `/api/v1/quizzes/{quiz_id}/submit` | 일반 퀴즈 정답 제출 | 필요 |
| GET | `/api/v1/attendance/me` | 내 출석 현황 조회 | 필요 |
| GET | `/api/v1/reviews/due` | 복습 대상 조회 | 필요 |
| POST | `/api/v1/reviews/{review_id}/submit` | 복습 정답 제출 | 필요 |
| GET | `/api/v1/coins/balance` | 코인 잔액 조회 | 필요 |

### 인증 방식

회원가입, 로그인 및 로그아웃은 프런트엔드의 Supabase Auth SDK를 통해 처리합니다. 인증이 필요한 API에는 로그인 후 발급된 Access Token을 전달합니다.

```http
Authorization: Bearer YOUR_ACCESS_TOKEN
```

Swagger UI에서는 `Authorize` 버튼을 눌러 Access Token을 입력합니다.

### 퀴즈 조회 예시

```http
GET /api/v1/quizzes/next?type=ox
```

`type`: `ox` 또는 `multiple_choice` (기본값: `ox`)

```json
{
  "quiz": {
    "id": 1,
    "category_id": 1,
    "type": "ox",
    "question": "한글은 세종대왕이 창제하였다."
  }
}
```

객관식은 `options` 배열에 `option_key`와 `content`가 추가됩니다. 조회 응답에는 정답이 포함되지 않습니다.

### 정답 제출 예시

```http
POST /api/v1/quizzes/1/submit
Content-Type: application/json
```

```json
{"answer": "O"}
```

OX는 `O`, `X`, 객관식은 `A`, `B`, `C`, `D`를 사용합니다. 복습 제출 API도 동일한 요청 본문을 사용합니다. 정답 여부, 진행 상태, 해설 및 해당하는 보상 정보가 반환됩니다. 상세 응답 모델은 Swagger UI를 참고합니다.

### 주요 HTTP 상태 코드

| 코드 | 설명 |
| --- | --- |
| 200 | 요청 성공 |
| 401 | 인증 실패 또는 유효하지 않은 토큰 |
| 404 | 대상 데이터 없음 |
| 409 | 퀴즈 진행 상태 충돌 또는 중복 완료 |
| 422 | 요청 데이터 검증 실패 |
| 500 | 서버 내부 오류 |
| 503 | DB 연결 확인 실패 |

## 7. 데이터베이스

| 테이블 | 역할 |
| --- | --- |
| profiles | 사용자 프로필 |
| quiz_categories | 퀴즈 카테고리 |
| quizzes | 문제, 정답, 해설, 출처 및 검증 상태 |
| quiz_options | 객관식 보기 |
| user_quiz_progress | 사용자별 퀴즈 진행 상태 |
| attendance | 일별 출석 기록 |
| review_schedules | 사용자별 복습 일정 |
| review_attempts | 복습 제출 기록 |
| coin_wallets | 사용자별 코인 잔액 |
| coin_transactions | 코인 지급 및 사용 내역 |

주요 RPC 함수:

- `get_next_quiz`: 다음 퀴즈 조회 및 진행 기록 생성
- `grant_coins`: 중복 보상 방지 및 코인 잔액 갱신

## 8. AI 퀴즈 생성

Gemini API를 이용해 카테고리, 난이도, 문제 유형에 맞는 퀴즈를 생성합니다.

```text
퀴즈 생성 → 형식 검사 → 중복 검사 → Google Search 기반 검증 → DB 저장
```

검증 항목은 검색 근거의 충분성(`SUPPORTED`), 정답의 정확성(`ANSWER_CORRECT`), 오답용 설명의 적절성(`EXPLANATION_SAFE`)입니다. 세 항목을 통과하고 검색 출처가 존재하는 문제를 저장합니다. 생성된 문제는 `pending` 상태로 저장되며 신규 퀴즈 조회에는 `verified` 상태의 문제만 사용됩니다.

```bash
# 각 카테고리·난이도·유형 조합별 1문제 생성 (총 24문제 목표)
uv run python -m app.services.quiz_generator --count 1

# 역사 / 쉬움 / OX 문제 5개 생성
uv run python -m app.services.quiz_generator --topic 역사 --difficulty easy --type ox --count 5
```

기본 생성 수량은 조합별 20개(총 480개 목표)입니다. 생성 작업은 실제 DB에 데이터를 저장하고 Gemini API 사용량을 발생시키므로 소량 테스트를 권장합니다.

현재 검색 근거의 충분성은 AI 판정에 의존합니다. 출처 신뢰도와 교차 검증 기준 강화는 향후 작업입니다.

### GitHub Actions 자동 생성

- 워크플로는 매주 월요일 00:00 KST에 실행됩니다. UTC Cron은 `0 15 * * 0`입니다.
- 역사·문화·일반상식·직장생활 예의, 난이도 3개, 유형 2개 조합마다 5문제를 목표로 총 120문제를 생성합니다. 중복 및 검증 실패로 저장 개수는 줄어들 수 있습니다.
- 예약 실행과 새 워크플로의 수동 실행은 파일이 기본 브랜치에 있어야 활성화됩니다. 현재 기본 브랜치는 `develop`입니다.

운영 실행 전 승인된 `sql/weekly_quiz_generation.sql`을 해당 Supabase 프로젝트에 적용합니다. 퀴즈와 객관식 보기는 같은 트랜잭션에 `pending`으로 저장됩니다. 예약 실행에서는 이번에 저장한 문항을 추가 검토합니다. 정답·근거·해설·힌트·분야·난이도·보기 적합성을 다시 확인하고, 기존 문항과 문장 유사도가 높은 후보를 제외합니다. 통과한 문항은 `verified`로 바뀌어 출제되며 나머지는 승인 대기로 남습니다.

GitHub 저장소의 **Settings → Secrets and variables → Actions → New repository secret**에서 아래 항목을 설정합니다.

| Secret | 값 |
| --- | --- |
| `SUPABASE_URL` | 대상 Supabase 프로젝트 URL |
| `SUPABASE_SECRET_KEY` | 서버용 Supabase 비밀 키 |
| `GEMINI_API_KEY` | Gemini API 키 |
| `GEMINI_MODEL` | Google Search 검증을 지원하는 Gemini 모델 ID |

수동으로 실행하려면 **Actions → Generate Weekly Quizzes → Run workflow**에서 조합당 1~5문제를 선택합니다. 검증용 첫 실행은 기본값인 1을 사용해 총 24문제를 목표로 합니다. 수동 실행은 기본적으로 승인 대기로 저장합니다. 새 문항도 추가 검토 후 출제하려면 `publish_verified`를 켭니다. 아래 명령은 외부 서비스 호출 없이 계획을 확인합니다.

```bash
uv run python -m app.services.quiz_generator --count 1 --dry-run
```

실행 상세 로그와 **Job Summary**에서 UTC 시작·종료 시간, 목표, 파싱된 생성 후보, 저장, 중복, 검증 실패, 저장 실패·생성 오류와 출제 승인·승인 대기 수를 확인할 수 있습니다. 유효한 후보가 부족하면 미달 수를 표시합니다. 환경변수·권한·카테고리 누락, Gemini 치명적 오류, DB 저장 오류 또는 저장 0건은 실패로 처리합니다. 출제 승인 모드에서 승인 0건도 실패로 처리합니다. 실패 전 저장된 문항은 각 문항의 마지막 상태가 유지됩니다.

실패 시 Job Summary와 오류 단계를 확인하고 Secrets, Gemini 모델·할당량, DB RPC 설치 여부를 확인한 뒤 작은 수량으로 재실행합니다. 중복 검사에서 기존 문제를 건너뜁니다.

## 9. 배포

Render Web Service를 사용하며 기존 Supabase 프로젝트에 연결합니다.

| 항목 | 현재 확인된 설정 |
| --- | --- |
| Runtime | Python |
| Compute | Free |
| Region | Oregon |
| Auto Deploy | 활성화 |
| 배포 브랜치 | `chore/server-deployment` (최초 배포 확인 기준) |

Build Command:

```bash
uv sync --frozen && uv cache prune --ci
```

Start Command:

```bash
uv run -- uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

환경변수는 Render 대시보드에서 등록합니다. `PORT`는 Render가 제공합니다. 지속적인 팀 개발을 위해 자동 배포 대상 브랜치를 `develop`으로 설정하는 것을 권장합니다.

Free 인스턴스는 유휴 상태 이후 첫 요청이 느릴 수 있습니다. Flutter 모바일 앱은 브라우저 CORS 제한을 받지 않으며, Flutter Web을 사용하는 경우 허용 Origin 설정이 필요합니다.

## 10. 협업 방식

- `develop`: 기능 통합 브랜치
- `feature/*`: 기능 개발
- `refactor/*`: 코드 개선 및 최적화
- `chore/*`: 환경 설정 및 유지보수

Issue 생성 → 작업 브랜치 생성 → 구현 → API 테스트 → Pull Request → 리뷰 및 병합 순서로 진행합니다.

## 11. 향후 개선 사항

- [ ] AI 퀴즈 출처 신뢰성 및 교차 검증 기준 강화
- [ ] GitHub Actions 기반 퀴즈 예약 생성
- [ ] 사용자 프로필 이름 및 생년월일 추가
- [ ] 정답 처리, 출석, 복습 일정 및 보상 지급의 트랜잭션 일관성 강화
- [ ] 배포 환경 API 통합 테스트 및 배포 브랜치 확인

