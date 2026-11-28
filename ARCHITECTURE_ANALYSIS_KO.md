# examor 리포지토리 전체 구조 및 개선 분석

- 분석 대상: `examor` 저장소 `main` 브랜치
- 분석 기준: 정적 소스 분석, 설정·스키마·문서 교차 확인
- 주요 구성: `server/` FastAPI 백엔드, `app/` Vue 레거시 클라이언트, `next/` Next.js 전환 클라이언트, `database/` MySQL 초기화, `docs/` 학습·기여 문서
- 제품 목적: 사용자가 작성한 학습 노트에서 LLM으로 문제를 만들고, 답안을 평가하며, 복습 주기에 따라 반복 학습하는 애플리케이션

## 1) 기능 상세설명

### 1.1 노트와 파일 관리

노트는 학습 주제의 컨테이너이며 여러 Markdown 파일을 포함한다.

- 노트 생성: 이름, 언어, 문제 유형, 파일을 받아 노트를 만들고 파일 처리를 시작한다.
- 파일 추가·삭제: 기존 노트에 Markdown 파일을 추가하거나 특정 파일을 삭제한다.
- 업로드 상태: `t_file.is_uploading` 및 WebSocket `/ws/file/uploading`으로 업로드 진행 상태를 조회한다.
- 아이콘 변경: `/note/icon`에서 노트 표시 아이콘을 갱신한다.
- 파일별 문제 수: `/file/{id}/questionCount`로 생성된 문제 수를 표시하려는 구조다.

구현 경로는 다음과 같다.

- 구버전: `server/main.py` → `server/apis/note.py` → `server/utils/file_handler.py`
- Next.js: `next/app/api/note/create/route.ts` 또는 `next/app/api/file/upload/route.ts` → `next/langchain/chain/index.ts`

현재 백엔드는 사실상 Markdown 중심이다. 로드맵에는 PDF, DOCX, Notion DB 지원이 미완료로 남아 있다.

### 1.2 문서 분할과 질문 생성

업로드된 파일은 임시 파일로 저장된 후 loader가 LangChain `Document` 목록으로 분할한다.

1. 파일 원문을 읽는다.
2. Markdown 헤더와 내용 기준으로 문서 조각을 만든다.
3. 각 조각을 `t_document`에 저장한다.
4. 현재 역할과 선택한 문제 유형에 맞는 prompt를 선택한다.
5. LLM에 제목과 문서 내용을 전달한다.
6. 응답을 문제 단위로 분리하고 형식 검증을 통과한 문제만 `t_question`에 저장한다.

지원 문제 유형은 코드와 UI에서 `short`, `choice`, `blank`로 확인된다. 구버전 Python prompt는 언어별·역할별 파일(`server/prompts/en`, `server/prompts/cn`)로 분리되어 있고, Next.js는 `next/langchain/prompt`를 사용한다.

### 1.3 답안 평가

사용자가 문제에 답하면 `/question/examine`이 SSE(`text/event-stream`)로 LLM 평가 결과를 스트리밍한다.

- 입력: 질문 ID, 문맥, 질문, 답안, 역할, 문제 유형
- LLM 출력: 평가 설명과 점수
- 저장: 답안과 평가 결과를 `last_answer`에 결합하고 점수·다음 복습일을 갱신
- UI: 질문 목록에서 QA 화면으로 이동하고 답안을 제출하는 형태

답안 평가의 핵심은 `server/llm_services/langchain_chain.py:Chain.aexamine_answer`이다. 점수 파싱은 정규식으로 첫 숫자를 추출하는 방식이어서 LLM 출력 형식이 흔들리면 복습 계산도 영향을 받는다.

### 1.4 Ebbinghaus 기반 복습

`server/utils/ebbinghaus.py`의 `handle_ebbinghaus_memory`가 점수 구간을 복습 간격으로 변환한다. `t_question.push_date`가 다음 출제일이고, `is_pushed_today`와 `is_answered_today`가 당일 상태를 나타낸다.

MySQL 이벤트 `update_is_answered_today_event`는 매일 자정 두 상태를 `0`으로 되돌린다. 문제 조회 SQL은 오늘 복습할 문제, 만료된 문제, 신규 문제를 구분하는 역할을 한다.

### 1.5 문제은행

`server/question_bank/`의 언어·카테고리별 JSON과 `docs/question-bank/`의 원문 문서가 문제은행 자산이다.

- `/bank/{language}/categories`: 카테고리 조회
- `/bank/{language}/{category}`: 해당 카테고리의 은행 목록 조회
- `/bank/import`: 선택한 은행을 사용자 노트로 가져오기

`server/utils/bank_handler.py`는 파일 시스템에서 JSON을 찾고, `server/apis/bank.py`가 DB 저장을 연결한다. 가져온 데이터는 일반 업로드와 유사하게 파일·문서·문제 테이블에 저장된다.

### 1.6 프로필과 LLM 설정

`t_profile`에 질문 수, 역할, 현재 모델, OpenAI/Azure/Anthropic/Notion 설정을 저장한다.

- `GET/PUT /profile`: 설정 조회·수정
- `GET /profile/auth/llm`: LLM API 연결 확인
- `GET/POST /profile/data`: Excel 기반 데이터 백업·복원
- 서버 startup 시 `set_profile_to_env`가 프로필을 환경변수로 반영

지원 모델 어댑터는 Python 구현에서 OpenAI, Azure, Anthropic으로 구분된다. Next.js에도 `PureLlm`과 통합 LLM 어댑터가 별도로 존재한다.

## 2) 자료구조

### 2.1 관계형 데이터 모델

```text
T_PROFILE (설정 1건)

T_NOTE 1 ─── N T_FILE 1 ─── N T_DOCUMENT 1 ─── N T_QUESTION
```

#### `t_note`

| 필드 | 의미 |
|---|---|
| `id` | 노트 PK |
| `name` | 노트 표시명 |
| `icon` | Material Design Icons 이름 |
| `upload_date` | 생성·갱신 시각 |

#### `t_file`

| 필드 | 의미 |
|---|---|
| `id` | 파일 PK |
| `note_id` | `t_note.id` FK, 노트 삭제 시 cascade |
| `file_name` | 원본 파일명 |
| `is_uploading` | 문자열 `0/1` 업로드 상태 |
| `question_count` | 파일에서 생성된 문제 수 |
| `upload_date` | 생성·갱신 시각 |

#### `t_document`

| 필드 | 의미 |
|---|---|
| `id` | 문서 조각 PK |
| `note_id` | 노트 ID |
| `file_id` | `t_file.id` FK, 파일 삭제 시 cascade |
| `file_name` | 원본 파일명 |
| `document` | 분할된 원문 `TEXT` |
| `upload_date` | 저장 시각 |

`note_id` 자체에는 FK가 없고 `file_id`로 파일과 연결된다. 따라서 애플리케이션이 노트·파일·문서 관계를 일관되게 관리해야 한다.

#### `t_question`

| 필드 | 의미 |
|---|---|
| `id` | 문제 PK |
| `content` | 문제 본문 |
| `document_id` | 문서 조각 FK |
| `question_type` | short/choice/blank 등 |
| `designated_role` | 생성 당시 역할 |
| `push_date` | 다음 복습일 |
| `is_pushed_today` | 오늘 출제 여부 |
| `is_answered_today` | 오늘 답변 여부 |
| `progress` | 누적 점수 또는 진행값 |
| `last_answer` | 답안과 평가 결과 |
| `upload_date` | 생성·갱신 시각 |

#### `t_profile`

질문량·역할·현재 모델과 API key, base URL, model, Azure deployment, Anthropic version, Notion key를 보관한다. API credential을 일반 설정과 같은 테이블 및 Excel 백업으로 취급하므로 보안 설계가 필요하다.

### 2.2 애플리케이션 입력·출력 자료구조

`server/utils/types.py`의 Pydantic 모델은 `Profile`, `Icon`, `AnswerQuestion`, `ImportBankData`를 정의한다. `server/utils/api_result.py`는 성공 여부와 메시지·데이터를 포함하는 공통 응답을 제공한다.

프런트엔드의 주요 TypeScript 자료형은 `next/types/global`과 Prisma 타입을 중심으로 구성된다. Next.js는 `@prisma/client`의 `TProfile`을 LLM Chain에 전달하며, 개발 모드에서는 전역 Prisma Client를 재사용한다.

### 2.3 데이터베이스 사용 방식

- DB: MySQL 8.0, Docker 서비스명 `database`
- 개발 포트: 호스트 `52020` → 컨테이너 `3306`
- 백엔드 포트: `51717`
- Vue 앱 포트: `51818`
- Python DB 접근: `server/db_services/MySQLHandler.py`가 매 요청 연결하는 SQL helper
- Next.js DB 접근: Prisma Client 및 `next/lib/db-handler/*`
- 초기화: `database/database.sql`

두 애플리케이션 세대가 서로 다른 DB 접근 계층을 가진다. Python 쪽은 raw SQL, Next.js 쪽은 Prisma를 사용하므로 마이그레이션 시 스키마와 명명 규칙을 단일 기준으로 정리해야 한다.

## 3) 함수, 클래스

### 3.1 백엔드 핵심 모듈

| 모듈 | 주요 함수·클래스 | 책임 |
|---|---|---|
| `server/main.py` | FastAPI route 함수, `startup` | HTTP/WebSocket 엔드포인트 등록 및 위임 |
| `server/apis/note.py` | `add_note`, `add_file`, `get_note`, `delete_note` | 노트 유스케이스 조합 |
| `server/apis/question.py` | `examine_question`, `get_document`, `get_random_question` | 답안 평가와 문제 조회 |
| `server/apis/profile.py` | `get_profile`, `set_profile`, `export_data`, `import_data` | 설정과 백업 |
| `server/apis/bank.py` | `get_categories`, `get_banks`, `import_bank_to_note` | 문제은행 API |
| `server/utils/file_handler.py` | `upload_file` | 파일 등록·임시 저장·문제 생성 오케스트레이션 |
| `server/loaders/__init__.py` | `split_doc` | 확장자에 따른 loader 선택 |
| `server/loaders/markdown.py` | Markdown split 함수 | Markdown을 Document로 변환 |
| `server/llm_services/langchain_chain.py` | `Chain`, `agenerate_questions`, `aexamine_answer` | 생성·평가 LangChain 실행 |
| `server/llm_services/langchain_llm.py` | `LLM` | 현재 모델에 맞는 LangChain adapter 생성 |
| `server/llm_services/pure_llm.py` | `check_llm_api_state` | raw HTTP LLM 연결 검사 |
| `server/db_services/MySQLHandler.py` | `execute_query`, `insert_table_data`, `update_table_data`, `delete_table_data` | 공통 MySQL 작업 |
| `server/utils/ebbinghaus.py` | `handle_ebbinghaus_memory` | 점수 → 복습 간격 변환 |

### 3.2 데이터 서비스

`server/db_services/note.py`, `file.py`, `document.py`, `question.py`, `profile.py`는 SQL을 기능별로 분리한다. API 계층은 이 서비스 함수를 호출하고 직접 SQL을 작성하지 않는 구조다.

### 3.3 Next.js 핵심 모듈

| 모듈 | 주요 심볼 | 책임 |
|---|---|---|
| `next/app/layout.tsx` | `RootLayout` | 전역 폰트, 테마, 패널, toaster, 프로필 초기화 |
| `next/components/form/upload-form.tsx` | `UploadForm` | 문제 유형·노트명·Markdown 파일 입력 |
| `next/app/api/note/create/route.ts` | `POST` | 노트 생성 및 비동기 문제 생성 시작 |
| `next/app/api/file/upload/route.ts` | `POST` | 기존 노트 파일 업로드 |
| `next/langchain/chain/index.ts` | `Chain` | Document별 LLM 문제 생성 및 상태 갱신 |
| `next/lib/db-handler/index.ts` | `prismadb`, handlers | Prisma와 note/file/document/profile 저장소 export |
| `next/components/layout/sidebar/menu-list.tsx` | `MenuList` | 메뉴 링크, 접기, 활성 상태, disabled 상태 |
| `next/app/note/[id]/page.tsx` | `NotePage` | 문제 표와 QA 화면 전환 |

### 3.4 클래스 간 책임 문제

Python `Chain`과 Next.js `Chain`은 같은 이름이지만 별도 구현이다. 또한 Python 서버와 Next.js API Route가 각각 파일 업로드·문제 생성·LLM 상태 확인을 구현한다. 장기적으로는 하나의 도메인 서비스 계약을 만들고, UI는 그 계약만 소비하도록 하는 편이 유지보수에 유리하다.

## 4) 흐름도

### 4.1 전체 실행 구조

```mermaid
flowchart LR
  U[사용자 브라우저] --> V[Vue app :51818]
  U --> N[Next.js app/API]
  V --> P[FastAPI :51717]
  N --> ND[Next API Routes]
  P --> DB[(MySQL :52020)]
  ND --> PR[Prisma Client]
  PR --> DB
  P --> L[OpenAI/Azure/Anthropic]
  ND --> L
```

현재 Docker Compose는 `app`, `server`, `database`를 직접 실행한다. 저장소에는 Next.js 전환 코드가 있지만 Compose의 기본 진입점은 Vue 앱이며, README도 Next.js 전환 중이라고 설명한다.

### 4.2 Python 업로드·문제 생성 호출 관계

```mermaid
sequenceDiagram
  participant UI as Vue UI
  participant API as FastAPI main.py
  participant Note as apis.note
  participant File as utils.file_handler
  participant Loader as loaders
  participant Chain as llm_services.Chain
  participant DB as db_services/MySQL
  participant LLM as LLM Provider

  UI->>API: POST /note multipart
  API->>Note: add_note(...)
  Note->>DB: note 생성
  Note->>File: upload_file(files)
  File->>DB: file 등록
  File->>Loader: split_doc(filename)
  Loader-->>File: Document[]
  File->>Chain: agenerate_questions(Document[])
  Chain->>DB: document 저장
  loop Document별
	Chain->>LLM: prompt + context
	LLM-->>Chain: 질문 문자열
	Chain->>DB: question 저장
  end
  File->>DB: 업로드 완료·문제 수 갱신
  API-->>UI: 응답
```

### 4.3 답안 평가 호출 관계

```mermaid
sequenceDiagram
  participant UI as QA 화면
  participant API as FastAPI
  participant Chain as Chain.aexamine_answer
  participant LLM as LLM Provider
  participant DB as t_question

  UI->>API: POST /question/examine
  API->>Chain: question/context/answer
  Chain->>LLM: 평가 prompt
  loop streaming tokens
	LLM-->>Chain: token
	Chain-->>UI: SSE token
  end
  Chain->>Chain: 점수 파싱·복습일 계산
  Chain->>DB: 답안·점수·push_date 갱신
```

### 4.4 Next.js 업로드 흐름

`UploadForm`은 `/api/note/create` 또는 `/api/file/upload`에 FormData를 보낸다. API Route는 프로필을 읽고 LLM 연결을 확인한 후 임시 파일을 읽어 Markdown을 분할한다. 이후 handler로 파일을 생성하고 `Chain.generateQuestions`를 호출한다.

주의할 점은 두 Route가 `documentsObj` 전체를 각 파일에 대해 반복하는 중첩 루프를 가진다는 것이다. 파일이 여러 개이면 파일 A의 문서가 파일 B ID에도 생성될 수 있어 데이터 중복·잘못된 연결 가능성이 있다.

## 5) 사용자 인터페이스

### 5.1 Vue 애플리케이션

라우팅은 `app/src/router/index.ts`에 정의되어 있다.

- `/welcome`: 최초 진입 안내
- `/dashboard`: 현재 기본 메뉴에서는 비표시
- `/notes`: 노트 목록
- `/random`: 랜덤 문제
- `/question-bank`: 문제은행
- `/addNote`: 노트와 파일 추가
- `/profile`: 프로필·LLM 설정
- `/note/:id`: 특정 노트의 문제 풀이

`app/src/layouts/SideBar.vue`는 노트 목록, 노트 추가, 랜덤, 문제은행, GitHub 링크를 표시한다. 화면 폭에 따라 rail 모드로 접히며 Pinia `note` store에서 노트와 업로드 상태를 읽는다.

주요 사용자 흐름은 `노트 추가 → Markdown 업로드 → 문제 유형 선택 → 문제 생성 대기 → 노트 화면 → 문제 선택 → 답안 제출 → 평가/복습`이다.

### 5.2 Next.js 애플리케이션

App Router 기반 주요 경로는 다음과 같다.

- `/`: 홈
- `/manage-notes`: 노트 관리
- `/add-new`: 신규 노트 생성
- `/profile`: 모델·프로필 설정
- `/random-pick`: 랜덤 문제
- `/note/[id]`: 노트별 문제 화면

`components/layout/sidebar/menu-list.tsx`가 메뉴를 렌더링하고, `hooks/useMenu.ts`가 메뉴 목록과 disabled 상태를 제공한다. `ResizePanel`과 테마 provider로 데스크톱 레이아웃과 다크 모드를 지원한다.

`next/app/note/[id]/page.tsx`는 현재 실제 API 데이터보다 고정된 `note`·`questions` 샘플을 사용한다. 행을 누르면 QuestionTable에서 QABlock으로 전환되고 뒤로 가면 다시 표로 돌아간다. 따라서 Next UI는 화면 골격은 있으나 노트·문제 조회 및 답안 제출의 실서비스 연결이 아직 완성되지 않은 상태로 평가된다.

`UploadForm`은 Zod와 React Hook Form으로 입력을 검증하며 `short`, `choice`, `blank` 탭과 `.md` 파일만 허용한다. 오류 응답을 toast로 표시하지만 `res.text()`를 await하지 않고 전달하는 코드가 있어 실제 메시지가 표시되지 않을 수 있다.

### 5.3 접근성·국제화 관찰

Vue에는 i18n 키와 중국어·영어 문서가 존재한다. Next.js 화면에는 영어 문자열이 직접 작성된 컴포넌트가 많아 두 앱의 국제화 수준이 다르다. 접힌 메뉴는 tooltip과 `sr-only` 텍스트를 제공하지만, 업로드 진행·SSE 오류·LLM 실패 상태에 대한 일관된 사용자 메시지가 부족하다.

## 6) 문제점 또는 개선점 분석

### 6.1 우선순위 높음: 보안

1. **파일명 기반 경로 조작**: `server/utils/file_handler.py`가 원본 파일명을 그대로 `./temp/{filename}`에 사용한다. `basename` 정규화, UUID 파일명, 허용 확장자·MIME 검증, 크기 제한이 필요하다.
2. **credential 평문 보관**: `t_profile`과 Excel export에 API key가 포함된다. 암호화 저장, export 시 비밀값 마스킹, 접근 인증·권한 분리가 필요하다.
3. **기본 root/root DB 계정**: Docker 설정의 고정 자격 증명을 운영 기본값으로 사용하지 말고 Secret 또는 환경변수로 주입해야 한다.
4. **인증·인가 부재**: 라우트에 사용자 식별자와 권한 검사가 없다. MCP 도입 시에도 도구 호출 주체·노트 소유자·허용 범위를 검증해야 한다.
5. **임시 파일 공유**: 고정 `data.xlsx`, `./temp` 경로는 동시 요청 간 충돌과 정보 노출을 유발할 수 있다. 요청별 임시 디렉터리와 자동 정리를 사용해야 한다.

### 6.2 예외 처리·데이터 일관성

1. Python 코드에서 문자열을 `raise`하는 구문이 있다. `raise Exception(...)` 또는 도메인 예외로 교체해야 한다.
2. `file_handler.upload_file`의 `finally`에서 예외 전에 할당되지 않은 `question_count`를 사용할 수 있다. 기본값을 초기화하고 실패 상태를 명확히 저장해야 한다.
3. 노트를 먼저 만든 뒤 업로드가 실패하면 빈 노트가 남는다. DB transaction 또는 보상 삭제 정책이 필요하다.
4. `MySQLHandler.execute_query`는 조회 경로에서 연결을 닫지 않아 connection/cursor leak 가능성이 있다. context manager와 connection pool을 사용해야 한다.
5. 백업 import는 여러 테이블을 순차 삭제·삽입하지만 전체 transaction/rollback이 없다. FK 순서와 원자성 보장이 필요하다.
6. 존재하지 않는 question/document/note ID에 대한 검사가 부족해 500 오류가 사용자 오류로 노출될 수 있다. 404/400 도메인 응답으로 변환해야 한다.
7. LLM 점수는 0~10 범위와 출력 형식을 검증하고, 범위 밖 값에는 안전한 fallback을 적용해야 한다.

### 6.3 Next.js 전환 문제

1. Vue 앱이 Docker Compose의 기본 app 서비스인 반면 Next.js는 별도 배포 경로가 문서화되지 않았다. 단일 기준 클라이언트와 전환 완료 조건을 정해야 한다.
2. Next 노트 화면은 샘플 데이터이며 실제 DB 조회가 연결되지 않았다.
3. `next/app/api/note/create/route.ts`와 `file/upload/route.ts`의 중첩 반복으로 다중 파일 문서가 다른 파일에 중복 저장될 가능성이 있다.
4. `chain.generateQuestions(documents)`를 await하지 않아 요청 종료·예외 추적·업로드 완료 상태가 불안정하다. 작업 큐 또는 명시적인 비동기 job 상태가 필요하다.
5. `next/langchain/chain/__test__/chain.test.ts`의 `Chain` 생성자 인자 순서·타입이 현재 구현과 맞지 않아 테스트가 계약 변화를 따라가지 못한다.
6. Python과 TypeScript에 유사한 LLM·파일·복습 로직이 중복되어 한쪽 수정이 다른 쪽에 반영되지 않을 수 있다.

### 6.4 데이터 모델·성능

1. `is_uploading`, `is_pushed_today`, `is_answered_today`가 문자열 flag다. Boolean 또는 상태 enum으로 정규화하고 인덱스를 추가하는 편이 명확하다.
2. 주요 FK와 `push_date`, `note_id`, `file_id` 조회에 맞는 인덱스가 명시되어 있지 않다.
3. `t_question.last_answer`에 답안과 평가 원문을 구분자(`|||`)로 저장한다. 별도 `answer_attempt` 테이블을 만들면 이력·통계·재평가가 가능하다.
4. 하나의 프로필만 있다는 가정이 코드 곳곳에 있다. 다중 사용자 목표라면 모든 도메인 테이블에 owner/user 관계가 필요하다.
5. LLM 생성은 요청 처리와 결합되어 timeout·재시도·동시성 제어가 어렵다. queue/worker/job 테이블과 idempotency key를 도입하는 것이 적합하다.

### 6.5 테스트·관측성

- 테스트는 Next LangChain 일부에 집중되어 있고 FastAPI route, DB 서비스, 파일 보안, 복습 알고리즘의 자동 테스트가 부족하다.
- `print`와 `console.log` 중심이며 request ID, note/file/question ID, LLM latency, token usage, 실패 원인이 구조화되어 있지 않다.
- LLM provider별 contract test와 실제 provider를 대체하는 mock adapter가 필요하다.
- 업로드 실패, 빈 문서, 잘못된 점수, 다중 파일, DB 재시작, 중복 파일을 회귀 테스트해야 한다.

### 6.6 MCP 추가 전략

MCP는 LLM이 애플리케이션의 학습 데이터와 작업을 표준 방식으로 사용할 수 있게 하는 별도 경계로 두는 것이 좋다. 기존 Chain 내부에서 임의로 DB를 직접 호출하기보다 `MCP adapter/service`를 추가하고 도메인 서비스만 호출하게 한다.

권장 서버 구성:

- `examor-learning-mcp`: MCP transport와 tool/resource 등록
- `NoteReadService`, `QuestionService`, `ReviewService`: 기존 DB 서비스와 MCP 사이의 도메인 경계
- 인증·owner scope·rate limit·감사 로그 미들웨어

권장 resources:

- `examor://notes/{noteId}`: 노트 메타데이터와 파일 목록
- `examor://notes/{noteId}/documents/{documentId}`: 원문 조각
- `examor://questions/{questionId}`: 문제와 현재 복습 상태
- `examor://review/today`: 오늘 복습 대상 요약

권장 tools:

- `list_notes`: 사용자가 접근 가능한 노트 목록
- `search_documents`: 노트 범위 내 원문 검색
- `get_review_questions`: 오늘 복습 대상 조회
- `generate_questions`: 승인된 note/file 범위에서 문제 생성 job 시작
- `examine_answer`: 답안을 평가하고 결과 job/event 반환
- `record_review_result`: 점수와 복습일 갱신
- `import_question_bank`: 검증된 문제은행만 가져오기

MCP tool은 DB의 임의 SQL을 노출하면 안 된다. 입력 schema에 note ID, question type, 문서 범위, 최대 결과 수를 명시하고, 모든 호출은 사용자/테넌트 scope를 서버 측에서 주입해야 한다. 생성·삭제·답안 저장처럼 상태를 바꾸는 tool은 확인 단계, idempotency key, 감사 로그를 사용한다.

권장 단계:

1. 읽기 전용 resources와 `list_notes`·`search_documents`부터 추가한다.
2. MCP 서버를 Python FastAPI 프로세스와 분리하거나 내부 service로 두되, 도메인 서비스는 공유한다.
3. 생성·평가 tool은 즉시 결과 대신 job ID와 진행 event를 반환한다.
4. 기존 Vue/Next UI와 MCP client가 같은 REST/domain API를 사용하도록 계약을 통합한다.
5. 인증, tool별 권한, 입력 검증, prompt injection 방어, 원문 노출 범위를 점검한다.

## 7) 기타

### 7.1 실행·배포 구조

```text
Docker Compose
├── app       Vue 개발 서버, host 51818
├── server    FastAPI/Uvicorn, host 51717
└── database  MySQL 8, host 52020
```

`README.md`는 `docker compose up` 후 `http://localhost:51818` 접속을 안내한다. `server/wait-for-it.sh`는 DB 준비를 기다리는 보조 스크립트다. 운영 배포를 위해서는 개발 서버 대신 production build, reverse proxy, TLS, secret 관리, health check, migration 실행을 명시해야 한다.

### 7.2 문서·콘텐츠 자산

- `docs/best-practices`: 좋은 Markdown 노트 작성 가이드
- `docs/question-bank`: 문제은행 기여·학습 문서
- `docs/ROADMAP.md`: Dashboard, PWA, 추가 문서 형식, llama, custom prompt, Ebbinghaus 최적화가 미완료
- `README.md`: 제품 목적, 기능, 실행 방법, 역할·문제 유형 설명

콘텐츠 파일과 실행 코드가 같은 저장소에 있으므로 문제은행 버전, schema validation, 중복 ID 검사를 CI에 추가하는 것이 좋다.

### 7.3 권장 재구성 목표

```text
apps/
  web/                 단일 Next.js UI
services/
  api/                 REST/SSE API
  worker/              문서 처리·LLM job worker
  mcp/                 MCP resources/tools
packages/
  domain/              Note/File/Document/Question/Review 계약
  llm/                 provider adapter와 prompt 계약
  schemas/             API/MCP/DB 입력 schema
  observability/       logging, metrics, tracing
infra/
  mysql/ migrations/
```

핵심은 UI 세대 통합보다 먼저 도메인 계약을 분리하는 것이다. `Note`, `File`, `Document`, `Question`, `ReviewAttempt`, `GenerationJob`을 명시하면 REST, SSE, MCP, worker가 같은 상태 모델을 공유할 수 있다.

### 7.4 최종 평가

examor는 학습 노트 → LLM 문제 생성 → 답안 평가 → 간격 반복이라는 제품 핵심 루프가 명확하고, 문제은행·역할·문제 유형·다중 LLM을 확장하려는 기반이 있다. 반면 Vue에서 Next.js로 전환하는 중간 상태, Python과 TypeScript의 로직 중복, 동기 요청에 결합된 LLM 작업, 인증·비밀정보·파일 처리 취약점이 재구축 시 우선 해결해야 할 문제다.

MCP 확장은 기존 LLM Chain을 직접 노출하는 방식보다, 안전한 도메인 서비스와 비동기 job 경계를 먼저 확립한 뒤 읽기 전용 resource에서 쓰기 tool로 단계적으로 확장하는 방식이 가장 적합하다.
