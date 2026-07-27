# DZMainor

DZMainor — веб-приложение для загрузки и ручного ведения почасовой посещаемости бизнес-точек, анализа нагрузки, построения объяснимых прогнозов и расчёта потребности в персонале.

## Возможности

- регистрация и вход по логину и паролю;
- несколько изолированных бизнес-точек у каждого пользователя;
- импорт CSV, ручная замена дня, удаление данных и генерация 30-дневного демонабора;
- контекст дня: будний, выходной, событие; погода: обычная, дождь, жара;
- прогнозы `baseline` и `calendar_adjusted` на 1–30 дней;
- ручные контекстные поправки для дат будущего прогноза;
- оценка качества по MAPE, MAE и RMSE, крупнейшие ошибки и MAE по часам;
- сводная аналитика, тепловая карта, пиковые часы и уровень нагрузки;
- дашборд «факт / прогноз», средние значения по дням недели и рекомендации;
- почасовая потребность в сотрудниках, план смены и оценка экономии человеко-часов.



## Архитектура

```text
frontend/   React 19 + TypeScript + Vite + Recharts; production-сборка в nginx
backend/    FastAPI + SQLAlchemy + Alembic + pandas/numpy
data/       примеры CSV
```

Frontend обращается к относительному `/api/v1`. При Docker-запуске nginx отдаёт SPA и проксирует `/api/` в сервис `backend:8000`. Backend хранит данные в SQLite; в Compose каталог `/app/data` подключён к именованному тому `sqlite_data`. Миграции автоматически выполняются командой контейнера до запуска Uvicorn.

Основные URL:

- интерфейс: [http://localhost:5173](http://localhost:5173);
- регистрация: [http://localhost:5173/register](http://localhost:5173/register);
- вход: [http://localhost:5173/login](http://localhost:5173/login);
- backend API: [http://localhost:8000/api/v1](http://localhost:8000/api/v1);
- OpenAPI: [http://localhost:8000/docs](http://localhost:8000/docs);
- healthcheck: [http://localhost:8000/health](http://localhost:8000/health).



## Аутентификация и изоляция данных

Регистрация выполняется через `POST /api/v1/auth/register`, вход — через `POST /api/v1/auth/login`, проверка текущего пользователя — через `GET /api/v1/auth/me`, выход — через `POST /api/v1/auth/logout`.

Пароль хранится только в виде Argon2-хеша (`argon2-cffi`). После регистрации или входа сервер создаёт криптографически случайный session token. В браузер передаётся исходный token в cookie с флагами `HttpOnly` и `SameSite=Lax`, а в таблице `auth_sessions` хранится только его SHA-256-хеш. Сессия имеет срок жизни, просроченные записи удаляются, при выходе серверная сессия аннулируется.

Все предметные маршруты требуют действующую сессию. Бизнес-точка привязана к `owner_id`; выборка точки всегда ограничена текущим пользователем. Посещаемость, контекст, прогнозы, оценки и рекомендации доступны только через принадлежащую ему точку. Для изменяющих запросов backend дополнительно проверяет `Origin`, а CORS разрешает credentials только с явно перечисленных origins.

## Быстрый запуск через Docker

Требуются Docker и Docker Compose.

```bash
docker compose up --build
```

После успешного healthcheck backend frontend запускается на [http://localhost:5173](http://localhost:5173). Backend также опубликован на [http://localhost:8000](http://localhost:8000). Данные SQLite сохраняются в именованном томе между перезапусками.

Остановка:

```bash
docker compose down
```

Команда `docker compose down -v` удаляет том вместе с базой и потому является разрушительной.

`docker-compose.yml` намеренно настроен для локального HTTP: `APP_ENV=development`, `SESSION_COOKIE_SECURE=false`, точный CORS origin `http://localhost:5173`.

## Локальная разработка



### Backend (Python 3.12)

Из корня проекта:

```bash
cd backend
python3.12 -m venv .venv312
source .venv312/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp ../.env.example .env
mkdir -p data
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Backend читает `.env` из текущего каталога `backend`. Корневой `.env.example` содержит полный безопасный шаблон без секретов; `backend/.env.example` можно использовать аналогично.

### Frontend

В отдельном терминале из корня проекта:

```bash
cd frontend
npm ci
npm run dev
```

Vite открывает [http://localhost:5173](http://localhost:5173) и проксирует API в локальный backend.

## Миграции

Команды выполняются из `backend` с активированным виртуальным окружением:

```bash
alembic upgrade head
alembic current
alembic history
```

Чтобы создать миграцию после осознанного изменения моделей:

```bash
alembic revision --autogenerate -m "description"
```

> **Критическое предупреждение о миграции** `0003`**.** `0003_account_authentication_isolation` намеренно удаляет все существовавшие до внедрения аккаунтов бизнес-точки и связанные предметные данные, затем добавляет обязательного владельца. Перед её применением к базе с нужными данными сделайте резервную копию. Downgrade восстанавливает старую схему, но не удалённые данные.



## Тесты и проверки

Полный набор проекта включает 133 теста безопасности, миграций, API, контекста посещаемости и расчётов:

```bash
cd backend
source .venv312/bin/activate
pytest -q
ruff check app tests
```

Frontend:

```bash
cd frontend
npm run build
```



## Данные посещаемости



### CSV

`POST /api/v1/points/{point_id}/attendance/upload` принимает CSV в UTF-8/UTF-8 BOM/CP1251 с разделителем `,` или `;`. Нужны столбцы времени (`timestamp`, `datetime`, `date_time`, `дата`, `время`) и количества (`visitors`, `attendance`, `count`, `customers`, `посетители`).

Необязательные столбцы `weather`/`погода` и `day_type`/`тип дня` задают контекст даты прямо при импорте. Погода принимает `normal`, `rain`, `hot` (или `обычно`, `дождь`, `жара`), тип дня — `auto`, `weekday`, `weekend`, `event` (или `авто`, `рабочий`/`будний`, `выходной`, `событие`). Контекст должен совпадать во всех строках одного дня. Если необязательные столбцы отсутствуют, существующий контекст дня сохраняется.

Время округляется до начала часа, дубликаты одного часа суммируются, а уже существующее значение часа заменяется импортированным. Отрицательные, дробные и нечисловые значения отклоняются; ответ содержит статистику, до 20 ошибок и preview. Максимальный размер задаёт `MAX_UPLOAD_SIZE_MB`.

### Ручное управление и demo

- `GET /api/v1/points/{point_id}/attendance/days` — дни с пагинацией, итогом, пиком, контекстом и часами;
- `PUT /api/v1/points/{point_id}/attendance/days/{date}` — атомарно заменяет день; обязательны ровно 13 часов с 09:00 до 21:00;
- `DELETE /api/v1/points/{point_id}/attendance/days/{date}` — удаляет день;
- `DELETE /api/v1/points/{point_id}/attendance?confirm=true` — удаляет всю посещаемость точки;
- `POST /api/v1/points/{point_id}/attendance/demo` — создаёт 390 записей за 30 дней.

Замена, импорт и удаление исходной посещаемости инвалидируют производные прогнозы и результаты оценки, чтобы интерфейс не показывал устаревшие расчёты.

Контекст `day_type` принимает `auto`, `weekday`, `weekend`, `event`; `weather` — `normal`, `rain`, `hot`. Источник контекста фиксируется как `csv`, `manual`, `demo` или `forecast`.

## Предметный API

Все маршруты ниже имеют префикс `/api/v1` и требуют cookie-сессию.

### Бизнес-точки

- `POST /points`, `GET /points`;
- `GET /points/{point_id}`, `PATCH /points/{point_id}`.

Настройки точки: часовой пояс, пропускная способность сотрудника, минимальный штат и коэффициенты дождя, жары и события.

### Посещаемость и прогнозы

- `GET /points/{point_id}/attendance` — почасовая история с периодом и пагинацией;
- `POST /points/{point_id}/attendance/upload`;
- `GET|PUT|DELETE /points/{point_id}/attendance/days...`;
- `POST /points/{point_id}/attendance/demo`;
- `POST /points/{point_id}/forecasts` — построить и сохранить прогноз;
- `GET /points/{point_id}/forecasts` — получить сохранённые прогнозы.

Запрос прогноза задаёт `start_date`, горизонт 1–30 дней, модель и необязательные `day_overrides`. Прогноз пересоздаёт записи той же модели в выбранном диапазоне.

### Аналитика, dashboard и персонал

- `POST /points/{point_id}/evaluation`;
- `GET /points/{point_id}/analytics/summary`;
- `GET /points/{point_id}/analytics/heatmap`;
- `GET /points/{point_id}/analytics/insights`;
- `GET /points/{point_id}/dashboard?date=YYYY-MM-DD`;
- `GET /points/{point_id}/staffing/recommendations`;
- `GET /points/{point_id}/staffing/day-plan`.

Summary показывает объём истории, сумму/среднее/максимум, самый загруженный день и час, диапазон и последнюю MAPE. Heatmap агрегирует среднее по дню недели и часу. Insights анализирует рабочие часы 09:00–21:00, перегрузку, top-5 часов и статус MAPE (`good` ≤ 15%, `warning` ≤ 25%, иначе `critical`).

Dashboard объединяет факт и предпочтительно `calendar_adjusted`-прогноз за день, средние дневные итоги по дням недели, оценку человеко-часов и карточки рекомендаций. План персонала содержит почасовую загрузку, усиление/сокращение смены, утилизацию и экономию относительно постоянного максимального состава.

## Модели и формулы



### Baseline

Для каждого целевого часа берётся среднее историческое значение того же дня недели и часа. Если таких наблюдений нет, используется среднее этого часа по всем дням, затем общее среднее истории:

```text
forecast = max(0, mean(visitors for matching weekday and hour))
```



### Calendar adjusted

Базовое значение — нормированная комбинация доступных компонентов:

```text
base = weighted_mean(
  0.50 × mean того же дня недели и часа, если есть ≥ 4 наблюдений,
  0.30 × взвешенное среднее последних ≤ 8 значений этого слота,
  0.20 × среднее целевого часа по всей истории
)

forecast = max(0,
  base
  × month_coefficient
  × trend_coefficient
  × holiday_coefficient
  × weekend_coefficient
  × weather_coefficient
  × event_coefficient
)
```

Вес свежих наблюдений линейно возрастает. Тренд сравнивает последние 14 дней с предыдущими 28 и ограничен диапазоном 0.80–1.20. Месячный коэффициент применяется при наличии не менее 168 записей месяца и ограничен 0.75–1.25; выходной — 0.70–1.30; праздничный — 0.60–1.40. Дождь, жара и событие используют коэффициенты точки. Отрицательный прогноз невозможен.

Активным считается час, где положительная посещаемость встречалась минимум в 10% наблюдавшихся дней.

### Качество прогноза

При истории не короче 60 дней последние 14 дней становятся test-набором; иначе используется split 80/20. Требуется минимум 24 тестовые почасовые записи.

```text
MAE  = mean(|actual - forecast|)
RMSE = sqrt(mean((actual - forecast)²))
MAPE = mean(|actual - forecast| / actual) × 100%
```

Нулевые фактические значения исключаются только из MAPE и отражаются в `excluded_zero_rows`; coverage показывает долю строк, вошедших в MAPE.

### Персонал

```text
recommended_staff = ceil(predicted_visitors / visitors_per_employee)
```

Для активных часов применяется нижняя граница `minimum_staff`. Категории `low`, `normal`, `high`, `critical` определяются квартилями Q25, Q75 и Q90 исторической посещаемости. Утилизация:

```text
utilization = min(100%, visitors / (staff × visitors_per_employee) × 100%)
```

Экономия человеко-часов сравнивает почасовой план с постоянным составом, равным максимальной потребности дня.

## Конфигурация


| Переменная              | Назначение                   | Локальное значение             |
| ----------------------- | ---------------------------- | ------------------------------ |
| `APP_NAME`              | имя приложения               | `DZMainor`                     |
| `APP_ENV`               | окружение                    | `development`                  |
| `DATABASE_URL`          | URL SQLAlchemy               | `sqlite:///./data/dzmainor.db` |
| `BACKEND_CORS_ORIGINS`  | точные origins через запятую | `http://localhost:5173`        |
| `DEFAULT_TIMEZONE`      | часовой пояс новой точки     | `Europe/Moscow`                |
| `HOLIDAY_COUNTRY`       | календарь праздников         | `RU`                           |
| `MAX_UPLOAD_SIZE_MB`    | лимит CSV                    | `10`                           |
| `SESSION_COOKIE_NAME`   | имя cookie                   | `dzmainor_session`             |
| `SESSION_LIFETIME_DAYS` | срок сессии                  | `7`                            |
| `SESSION_COOKIE_SECURE` | cookie только через HTTPS    | `false` локально               |




## Production security

Текущий Compose предназначен только для локальной разработки по HTTP. Для production обязательно:

1. завершать TLS на доверенном reverse proxy и обслуживать frontend/backend только по HTTPS;
2. установить `APP_ENV=production` и `SESSION_COOKIE_SECURE=true` — backend отклонит production-конфигурацию без secure cookie;
3. задать `BACKEND_CORS_ORIGINS` точными HTTPS origins без wildcard, пути и завершающего `/`;
4. не публиковать backend и SQLite напрямую в интернет; ограничить сеть и права тома;
5. хранить окружение и резервные копии вне репозитория, регулярно обновлять зависимости;
6. настроить безопасные заголовки, rate limiting, журналирование и мониторинг на reverse proxy;
7. перед миграциями создавать проверенную резервную копию, особенно перед разрушительной `0003`.

