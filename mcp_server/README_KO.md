# 로컬 MCP 서버

Examor 백엔드의 읽기 전용 통계와 복습 문제를 MCP stdio 도구로 제공합니다. 별도 Python 3.10 이상 환경에서 실행하며 백엔드의 Python 의존성과 공유하지 않습니다. 원격 호스팅과 다중 사용자 접근은 지원하지 않습니다.

## 설치

프로젝트 루트에서:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r mcp_server\requirements.txt
```

## 백엔드 설정

서버와 MCP 프로세스에 같은 `EXAMOR_MCP_TOKEN`을 설정해야 합니다. 토큰은 예측하기 어려운 무작위 문자열을 사용하고 소스 코드, Git, 로그 또는 공유되는 클라이언트 설정 파일에 저장하지 마세요. 환경변수도 호스트 접근 권한에 따라 노출될 수 있습니다. 토큰이 없으면 백엔드 MCP API는 비활성화됩니다.

Compose를 사용하는 경우 환경변수 `EXAMOR_MCP_TOKEN`을 설정한 상태로 새 서버 구성을 적용해야 합니다. 현재 실행 중인 컨테이너에는 변경이 자동으로 적용되지 않습니다. 기존 DB가 있다면 먼저 [백업과 복원 절차](../database/PERSISTENCE_KO.md)를 확인하고 DB 볼륨을 임의로 재생성하지 마세요.

## MCP 클라이언트 설정

MCP 호스트의 stdio 서버 설정에서 실행 파일을 프로젝트의 `.venv/Scripts/python.exe`(Windows) 또는 `.venv/bin/python`으로, 인수를 프로젝트의 `mcp_server/main.py` 절대 경로로 지정합니다. 해당 프로세스에 `EXAMOR_MCP_TOKEN`을 안전하게 전달합니다. 기본 백엔드 주소는 `http://127.0.0.1:51717`이며 필요하면 `EXAMOR_API_URL`에 다른 로컬 HTTP origin을 설정합니다. 토큰 유출 방지를 위해 외부 주소와 리디렉션은 허용하지 않습니다.

도구는 `get_learning_stats(note_id)`와 `get_due_questions(note_id, limit=10)`입니다. 노트 ID는 양의 정수, limit은 1~50입니다. 결과의 `as_of`는 백엔드 서버의 로컬 날짜를 사용합니다. 문제 내용은 사용자 자료이므로 MCP 호스트에 전달될 수 있습니다.

## 테스트

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s mcp_server -p "test_*.py" -v
```

테스트는 합성 로컬 HTTP 서버와 실제 stdio MCP 클라이언트를 사용하며 기존 DB에 접근하지 않습니다.

## 격리 종단 간 테스트

`test_e2e.py`는 기본 테스트에서 건너뜁니다. 실행하려면 기존 서비스와 분리된 신규 MySQL 및 현재 소스의 FastAPI를 준비하고, FastAPI만 `127.0.0.1:51719`에 게시해야 합니다. **기존 DB 또는 기존 서버를 대상으로 실행하지 마세요.** 테스트 환경의 서버 토큰은 `isolated-test-token`으로 설정하며, 이 값은 테스트 전용입니다.

신규 테스트 DB에는 노트 ID 1과 빈 노트 ID 2를 만들고, 노트 1에 파일과 문서를 연결합니다. 해당 문서의 문제 ID 1~4는 각각 오늘, 미학습(`NULL`), 이틀 전, 이틀 전의 복습일을 갖도록 합성 데이터로 준비합니다. 서버와 테스트 DB의 날짜 기준은 일치해야 합니다. 이 조건으로 별도 FastAPI와 임시 MySQL에 대한 종단 간 테스트가 통과했으며 `t_question`의 모든 열이 조회 전후 동일했습니다. 실제 AI 호스트 연동은 아직 검증하지 않았습니다.

격리 환경이 준비된 경우에만 다음 명령으로 테스트합니다. 환경변수는 테스트를 마친 뒤 지우고, 별도로 생성한 테스트 컨테이너·볼륨·네트워크만 정리하세요. 실행 전후 문제 상태가 변하지 않았는지도 DB에서 비교해야 합니다.

```powershell
$env:EXAMOR_MCP_E2E = '1'
$env:EXAMOR_MCP_E2E_URL = 'http://127.0.0.1:51719'
$env:EXAMOR_MCP_E2E_TOKEN = 'isolated-test-token'
.\.venv\Scripts\python.exe -m unittest discover -s mcp_server -p "test_e2e.py" -v
Remove-Item Env:EXAMOR_MCP_E2E, Env:EXAMOR_MCP_E2E_URL, Env:EXAMOR_MCP_E2E_TOKEN
```
