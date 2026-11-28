# MySQL 데이터 보존과 이전

기본 `docker-compose.yaml`은 기존 익명 MySQL 볼륨을 계속 사용합니다. `docker-compose.persistent.yaml`은 **새 named volume을 선택적으로 사용하는 구성**이며, 기존 데이터를 자동으로 이전하지 않습니다. 이 설정을 추가하여 DB 컨테이너를 재생성하기 전에 아래 절차를 따르세요. 진행 중인 업로드나 평가가 없어야 합니다.

백업에는 노트, 답안, API 키가 포함될 수 있습니다. 백업 파일과 볼륨을 안전하게 보관하고 Git에 추가하거나 공유하지 마세요. `docker compose down -v`, `docker volume prune`, 익명 볼륨 삭제를 실행하지 마세요. 기존 볼륨은 성공적인 복원과 검증 후에도 보존하세요.

## 백업 (PowerShell)

프로젝트 루트에서 현재 쓰기를 중단하고 DB 컨테이너와 볼륨 이름을 기록합니다. 다른 클라이언트가 DB에 쓰지 않는지도 확인하세요.

```powershell
docker compose stop app server
docker inspect examor-database-1 --format '{{range .Mounts}}{{if eq .Destination "/var/lib/mysql"}}{{.Name}}{{end}}{{end}}'
New-Item -ItemType Directory -Force .vs/backups | Out-Null
docker exec examor-database-1 mysqldump -uroot -proot --single-transaction --routines --events --triggers --result-file=/tmp/examor-backup.sql db
```

각 명령의 성공 여부를 확인하세요. 특히 dump가 실패하면 이후 단계를 실행하지 마세요. 다음 명령으로 파일을 복사하고 컨테이너 안의 임시 백업을 삭제합니다. 백업 파일은 로컬 관리자만 접근할 수 있도록 권한을 제한하세요.

```powershell
docker cp examor-database-1:/tmp/examor-backup.sql .vs/backups/examor-backup.sql
docker exec examor-database-1 rm /tmp/examor-backup.sql
Get-Item .vs/backups/examor-backup.sql | Select-Object Name, Length
```

백업은 복원 시험을 거쳐야 유효하다고 판단할 수 있습니다. 실제 이전 전에 **별도의 임시 MySQL 인스턴스**에 복원하여 테이블 수와 각 테이블의 행 수를 원본과 비교하세요. 키나 문서 내용을 출력하지 마세요. 실패하면 기존 구성으로 `docker compose start server app`을 실행하고 이전을 중단하세요.

## 새 named volume으로 전환

이 단계는 기존 DB 컨테이너를 재생성합니다. **기존 익명 볼륨은 자동으로 새 볼륨에 연결되지 않습니다.** 위의 볼륨 이름과 검증된 백업을 반드시 보관하세요. 동일한 Compose 프로젝트에 `examor_mysql_data` 볼륨이 이미 존재하면 먼저 내용과 소유자를 확인하세요. 아래 복원은 대상의 기존 `db` 데이터를 덮어쓰므로, 비어 있는 새 볼륨임을 확인하지 못하면 진행하지 마세요.

1. DB만 새 구성으로 시작합니다. `app`, `server`는 중지 상태로 둡니다.

   ```powershell
   docker compose -f docker-compose.yaml -f docker-compose.persistent.yaml up -d --no-deps database
   docker compose -f docker-compose.yaml -f docker-compose.persistent.yaml logs database
   ```

2. MySQL 초기화와 준비가 끝난 후 백업을 DB 컨테이너로 복사하고 복원합니다. **이 명령은 대상 `db`의 기존 데이터를 덮어씁니다.**

   ```powershell
   docker cp .vs/backups/examor-backup.sql examor-database-1:/tmp/examor-backup.sql
   docker exec examor-database-1 sh -c 'mysql -uroot -proot db < /tmp/examor-backup.sql'
   ```

   복원이 실패하면 서버를 시작하지 마세요. 원본 익명 볼륨과 백업은 그대로 보존하고 원인을 해결하세요.

3. 각 테이블 행 수 및 필요한 데이터가 원본과 일치하는지 확인하고 임시 파일을 삭제합니다. 이후 아래 명령으로 서버와 프런트를 시작합니다.

   ```powershell
   docker exec examor-database-1 rm /tmp/examor-backup.sql
   docker compose -f docker-compose.yaml -f docker-compose.persistent.yaml up -d --no-deps server app
   ```

4. 이제부터 시작·중지·재생성 시 **항상 두 파일을 함께 지정**하세요. 기본 Compose만 실행하면 named volume이 아닌 새 익명 볼륨을 사용할 수 있습니다. 컨테이너 재생성 후에도 데이터가 유지되는지 확인하세요. `down -v`는 named volume도 삭제할 수 있습니다.

원복이 필요하면 두 파일을 적용해 실행 중인 컨테이너를 중지한 뒤, 기록한 원본 익명 볼륨을 `/var/lib/mysql`에 명시적으로 연결하는 별도의 Compose 설정을 사용해야 합니다. 기본 Compose만 재실행해도 원본 익명 볼륨이 자동으로 재연결되지는 않습니다. 복구 전 백업과 두 볼륨을 삭제하지 마세요.

## 스키마 마이그레이션

서버 시작 시 `examor_schema_migrations`에 적용된 버전을 확인합니다. 이미 프로필 컬럼이 있는 기존 DB에서도 버전 1은 재실행 가능하며 성공 후 이력에 기록됩니다. MySQL DDL은 자동 커밋되므로 실패 시 전체 변경이 롤백된다고 가정하지 마세요. 오류를 조사한 뒤 동일한 버전을 다시 실행할 수 있습니다. 모르는 버전이나 이름 불일치가 있으면 서버는 시작하지 않습니다. 새 마이그레이션은 버전을 추가하고 부분 적용 후 재실행 가능하도록 작성해야 합니다.
