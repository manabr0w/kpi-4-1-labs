# ЛР2 — інвентаризація та перевірка контейнерної мережі ЛР1 засобами Python

Утиліта запускається на **машині керування** (хост Fedora) і через **SSH** працює з **Linux VM** (Ubuntu 24.04), у якій розгорнуто проєкт ЛР1 (`lab1`): збирає дані через Docker CLI (Paramiko) і Docker Engine API (Docker SDK for Python), перевіряє мережеву конфігурацію і роботу застосунку через веб-проксі, порівнює результати CLI/API і зберігає звіти.

```
машина керування (Fedora)                      Linux VM lab2-vm (QEMU/KVM, Ubuntu 24.04)
 main.py ── SSH 127.0.0.1:2222 ──────────────▶ sshd ─▶ Docker Engine ─▶ проєкт lab1 (proxy, app, db)
        └── HTTP 127.0.0.1:18080 ────────────▶ :8080 (веб-проксі ЛР1)
```

## Структура

| Файл | Призначення |
|---|---|
| `main.py` | точка входу: підкоманди `exec`, `inventory`, `restart-check`, `monitor` |
| `netinv/sshconfig.py` | читання параметрів вузла з `~/.ssh/config` (спільне для Paramiko і Docker SDK) |
| `netinv/sshcli.py` | виконання команд через SSH (Paramiko): успіх / помилка команди / недоступний вузол |
| `netinv/collect_cli.py` | збір через Docker CLI (`docker ps`, `docker inspect --format`, `docker port`) |
| `netinv/collect_api.py` | збір через Docker Engine API (Docker SDK, підключення `ssh://`) |
| `netinv/model.py` | спільна нормалізована структура інвентаризації |
| `netinv/checks.py` | таблиця «мережа → контейнери», перевірка публікації портів, порівняння CLI/API |
| `netinv/httpcheck.py` | HTTP-перевірка через веб-проксі (`requests.get` з тайм-аутом) |
| `netinv/restart.py` | перезапуск сервісу і перевірка, що `State.StartedAt` оновився |
| `netinv/monitor.py` | періодичний моніторинг → `monitoring.csv`; переживає збої SSH і Docker Engine |
| `netinv/output.py` | збереження JSON/CSV, табличний вивід |
| `vm/*.sh`, `vm/user-data.tpl` | створення/запуск/зупинка VM (cloud-init), розгортання ЛР1 у VM |
| `results/` | сформовані файли: `inventory.json`, `report.csv`, `monitoring.csv` |
| `Makefile` | короткі команди (див. нижче) |
| `pyproject.toml`, `requirements-dev.txt` | стандарти коду: налаштування ruff і mypy та їхні версії (`make lint`) |

## 1. Підготовка VM (один раз)

Потрібні `qemu-system-x86_64`, `qemu-img`, `genisoimage`, доступ до `/dev/kvm`.

```bash
vm/create-vm.sh
ssh lab2-vm 'cloud-init status --wait && docker info --format "{{.ServerVersion}}"'
vm/deploy-lab1.sh
```

`create-vm.sh` завантажує образ Ubuntu 24.04 (з перевіркою SHA256), генерує окремий ключ `~/.ssh/lab2_vm` (без пароля, лише для цієї VM), додає до `~/.ssh/config` блок `Host lab2-vm` (127.0.0.1:2222, користувач `maksfed`) і запускає VM. Вхід у VM — лише за ключем, паролі вимкнено. Приватний ключ і паролі **не** зберігаються в репозиторії.

Далі: `vm/start-vm.sh` — запустити VM, `vm/stop-vm.sh` — вимкнути.

Змінні `create-vm.sh`: `VM_USER` (користувач у VM, за замовчуванням `maksfed`), `VM_MIRROR` (дзеркало Ubuntu для apt, за замовчуванням `http://ua.archive.ubuntu.com/ubuntu` — основний `archive.ubuntu.com` буває недоступний), `VM_DIR` (каталог VM, `~/VMs/lab2-vm`).

## Makefile (швидкі команди)

| Команда | Що робить |
|---|---|
| `make` | `install` + `deploy` + `inventory` |
| `make help` | список усіх цілей |
| `make install` | створити `.venv` і встановити залежності з `requirements.txt` |
| `make lint` | перевірка коду: ruff (стиль), ruff format (форматування), mypy (типи) |
| `make versions` | версії Python, бібліотек, Docker Engine і Compose у VM |
| `make vm-create` / `vm-start` / `vm-stop` | створити / запустити (з очікуванням SSH) / вимкнути VM |
| `make deploy` | розгорнути або запустити ЛР1 у VM |
| `make ssh-check` | SSH-доступ, `docker info`, стан сервісів ЛР1 |
| `make exec-demo` | обробка SSH: успіх, помилка команди, недоступний вузол |
| `make inventory` | повний цикл → `results/inventory.json`, `results/report.csv` |
| `make diff-demo` | зупинка БД між опитуваннями CLI і API → `results/diff-demo/` |
| `make restart-check` | перезапуск сервісу (`SERVICE=app`) і перевірка `State.StartedAt` → `results/restart-check.json` |
| `make monitor` | моніторинг (`INTERVAL=10`, `COUNT=` — до Ctrl+C) → `results/monitoring.csv` |
| `make monitor-demo` | автоматичний моніторинг: норма → БД зупинена → відновлення |
| `make fault-demo` | моніторинг під час збою SSH і зупинки Docker Engine → `results/faults/monitoring.csv` |
| `make ssh-down` / `docker-down` / `docker-up` | збій SSH у VM на 20 с / зупинити / запустити Docker Engine і ЛР1 |
| `make show-results` | коротке зведення файлів результатів |
| `make clean-results` / `make clean` | видалити результати / `.venv` і кеш |

Змінні: `SSH_HOST` (lab2-vm), `PROJECT` (lab1), `PROXY_URL` (або змінна середовища `LAB2_PROXY_URL`), `OUT` (results), `INTERVAL`, `COUNT`. Приклад: `make inventory PROXY_URL=http://192.168.122.10:8080/`.

## 2. Встановлення залежностей

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## 3. Запуск

```bash
.venv/bin/python main.py exec "docker info --format '{{.ServerVersion}}'"
.venv/bin/python main.py inventory
.venv/bin/python main.py restart-check --service app
.venv/bin/python main.py monitor --interval 10
```

Загальні параметри (вказуються **перед** підкомандою): `--ssh-host lab2-vm`, `--ssh-port`, `--project lab1`, `--proxy-url http://127.0.0.1:18080/`, `--out results`, `--timeout 5`.
Параметри підкоманд: `inventory --pause-between N` (пауза між опитуваннями CLI і API, с), `restart-check --service app`, `monitor --interval 10 --count N`.

Коди виходу: `0` — успіх, `1` — помилка команди / виявлено проблеми, `2` — вузол недоступний.

## 4. Файли результатів (`results/`)

Усі файли створює скрипт (каталог задає `--out`).

- **`inventory.json`** (`inventory`): `host`, `project`, `collected_at`; знімки `cli` і `api` у спільній структурі — для кожного контейнера `service`, `id` (повний), `name`, `image`, `state`, `started_at` (UTC), `networks` (мережа → IP), `ports` (`80/tcp -> 0.0.0.0:8080`); `network_table` (мережа → контейнери); `port_policy` (`meets requirements` / перелік порушень); `http` (два запити: статус, час, тіло; висновки `proxy_to_app`, `app_to_db`); `comparison` (`matched`, `only_cli`, `only_api`, `diffs`, `verdicts`).
- **`report.csv`** (`inventory`): `category, check, object, status, details`; `status` — `OK` / `FAIL` / `DIFF` (CLI і API розійшлися) / `INFO`.
- **`monitoring.csv`** (`monitor`): `time` (UTC, початок перевірки), `<сервіс>_state` для кожного сервісу (`unknown` — вузол недоступний), `node` (`ok` / `ssh_down` / `docker_down` / `api_error`), `http_status` (`ERR` — немає відповіді), `response_s`, `details` (`visits=N` або помилка). Файл дописується (новий створюється, якщо змінився заголовок). Збій SSH або Docker Engine не зупиняє моніторинг: перевірка записується з причиною, а підключення до Docker API відкривається знову на наступній перевірці.
- **`restart-check.json`** (`restart-check`): ID, `State.Status`, `State.StartedAt` (API і CLI) до і після `docker compose restart`, HTTP-спроби після перезапуску, перелік перевірок.
- **`faults/monitoring.csv`** (`make fault-demo`): норма → `ssh_down` → норма → `docker_down` → норма.
- **`diff-demo/`**: прогін `--out results/diff-demo inventory --pause-between 15`, під час паузи БД зупинено — приклад виявленої відмінності CLI/API і її перевірки (`state changed between polls`).

