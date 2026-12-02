# 그린 컴퓨터 백엔드 Ubuntu 직접 배포 가이드

Ubuntu에 **Python 3.13 + Poetry + MySQL + Redis를 직접 설치**하고, FastAPI 서버를 **systemd 서비스**로 실행하는 방법입니다. 모든 명령은 Ubuntu의 Bash 터미널에서 실행합니다.

- 처음 배포: **2절 → 3절 → 필요하면 4절** 순서로 진행합니다.
- 이미 배포된 서버에서 `git pull` 후 재시작: **5절**을 사용합니다.
- 코드 변경 없이 재시작하거나 로그 확인: **6절**을 사용합니다.

## 1. 배포 기준

| 항목 | 이 문서의 기준 |
|---|---|
| OS | Ubuntu 24.04 LTS |
| 배포 계정 | sudo 권한이 있는 일반 계정. 설치·Git·Poetry 작업을 같은 계정으로 수행 |
| 저장소 | `https://github.com/codedrop25/green-communuty-backend.git` |
| 배포 브랜치 | `main` |
| 코드 경로 | `/srv/green/community-backend` |
| Python / 의존성 | Python 3.13.x / Poetry 2.4.1 / 프로젝트 `.venv` |
| DB / 캐시 | 같은 서버의 MySQL 8.0 / Redis 7, 앱 전용 DB 사용 |
| 서비스 이름 | `community-backend.service` |
| 앱 주소 | `127.0.0.1:8000` |
| 운영 접속 | 같은 서버의 프런트엔드 또는 Nginx HTTPS 프록시 |

**기존 서버는 실제 경로·브랜치·서비스 이름·DB 접속 정보로 바꿔서 실행합니다.** MySQL이나 Redis가 이미 설치되어 있거나 외부 서비스를 사용한다면 신규 설치 및 계정 생성 단계를 건너뜁니다.

## 2. 최초 배포: 설치와 환경 설정

### 2-1. 기본 패키지와 Poetry 설치

sudo 가능한 일반 계정으로 SSH 접속한 뒤 실행합니다. `git`과 `poetry` 명령에는 `sudo`를 붙이지 않습니다.

```bash
sudo apt update
sudo apt install -y git curl ca-certificates openssl nano build-essential \
  python3 python3-venv pipx

pipx install 'poetry==2.4.1'
pipx ensurepath
export PATH="$HOME/.local/bin:$PATH"
poetry --version
```

이미 Poetry가 있다면 먼저 `poetry --version`을 확인합니다. 위 명령은 새 설치 기준입니다. [Poetry의 pipx 설치 안내](https://python-poetry.org/docs/#installing-with-pipx)

### 2-2. Python 3.13과 프로젝트 의존성 설치

프로젝트의 Python 범위는 `>=3.13,<3.14`입니다. Ubuntu의 시스템 Python을 교체하지 않고, 배포 계정에 Python 3.13을 설치합니다. 아래 `poetry python install`은 Poetry 2.4.1에서 제공하는 Python 관리 명령입니다. [Poetry Python 설치 문서](https://python-poetry.org/docs/cli/#python-install)

```bash
poetry python install 3.13
poetry python list --managed

sudo install -d -o "$(id -un)" -g "$(id -gn)" /srv/green
git clone --branch main https://github.com/codedrop25/green-communuty-backend.git /srv/green/community-backend
cd /srv/green/community-backend

# 저장소의 poetry.toml에 virtualenvs.in-project = true가 설정되어 있음
poetry env use 3.13
poetry install --only main --no-root
poetry run python --version
poetry env info --path
```

Python은 `3.13.x`, 가상환경 경로는 `/srv/green/community-backend/.venv`여야 합니다. 이미 Python 3.13이 설치되어 있다면 설치 명령을 생략하고 `poetry env use /실제/python3.13/실행파일/경로`로 지정할 수 있습니다. 비공개 저장소는 서버 계정의 GitHub 인증 또는 배포 키가 필요합니다.

### 2-3. MySQL 설치 및 앱 DB 생성

새 서버에서만 실행합니다. Ubuntu 24.04의 MySQL 패키지를 사용합니다. [Ubuntu MySQL 설치 안내](https://ubuntu.com/server/docs/how-to/databases/install-mysql/)

```bash
sudo apt install -y mysql-server mysql-client
sudo systemctl enable --now mysql
mysql --version
sudo nano /etc/mysql/mysql.conf.d/green.cnf
```

`green.cnf` 내용:

```ini
[mysqld]
bind-address = 127.0.0.1
character-set-server = utf8mb4
collation-server = utf8mb4_0900_ai_ci
default-time-zone = '+00:00'
```

```bash
sudo systemctl restart mysql
sudo systemctl status mysql --no-pager

# 생성한 값은 아래 SQL과 앱 .env의 MYSQL_PASSWORD에 동일하게 입력
openssl rand -hex 32

# 새 Ubuntu 설치의 root 소켓 인증을 사용. SQL을 대화형으로 입력
sudo env MYSQL_HISTFILE=/dev/null mysql
```

MySQL 프롬프트에서 `REPLACE_WITH_MYSQL_PASSWORD`를 위에서 생성한 값으로 바꿔 입력합니다. 기존 DB나 사용자가 있는 서버에서는 이 생성 절차를 다시 실행하지 않습니다.

```sql
CREATE DATABASE community CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'app'@'127.0.0.1' IDENTIFIED BY 'REPLACE_WITH_MYSQL_PASSWORD';
GRANT ALL PRIVILEGES ON community.* TO 'app'@'127.0.0.1';
EXIT;
```

앱 계정의 TCP 연결을 확인합니다. 비밀번호는 프롬프트에 입력합니다.

```bash
mysql -h 127.0.0.1 -P 3306 -u app -p community -e 'SELECT 1; SELECT @@session.time_zone;'
```

### 2-4. Redis 연결 설정

이미 비밀번호 없이 실행 중인 Redis가 있다면 설치·비밀번호 설정을 건너뛰고 아래 명령으로 연결을 확인합니다.

```bash
redis-cli -h 127.0.0.1 -p 6379 ping
```

`PONG`이면 앱 `.env`에서 `REDIS_PASSWORD` 줄을 삭제하거나 `REDIS_PASSWORD=`로 비워둡니다. 빈 문자열이나 공백만 있는 값도 인증 없이 접속합니다. 비밀번호가 설정된 Redis라면 실제 비밀번호를 입력합니다.

아래 설치 및 비밀번호 설정은 **인증을 사용하는 Redis를 새로 설치할 때만** 실행합니다. 기존 Redis를 공유한다면 기존 인증·저장 정책을 유지합니다.

```bash
sudo apt install -y redis-server redis-tools
redis-server --version

# 생성한 값은 redis.conf와 앱 .env의 REDIS_PASSWORD에 동일하게 입력
openssl rand -hex 32
sudo nano /etc/redis/redis.conf
```

아래 항목을 찾아 기존 값을 수정합니다. 같은 설정을 중복으로 추가하지 않습니다.

```conf
bind 127.0.0.1
protected-mode yes
port 6379
requirepass REPLACE_WITH_REDIS_PASSWORD
appendonly yes
appendfsync everysec
```

`requirepass`에는 생성한 Redis 비밀번호를 넣습니다. 현재 앱은 사용자명 없이 비밀번호로 접속하므로 해당 인증 방식에 맞춥니다. [Redis 인증 설정 문서](https://redis.io/docs/latest/operate/oss_and_stack/management/security/)

```bash
sudo systemctl enable --now redis-server
sudo systemctl restart redis-server
sudo systemctl status redis-server --no-pager
redis-cli -h 127.0.0.1 -p 6379 --askpass ping
```

비밀번호 입력 후 `PONG`이 나오면 정상입니다. MySQL 3306, Redis 6379, 앱 8000은 서버 내부에서 사용합니다.

### 2-5. 앱 운영 환경 변수 작성

```bash
cd /srv/green/community-backend
if [ ! -f .env ]; then
    (umask 077; cp .env.example .env)
fi
chmod 600 .env

# JWT 서명용 SECRET_KEY 생성
openssl rand -hex 32
nano .env
```

`.env.example`의 나머지 설정은 유지하고 아래 값을 수정합니다. 아래 예시는 비밀번호 없는 Redis 기준입니다. MySQL 비밀번호와 `REPLACE_...`, 예시 프런트엔드 도메인을 실제 값으로 교체합니다. Redis 인증을 사용한다면 `REDIS_PASSWORD`에도 해당 비밀번호를 입력합니다.

```dotenv
ENVIRONMENT=production
SECRET_KEY=REPLACE_WITH_GENERATED_SECRET
DB_SYNCHRONIZE=false
DB_ECHO=false

MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_USER=app
MYSQL_DB=community
MYSQL_PASSWORD=REPLACE_WITH_MYSQL_PASSWORD

REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=

CORS_ORIGINS=https://www.example.com
COOKIE_SECURE=true
COOKIE_SAMESITE=lax
```

- 앱 설정은 작업 디렉터리의 `.env`를 읽습니다. systemd도 같은 디렉터리에서 실행하도록 설정합니다. `.env`를 셸의 `source`로 실행할 필요는 없습니다.
- OS 환경 변수가 `.env`보다 우선합니다. `.env`를 비웠는데도 인증을 시도하면 서비스의 `Environment=` 또는 `EnvironmentFile=`에 `REDIS_PASSWORD`가 별도로 설정되어 있는지 확인합니다. [Pydantic 환경 변수 우선순위](https://docs.pydantic.dev/latest/concepts/pydantic_settings/#field-value-priority)
- `MYSQL_ROOT_PASSWORD`는 앱 직접 실행에 사용하지 않습니다. MySQL 관리자 계정은 DB 자체에서 관리합니다.
- 브라우저가 서로 다른 사이트의 API를 직접 호출한다면 `COOKIE_SAMESITE=none`과 `COOKIE_SECURE=true`를 함께 사용합니다. `CORS_ORIGINS`에는 실제 프런트엔드 Origin을 쉼표로 구분해 설정합니다.
- 이미지 기능을 사용한다면 S3의 `S3_*` 설정도 채웁니다. R2는 `STORAGE_PROVIDER=r2`, `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`, `R2_PUBLIC_URL`, `R2_REGION=auto`가 필요합니다.

### 2-6. 최초 DB 마이그레이션

```bash
(
set -e
cd /srv/green/community-backend
poetry run alembic upgrade head
poetry run alembic current
)
```

실패하면 앱 기동 전에 오류를 해결합니다. 운영 스키마는 Alembic으로 변경하고 `DB_SYNCHRONIZE=false`를 유지합니다. 공개된 데모 계정을 생성하는 `scripts.seed`는 운영에서 실행하지 않습니다.

## 3. systemd 서비스 등록 및 실행

### 3-1. 서비스 파일 생성 — 최초 1회

아래는 새 서비스 등록 명령입니다. **Poetry를 설치하고 저장소를 받은 동일한 일반 계정**에서 실행합니다. `DEPLOY_USER`에는 현재 계정 이름이 자동으로 들어갑니다.

```bash
(
set -e
test "$(id -u)" -ne 0
cd /srv/green/community-backend
test -x .venv/bin/python
DEPLOY_USER="$(id -un)"
DEPLOY_GROUP="$(id -gn)"

sudo tee /etc/systemd/system/community-backend.service >/dev/null <<EOF
[Unit]
Description=Green Community FastAPI Backend
After=network-online.target mysql.service redis-server.service
Wants=network-online.target

[Service]
Type=simple
User=${DEPLOY_USER}
Group=${DEPLOY_GROUP}
WorkingDirectory=/srv/green/community-backend
Environment=PYTHONUNBUFFERED=1
ExecStart=/srv/green/community-backend/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=on-failure
RestartSec=5
TimeoutStopSec=60
UMask=0077
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
EOF

sudo systemd-analyze verify /etc/systemd/system/community-backend.service
sudo systemctl daemon-reload
sudo systemctl enable --now community-backend.service
)
```

systemd는 가상환경의 Python을 직접 실행하므로 로그인 셸의 Poetry PATH에 의존하지 않습니다. 앱 설정은 `WorkingDirectory` 아래 `.env`에서 읽습니다. Python을 설치한 배포 계정의 홈 디렉터리와 `.venv`는 서비스 실행에 계속 필요합니다.

현재 앱은 프로세스마다 좋아요 동기화 스케줄러를 시작하므로 `--workers 1`을 사용합니다. 운영에서는 `--reload`를 사용하지 않습니다. `Restart=on-failure`는 프로세스 실패 시 재시작하며, `enable`은 서버 재부팅 시 자동 시작을 등록합니다. [systemd 서비스 문서](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html)

### 3-2. 실행 확인

```bash
sudo systemctl status community-backend.service --no-pager
sudo journalctl -u community-backend.service -n 100 --no-pager
curl --fail --show-error --silent --max-time 10 \
  --retry 12 --retry-delay 2 --retry-connrefused \
  http://127.0.0.1:8000/health/ready
```

정상 응답:

```json
{"status":"ok","database":"ok","redis":"ok"}
```

`active (running)`은 프로세스 상태입니다. `/health/ready`까지 성공해야 MySQL·Redis 연결이 확인됩니다. 스토리지는 헬스체크 대상이 아니므로 이미지 기능은 별도로 확인합니다. `ENVIRONMENT=production`에서는 `/docs`, `/redoc`, `/openapi.json`이 비활성화됩니다.

## 4. 프런트엔드 연결 및 HTTPS

### 4-1. 같은 서버의 Next.js에서 호출하는 경우

프런트엔드의 서버 환경 변수에 다음 값을 설정하고 프런트엔드 배포 절차에 따라 반영합니다. 브라우저가 접속하는 프런트엔드 도메인은 HTTPS를 사용합니다.

```dotenv
BACKEND_API_URL=http://127.0.0.1:8000/api/v1
```

프런트엔드가 다른 서버에서 실행되면 `127.0.0.1`은 백엔드를 가리키지 않습니다. 그 경우 아래 API 도메인을 연결한 뒤 `https://실제-API-도메인/api/v1`을 사용합니다.

### 4-2. API 도메인이 필요한 경우: Nginx

`api.example.com`을 실제 도메인으로 바꾸고 DNS를 서버 IP에 연결합니다. 클라우드 보안 그룹과 서버 방화벽에서 80/443을 허용합니다. 아래는 이 서버의 Nginx가 직접 HTTPS를 처리하는 구성입니다.

```bash
sudo apt install -y nginx
sudo nano /etc/nginx/sites-available/green-backend
```

파일 내용:

```nginx
server {
    listen 80;
    server_name api.example.com;
    client_max_body_size 20m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

`proxy_pass`에 별도 URI를 붙이지 않아 `/api/v1/...` 경로를 그대로 전달합니다. [Nginx proxy_pass 문서](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass)

```bash
if [ ! -e /etc/nginx/sites-enabled/green-backend ]; then
    sudo ln -s /etc/nginx/sites-available/green-backend /etc/nginx/sites-enabled/green-backend
fi
sudo nginx -t && sudo systemctl enable --now nginx && sudo systemctl reload nginx
```

Certbot이 설치되지 않은 서버의 인증서 발급 명령입니다. 기존 Certbot이 있다면 기존 설치 방식으로 관리합니다. [Certbot Nginx 안내](https://certbot.eff.org/instructions?ws=nginx&os=snap)

```bash
sudo apt install -y snapd
sudo snap install --classic certbot
sudo /snap/bin/certbot --nginx -d api.example.com --redirect
sudo /snap/bin/certbot renew --dry-run
curl --fail --show-error --silent --max-time 10 https://api.example.com/health/ready
```

## 5. 이미 배포된 서버: git pull 후 재시작

### 5-1. 실행 경로·계정·변경 사항 확인

```bash
sudo systemctl show community-backend.service -p User -p WorkingDirectory -p ExecStart -p EnvironmentFiles
sudo systemctl status community-backend.service --no-pager

cd /srv/green/community-backend
export PATH="$HOME/.local/bin:$PATH"
poetry run python --version
poetry env info --path
git status --short
git branch --show-current
git fetch origin
git log --oneline HEAD..origin/main
git diff --stat HEAD origin/main
git diff HEAD origin/main -- .env.example pyproject.toml poetry.lock
```

Poetry는 서비스의 `User`와 같은 계정에서 실행하고, 가상환경은 `ExecStart`의 경로와 일치해야 합니다. 기존 서비스가 별도 `EnvironmentFile`이나 환경 변수를 사용한다면 마이그레이션에도 동일한 운영 설정을 적용합니다. 이 문서의 신규 서비스는 프로젝트 `.env`를 공통으로 사용합니다.

서버에서 직접 수정한 파일이 있으면 먼저 보존·정리합니다. 새 필수 환경 변수가 있다면 변경 내용을 확인해 `.env`에 반영하되 기존 파일을 `.env.example`로 덮어쓰지 않습니다. `main` 이외 브랜치를 운영 중이면 아래 `main`도 해당 이름으로 바꿉니다.

### 5-2. 서비스 중지 → 백업 → pull → 설치 → 마이그레이션 → 재시작

아래 괄호 전체를 실행합니다. **로컬 MySQL의 `community` DB와 root 소켓 인증을 사용하는 이 문서의 설치 구성** 기준입니다. 외부 DB나 다른 이름의 DB라면 백업 명령부터 실제 운영 DB에 맞게 바꿔야 합니다.

앱 중지부터 재기동까지 서비스가 잠시 중단됩니다. `set -e`로 각 단계가 실패하면 후속 실행을 중단합니다.

```bash
(
set -e
cd /srv/green/community-backend
export PATH="$HOME/.local/bin:$PATH"
SERVICE=community-backend.service

# 예상하지 않은 브랜치, 서버 로컬 수정, 분기된 이력이 있으면 중단
test "$(git branch --show-current)" = main
test -z "$(git status --porcelain)"
git fetch origin
git merge-base --is-ancestor HEAD origin/main

umask 077
BACKUP_DIR="$HOME/green-backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$BACKUP_DIR"
git rev-parse HEAD > "$BACKUP_DIR/revision-before.txt"
cp .env "$BACKUP_DIR/env-before"
printf '백업 위치: %s\n' "$BACKUP_DIR"

# 실행 중인 소스와 가상환경을 변경하기 전에 앱/스케줄러 중지
sudo systemctl stop "$SERVICE"
sudo mysqldump --single-transaction --no-tablespaces --set-gtid-purged=OFF \
  --databases community > "$BACKUP_DIR/mysql.sql"
test -s "$BACKUP_DIR/mysql.sql"

git pull --ff-only origin main
poetry install --only main --no-root
poetry run alembic upgrade head
poetry run alembic current

sudo systemctl restart "$SERVICE"
sudo systemctl is-active "$SERVICE"
curl --fail --show-error --silent --max-time 10 \
  --retry 12 --retry-delay 2 --retry-connrefused \
  http://127.0.0.1:8000/health/ready
git rev-parse HEAD
)
```

`poetry install`은 저장소의 lock 파일을 사용합니다. 서버에서 `poetry update`로 의존성 버전을 다시 결정하지 않습니다. DB 마이그레이션은 매 배포 때 실행해도 이미 적용된 revision은 건너뜁니다. [Poetry install 문서](https://python-poetry.org/docs/cli/#install)

백업에는 MySQL과 실행 직전 `.env`·커밋이 포함되며 Redis와 S3/R2 객체는 포함되지 않습니다. 같은 DB에 쓰는 다른 앱이 있다면 해당 앱의 쓰기 작업도 조정해야 합니다.

서비스 파일을 수정한 배포라면 재시작 전에 `sudo systemctl daemon-reload`도 실행합니다. `.env`나 Python 코드만 바뀌었다면 필요하지 않습니다.

배포 후 로그와 실제 로그인·게시글 조회를 확인합니다. API 도메인이 있으면 HTTPS 헬스체크도 확인하고, 이미지 기능을 사용하면 업로드/조회도 확인합니다.

```bash
sudo systemctl status community-backend.service --no-pager
sudo journalctl -u community-backend.service -n 100 --no-pager
```

## 6. 재시작·중지·로그 명령 모음

```bash
# 코드 변경 없이 서버 프로세스만 재시작 또는 .env 변경 반영
sudo systemctl restart community-backend.service

# 실행 / 중지
sudo systemctl start community-backend.service
sudo systemctl stop community-backend.service

# 상태 / 최근 로그 / 실시간 로그
sudo systemctl status community-backend.service --no-pager
sudo journalctl -u community-backend.service -n 100 --no-pager
sudo journalctl -u community-backend.service -f
```

위 명령은 용도별로 골라 실행합니다. 실시간 로그의 `Ctrl+C`는 로그 보기만 종료합니다. `git pull`을 받은 경우에는 단순 재시작 대신 5절의 의존성 설치와 마이그레이션을 포함한 절차를 사용합니다.

재시작 뒤에는 다음 명령으로 연결까지 확인합니다.

```bash
curl --fail --show-error --silent --max-time 10 \
  --retry 12 --retry-delay 2 --retry-connrefused \
  http://127.0.0.1:8000/health/ready
```

### 현재 운영 서버에서 비밀번호 없는 Redis 설정 반영

확인된 코드 경로는 `/var/www/green-communuty-backend`, 실제 서비스 이름은 `community-backend.service`입니다. 해당 서버에서는 다음 명령을 사용합니다.

```bash
cd /var/www/green-communuty-backend
nano .env
# REDIS_PASSWORD= 로 저장하거나 해당 줄을 삭제
systemctl restart community-backend.service
curl --fail --show-error --silent --max-time 10 \
  --retry 12 --retry-delay 2 --retry-connrefused \
  http://127.0.0.1:8000/health/ready
journalctl -u community-backend.service -n 100 -f
```

별도 서비스 환경 파일 위치는 `systemctl show community-backend.service -p EnvironmentFiles -p FragmentPath -p DropInPaths`로 확인합니다. 서비스 파일이나 drop-in의 `Environment=`를 수정했다면 `systemctl daemon-reload` 후 재시작합니다. `.env` 또는 기존 `EnvironmentFile`의 내용만 수정했다면 재시작만 하면 됩니다.

## 7. 배포 실패 시 확인

```bash
sudo systemctl status community-backend.service mysql redis-server --no-pager
sudo journalctl -u community-backend.service -n 150 --no-pager
sudo ss -ltnp '( sport = :8000 )'
curl --show-error --max-time 10 -i http://127.0.0.1:8000/health/ready

cd /srv/green/community-backend
poetry run alembic current
poetry run alembic heads
```

| 증상 | 확인 및 조치 |
|---|---|
| `poetry: command not found` | 배포 계정과 `export PATH="$HOME/.local/bin:$PATH"` 확인 |
| Python 버전 오류 | `poetry run python --version`이 3.13.x인지 확인 |
| `status=203/EXEC` | 서비스 `ExecStart`의 `.venv/bin/python` 존재와 접근 권한 확인 |
| `status=200/CHDIR` 또는 `.env`를 읽지 못함 | `WorkingDirectory`, 서비스 사용자, 파일 소유권 확인 |
| `Unit community-backend.service could not be found` | 3절 서비스 등록 여부 또는 실제 서비스 이름 확인 |
| `Address already in use` | 8000을 쓰는 기존 Uvicorn/nohup 프로세스 확인. 기존 프로세스를 정상 종료한 뒤 서비스 시작 |
| `/health/ready`가 503 | 응답의 `database`/`redis` 항목과 해당 서비스·비밀번호 확인 |
| `Access denied` | MySQL 계정의 사용자·접속 host·비밀번호·DB 권한 확인 |
| `alembic upgrade head` 실패 | 실패한 revision과 실제 DB 스키마 확인. MySQL DDL은 일부 반영됐을 수 있음 |
| 테이블/컬럼 중복 또는 누락 | 과거 자동 스키마 동기화 사용 여부와 Alembic 이력 확인. 원인 확인 없이 `stamp head`로 넘기지 않음 |
| `/docs`가 404 | `ENVIRONMENT=production`이면 정상 |
| 이미지 API만 실패 | S3/R2 환경 변수, 버킷 및 자격 증명 확인 |
| 로그인 쿠키가 유지되지 않음 | HTTPS, CORS Origin, 쿠키 옵션, Nginx 전달 헤더 확인 |

**서비스 중지 이후 실패하면 앱은 중지 상태로 남습니다.** 백업 단계에서 실패해 소스·의존성·DB가 아직 바뀌지 않았다면 `sudo systemctl start community-backend.service`로 기존 버전을 다시 실행할 수 있습니다. pull·설치·마이그레이션 이후에는 변경 상태를 확인하고 복구해야 합니다.

앱 코드를 되돌려도 의존성이나 DB 스키마가 함께 복원되지는 않습니다. 백업의 `revision-before.txt`와 SQL 파일을 기준으로 호환성을 판단하고, 원인 확인 없이 `git reset --hard`, DB 삭제, Alembic downgrade를 실행하지 않습니다.

## 8. 문서 검증 범위

저장소의 Python 버전 조건, Poetry 설정, 앱 환경 변수와 헬스체크 구현을 기준으로 작성했습니다. 명령 블록의 Bash 문법, 운영 환경 변수 예시, 서비스 실행 경로를 로컬에서 검증했습니다. 실제 Ubuntu 서버의 패키지 설치·DB 생성·마이그레이션·서비스 기동·인증서 발급은 실행하지 않았습니다.
