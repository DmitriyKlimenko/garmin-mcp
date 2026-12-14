# Garmin MCP

Сервер, який дає Claude Desktop доступ до твоїх даних з Garmin Connect: сон, кроки, калорії, стрес, пульс, Body Battery, VO2 max, походи та інші активності, маршрути на карті.

Після встановлення можна просто питати Claude, наприклад:

- «Як змінювався мій сон за останній місяць? Глибока фаза збільшилась чи зменшилась?»
- «Чи спалила я більше калорій цього місяця, ніж минулого?»
- «Скільки кілометрів я пройшла в походах за рік і на якому пульсі? Побудуй графік по місяцях.»
- «Намалюй на карті мій останній похід і профіль висоти.»

Сервер **тільки читає** дані, нічого не змінює в Garmin. Пароль ніде не зберігається.

---

## Встановлення (Mac, ~5 хвилин, один раз)

Потрібно: **Claude Desktop** з виконаним входом і акаунт **Garmin Connect** (той, що в застосунку Garmin на телефоні). Акаунт GitHub **не потрібен**.

### Спосіб 1: Claude встановить сам (рекомендовано)

1. Відкрий Claude Desktop і перейди на вкладку **Code**.
2. Встав цей текст і надішли:

   > Підключи до мого Claude Desktop MCP-сервер Garmin з https://github.com/DmitriyKlimenko/garmin-mcp. Кроки:
   > 1. Якщо немає `~/.local/bin/uv`, встанови uv: `curl -LsSf https://astral.sh/uv/install.sh | sh`.
   > 2. У файлі `~/Library/Application Support/Claude/claude_desktop_config.json` додай у `mcpServers` сервер `garmin`: command — повний шлях до `~/.local/bin/uvx`, args — `["--from", "git+https://github.com/DmitriyKlimenko/garmin-mcp", "garmin-mcp"]`. Решту файлу не змінюй, перед зміною зроби резервну копію.
   > 3. Перевір, що сервер запускається.
   > 4. Мій пароль від Garmin не вводь: скажи мені, яку команду запустити в Terminal для входу в Garmin.

3. Claude проситиме дозволу на кожну дію — читай і дозволяй.
4. В кінці Claude попросить тебе **самій** увійти в Garmin: відкрий **Terminal** (Cmd+Пробіл → «Terminal»), встав команду з розділу [Вхід у Garmin](#вхід-у-garmin) і введи email, пароль і, якщо попросить, код підтвердження.
5. **Повністю закрий Claude Desktop (Cmd+Q)** і відкрий знову.
6. Перевір: напиши в новому чаті «Скільки кроків я зробила вчора?» і дозволь Claude використати інструмент `garmin`.

### Спосіб 2: вручну

Усі команди вводяться в **Terminal**. Копіюй кожну повністю і натискай Enter.

1. Встанови `uv` (програма, яка сама завантажує сервер і все потрібне для нього), потім закрий і знову відкрий Terminal:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

2. Увійди в Garmin — див. [Вхід у Garmin](#вхід-у-garmin).

3. Ця команда виведе готовий рядок налаштувань саме для твого Mac:

   ```bash
   echo "\"garmin\": {\"command\": \"$HOME/.local/bin/uvx\", \"args\": [\"--from\", \"git+https://github.com/DmitriyKlimenko/garmin-mcp\", \"garmin-mcp\"]}"
   ```

4. У Claude Desktop: **Settings → Developer → Edit Config**. Відкриється файл `claude_desktop_config.json`.
   - Якщо в ньому немає `"mcpServers"`, зроби вміст таким (встав свій рядок замість `…`):

     ```json
     {
       "mcpServers": {
         …
       }
     }
     ```

   - Якщо `"mcpServers"` вже є, додай свій рядок усередину фігурних дужок після `"mcpServers": {` і постав кому після нього, якщо далі є інші сервери.

5. Збережи файл, **повністю закрий Claude Desktop (Cmd+Q)** і відкрий знову.

### Вхід у Garmin

Один раз, у **Terminal**:

```bash
~/.local/bin/uvx --from git+https://github.com/DmitriyKlimenko/garmin-mcp garmin-auth
```

Введи email і пароль від Garmin Connect (пароль під час введення не видно — так і має бути). Якщо в акаунті увімкнена двофакторна перевірка, введи код з пошти чи застосунку. В кінці має бути: `Logged in as … Tokens saved to …`.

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

**Оновлення — автоматичні.** Сервер завантажується прямо з GitHub при кожному запуску Claude Desktop, тож нові версії приходять самі після перезапуску (Cmd+Q). Без інтернету сервер не запуститься — але й дані Garmin без інтернету недоступні.

**Claude пише, що токени Garmin не працюють** — увійди заново:

```bash
~/.local/bin/uvx --from git+https://github.com/DmitriyKlimenko/garmin-mcp garmin-auth --force
```

**Які інструменти я використовую і скільки вони займають** (журнал зберігається тільки на твоєму Mac, у `~/Library/Logs/garmin-mcp/`, без даних про здоров'я):

```bash
~/.local/bin/uvx --from git+https://github.com/DmitriyKlimenko/garmin-mcp garmin-usage
```

**Як економити ліміт Claude:** для кожної теми відкривай новий чат і питай про конкретний період («за жовтень», а не «за весь час»).

---

## Для розробника

Щоб змінювати код, сервер запускається з локальної папки, а не з GitHub:

```bash
git clone https://github.com/DmitriyKlimenko/garmin-mcp.git ~/garmin-mcp && cd ~/garmin-mcp && ~/.local/bin/uv sync
```

У `claude_desktop_config.json`: `"command": "<повний шлях до ~/.local/bin/uv>"`, `"args": ["--directory", "<повний шлях до ~/garmin-mcp>", "run", "garmin-mcp"]`. Команди: `uv run garmin-auth`, `uv run garmin-usage`.

**Увага:** кожен `git push` у `main` потрапляє всім користувачам при наступному запуску їхнього Claude Desktop. Перевіряй зміни локально перед push.

---

## Приватність

- Пароль Garmin ніде не зберігається. Після входу на Mac лежать лише токени доступу в папці `~/.garminconnect` (доступ тільки для тебе).
- Дані з Garmin передаються в Claude тільки тоді, коли ти про них питаєш.
- Кожен користувач входить у **свій** акаунт Garmin на **своєму** Mac і бачить тільки свої дані.
