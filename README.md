# Garmin MCP

Сервер, який дає Claude Desktop доступ до твоїх даних з Garmin Connect: сон, кроки, калорії, стрес, пульс, Body Battery, VO2 max, походи та інші активності, маршрути на карті.

Після встановлення можна просто питати Claude, наприклад:

- «Як змінювався мій сон за останній місяць? Глибока фаза збільшилась чи зменшилась?»
- «Чи спалила я більше калорій цього місяця, ніж минулого?»
- «Скільки кілометрів я пройшла в походах за рік і на якому пульсі? Побудуй графік по місяцях.»
- «Намалюй на карті мій останній похід і профіль висоти.»

Сервер **тільки читає** дані, нічого не змінює в Garmin. Пароль ніде не зберігається.

---

## Встановлення (Mac, ~15 хвилин, один раз)

Усі команди вводяться в програмі **Terminal** (Cmd+Пробіл → «Terminal»). Кожну команду копіюй повністю і натискай Enter.

### 1. Потрібно мати

- **Claude Desktop**, встановлений і з виконаним входом.
- Акаунт **Garmin Connect** (той, що в застосунку Garmin на телефоні).
- Доступ до цього репозиторію на GitHub (власник репозиторію додає тебе як collaborator).

### 2. Встанови `uv`

`uv` — програма, яка встановлює Python і все потрібне для сервера.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Після цього **закрий і знову відкрий Terminal**.

### 3. Завантаж код

```bash
cd ~ && git clone https://github.com/DmitriyKlimenko/garmin-mcp.git
```

Якщо Mac запропонує встановити «command line developer tools» — погоджуйся, дочекайся кінця і повтори команду.

Git попросить **Username** (твій логін GitHub) і **Password**. Звичайний пароль GitHub тут **не підходить**, потрібен токен:

1. GitHub → аватарка → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. **Resource owner:** `DmitriyKlimenko`. **Repository access:** Only select repositories → `garmin-mcp`.
3. **Permissions → Contents:** Read-only.
4. **Generate token**, скопіюй його (`github_pat_…`) і встав замість пароля. Символи не відображаються — це нормально.

### 4. Підготуй сервер

```bash
cd ~/garmin-mcp && ~/.local/bin/uv sync
```

### 5. Увійди в Garmin (один раз)

```bash
cd ~/garmin-mcp && ~/.local/bin/uv run garmin-auth
```

Введи email і пароль від Garmin Connect. Якщо в акаунті увімкнена двофакторна перевірка, введи код з пошти чи застосунку. У кінці має бути: `Logged in as … Tokens saved to …`.

### 6. Підключи до Claude Desktop

Ця команда виведе готовий шматок налаштувань саме для твого Mac:

```bash
echo "\"garmin\": {\"command\": \"$HOME/.local/bin/uv\", \"args\": [\"--directory\", \"$HOME/garmin-mcp\", \"run\", \"garmin-mcp\"]}"
```

Далі в Claude Desktop: **Settings → Developer → Edit Config**. Відкриється файл `claude_desktop_config.json`.

- Якщо в ньому немає `"mcpServers"`, зроби його вміст таким (встав свій рядок замість `…`):

  ```json
  {
    "mcpServers": {
      …
    }
  }
  ```

- Якщо `"mcpServers"` вже є, додай свій рядок усередину фігурних дужок після `"mcpServers": {`, а після рядка постав кому, якщо далі є інші сервери.

Збережи файл і **повністю закрий Claude Desktop (Cmd+Q)**, потім відкрий знову.

### 7. Перевір

Напиши в Claude: «Скільки кроків я зробила вчора?». Claude має попросити дозволу використати інструмент `garmin` — дозволь.

---

## Що вміє сервер

Усі показники — **по днях** (без похвилинних замірів), щоб дивитися тренди за тижні, місяці, рік.

| Тема | Інструменти |
|---|---|
| Сон | `get_sleep` — тривалість, фази (глибокий, легкий, REM), оцінка сну, HRV, пульс спокою |
| День | `get_steps`, `get_calories`, `get_intensity_minutes`, `get_stress`, `get_body_battery`, `get_heart_rate`, `get_respiration`, `get_spo2` |
| Форма | `get_vo2max`, `get_fitness_age`, `get_training_status`, `get_training_readiness`, `get_endurance_score`, `get_hill_score`, `get_body_composition` |
| Активності | `get_activities`, `get_activity_totals`, `get_activity_details`, `get_activity_route`, `get_activity_types`, `get_heart_rate_zones` |
| Гори | `get_acclimation` — адаптація до висоти й спеки |
| Підсумки | `get_personal_records`, `get_lifetime_totals` |

Не всі годинники Garmin рахують усі показники. Відповідь «No data for this period» означає, що годинник цих даних не записував — це не помилка.

---

## Корисне

**Оновити сервер** (коли власник репозиторію щось змінив):

```bash
cd ~/garmin-mcp && git pull && ~/.local/bin/uv sync
```

Потім перезапусти Claude Desktop (Cmd+Q).

**Claude пише, що токени Garmin не працюють** — увійди заново:

```bash
cd ~/garmin-mcp && ~/.local/bin/uv run garmin-auth --force
```

**Які інструменти я використовую і скільки вони займають** (журнал зберігається тільки на твоєму Mac, без даних про здоров'я):

```bash
cd ~/garmin-mcp && ~/.local/bin/uv run garmin-usage
```

**Як економити ліміт Claude:** для кожної теми відкривай новий чат і питай про конкретний період («за жовтень», а не «за весь час»).

---

## Приватність

- Пароль Garmin ніде не зберігається. Після входу на Mac лежать лише токени доступу в папці `~/.garminconnect` (доступ тільки для тебе).
- Дані з Garmin передаються в Claude тільки тоді, коли ти про них питаєш.
- Кожен користувач входить у **свій** акаунт Garmin на **своєму** Mac і бачить тільки свої дані.
