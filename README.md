# New Listings Collector

Ежедневный сбор новых листингов с **MEXC, KuCoin, Gate, OKX, Binance**, поиск проекта на CoinGecko / CoinMarketCap и запись в Google Sheet.

Инструмент: **Python**. Без Make.com, без n8n, без платных сервисов.

## Что делает скрипт

1. Раз в день (или по ручному запуску) читает официальные источники бирж.
2. Находит новые спот-токены / проекты.
3. Не добавляет строку, если такой `ticker` уже есть в таблице. Новые биржи дописываются в ту же строку.
4. Ищет проект на CoinGecko и CoinMarketCap.
5. Забирает только официальные ссылки: website, Telegram, Twitter/X, LinkedIn, Discord.
6. Дописывает строку в Google Sheet.

Первый запуск не выгружает всю историю биржи. В таблицу попадает тикер, только если **первая спот-пара на этой бирже** попала в окно `LOOKBACK_DAYS` (по умолчанию 7) и у неё есть дата. Новая котировка старого токена (`-TRY`, `-USD1`) и повторное появление в API без новой даты — не новый листинг. Строки без даты не пишутся.

Фьючерсы, перпы, tokenized stocks, дивиденды и leveraged-токены (3L/3S/5L/5S) отфильтровываются.

## Стоимость

| Что | Цена |
|---|---|
| Этот код | $0 |
| CoinGecko Demo API | $0 |
| CoinMarketCap Basic API | $0 |
| Google Sheets + service account | $0 |
| API бирж для листингов | $0, публичные |
| Хостинг | $0, если запускать на своём ПК |

Платить ничего не нужно. Хватит бесплатных лимитов: примерно 5–30 новых спот-токенов в день на 4 биржи.

## Что нужно от вас

Минимум для запуска:

1. Google Sheet + JSON ключ service account.
2. Бесплатный ключ CoinGecko Demo.
3. Бесплатный ключ CoinMarketCap Basic.

Ключи бирж **не нужны**. Публичные announcement/market API работают без них. Поля `MEXC_*`, `KUCOIN_*`, `GATE_*`, `OKX_*` в `.env` оставлены на будущее.

## Где получить ключи

### 1. Google Sheets (обязательно)

1. Откройте [Google Cloud Console](https://console.cloud.google.com/).
2. Создайте проект, например `new-listings`.
3. APIs & Services → Library → включите:
   - [Google Sheets API](https://console.cloud.google.com/apis/library/sheets.googleapis.com)
   - [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com)
4. APIs & Services → [Credentials](https://console.cloud.google.com/apis/credentials) → Create credentials → **Service account**.
5. Откройте service account → Keys → Add key → **JSON**.
6. Сохраните файл как `credentials/google-service-account.json`.
7. Создайте пустую Google-таблицу.
8. Share таблицу на email из JSON (`client_email`, вида `...@....iam.gserviceaccount.com`) с правом **Editor**.
9. Скопируйте ID таблицы из URL:

```
https://docs.google.com/spreadsheets/d/ВОТ_ЭТОТ_ID/edit
```

В `.env`:

```
GOOGLE_SERVICE_ACCOUNT_FILE=./credentials/google-service-account.json
GOOGLE_SHEET_ID=ВОТ_ЭТОТ_ID
GOOGLE_WORKSHEET_NAME=Listings
```

### 2. CoinGecko Demo API (рекомендуется, бесплатно)

1. Регистрация: [https://www.coingecko.com/en/developers/dashboard](https://www.coingecko.com/en/developers/dashboard)
2. API Keys → **Add New Key**.
3. Скопируйте Demo key.

Документация: [как получить Demo key](https://support.coingecko.com/hc/en-us/articles/21880397454233-User-Guide-How-to-sign-up-for-CoinGecko-Demo-API-and-generate-an-API-key)

В `.env`:

```
COINGECKO_API_KEY=ваш_ключ
COINGECKO_API_PLAN=demo
```

### 3. CoinMarketCap Basic API (рекомендуется, бесплатно)

1. Регистрация: [https://pro.coinmarketcap.com/signup](https://pro.coinmarketcap.com/signup)
2. После входа ключ будет на [дашборде](https://pro.coinmarketcap.com/account).

В `.env`:

```
COINMARKETCAP_API_KEY=ваш_ключ
```

### 4. Биржи — не нужно для v1

| Биржа | Нужен ключ? | Публичный источник |
|---|---|---|
| MEXC | нет | `GET https://api.mexc.com/api/v3/announcements` + `exchangeInfo` |
| KuCoin | нет | `GET https://api.kucoin.com/api/v3/announcements` |
| Gate | нет | `GET https://api.gateio.ws/api/v4/spot/currency_pairs` (`buy_start`) |
| OKX | нет | `GET https://www.okx.com/api/v5/support/announcements` + `instruments` |
| Binance | нет | CMS catalog 48 (New Cryptocurrency Listing) + `exchangeInfo` |

Если позже понадобятся приватные методы — ключи создаются в кабинетах:

- MEXC: [https://www.mexc.com/user/openapi](https://www.mexc.com/user/openapi)
- KuCoin: [https://www.kucoin.com/account/api](https://www.kucoin.com/account/api)
- Gate: [https://www.gate.com/myaccount/api_key](https://www.gate.com/myaccount/api_key)
- OKX: [https://www.okx.com/account/my-api](https://www.okx.com/account/my-api)

### 5. Telegram-бот для логов

1. В Telegram откройте [@BotFather](https://t.me/BotFather) → `/newbot` → скопируйте токен.
2. Напишите своему боту любое сообщение (или добавьте его в группу и дайте право писать).
3. Откройте `https://api.telegram.org/bot<TOKEN>/getUpdates` и возьмите `chat.id`.
   Для группы id обычно отрицательный, например `-1001234567890`.

```
TELEGRAM_BOT_TOKEN=123456:ABC...
TELEGRAM_CHAT_ID=123456789
```

Проверка:

```powershell
python main.py --telegram-test
```

В чат уходят старт/финиш прогона, новые токены, обновления бирж и **все ошибки** с traceback.

### 6. Telegram user-аккаунт для админов групп

Нужен один обычный аккаунт Telegram (не бот). Сессия хранится JSON-строкой в `.env`.

1. [my.telegram.org](https://my.telegram.org) → API development tools → `api_id` и `api_hash`.
2. В `.env`:

```
TELEGRAM_API_ID=123456
TELEGRAM_API_HASH=...
TELEGRAM_PHONE=+380...
```

3. Авторизация (один раз, введёт код из Telegram):

```powershell
python tg_auth.py --write-env
```

Скрипт запишет `TELEGRAM_USER_JSON` — больше телефон и код не нужны.

После листингов парсер сам проходит строки, где есть `telegram_url` и `tg_processed` ещё `no`.  
Только админы, без нового сбора бирж:

```powershell
python main.py --tg-admins
```

Пропустить админов после листингов: `python main.py --once --skip-tg-admins`.

В листе `Listings` остаётся только `tg_processed` (`no` / `yes` / `skip` / `error`).

Админы пишутся в отдельный лист `Admins` (имя задаётся `GOOGLE_ADMINS_WORKSHEET_NAME`):

| поле | смысл |
|---|---|
| contact_username | username без @ |
| token_name | тикер |
| project_name | имя проекта |
| telegram_group_link | ссылка на группу |
| contact_role | `owner` / `admin` |
| custom_role | кастомный титул в Telegram |
| contact_display_name | имя (first name) |

`skip` — это не группа (личный чат или канал без discussion). Такие строки повторно не трогаются. `error` будет повторён в следующем прогоне.

## Запуск

```powershell
cd d:\code_26\new_listings
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Заполните `.env`, положите JSON Google в `credentials/google-service-account.json`.

Ручной запуск:

```powershell
python main.py --once
```

Проверка без записи в таблицу:

```powershell
python main.py --once --dry-run
```

Только выбранные биржи и окно в 7 дней:

```powershell
python main.py --once --exchanges mexc,okx --lookback-days 7
```

Демон: сразу прогон, потом по cron из `.env` (по умолчанию каждый день в 08:00 по Киеву):

```powershell
python main.py --daemon
```

### Автозапуск на Windows

1. Откройте Планировщик заданий.
2. Создать задачу → триггер **ежедневно**.
3. Действие: запуск программы

```
Program:  C:\Users\ВАШ_ПОЛЬЗОВАТЕЛЬ\AppData\Local\Programs\Python\Python313\python.exe
Arguments: main.py --once
Start in:  d:\code_26\new_listings
```

Или используйте `run.bat`.

## Колонки таблицы

| Колонка | Откуда |
|---|---|
| token_name | CoinGecko / CMC / объявление биржи |
| ticker | биржа |
| exchange | MEXC / KuCoin / Gate / OKX |
| coinmarketcap_url | CMC |
| coingecko_url | CoinGecko |
| website | CG / CMC / официальная страница листинга |
| telegram_url | CG / CMC / страница листинга |
| twitter_x_url | CG / CMC / страница листинга |
| linkedin_url | CMC / страница листинга |
| discord_url | CG / CMC / страница листинга |
| other_social_links | reddit, github, facebook, youtube — только из CG/CMC |
| announcement_url | официальное объявление |
| listed_at | время листинга / публикации |
| collected_at | время записи |
| source | `announcement` или `market` |

Ссылки-сокращатели, linktree и официальные соцсети самих бирж отбрасываются.

Если токен ещё не появился на CG/CMC, строка всё равно добавится. Website / Telegram / X заполнятся, когда проект появится в агрегаторах, либо если они есть на странице объявления биржи.

## Как устроено

```
main.py
  → collectors (MEXC / KuCoin / Gate / OKX)
  → дедуп по ticker в Google Sheet
  → CoinGecko + CoinMarketCap
  → при необходимости парсинг официальной страницы объявления
  → append в Google Sheet
```

Состояние рынка хранится в `data/state.json`, чтобы на следующий день видеть только новые символы.

## Модуль Telegram-админов (не в этой версии)

Сбор владельцев / админов / модераторов Telegram можно добавить отдельно:

- Telethon + `api_id` / `api_hash` с [https://my.telegram.org](https://my.telegram.org)
- нужен пользовательский аккаунт Telegram, не бот
- хрупко: лимиты Telegram, риск сессии, не все каналы отдают админов

Оценка: 3–5 рабочих дней, примерно **$400–800**, если делать отдельно. В текущий ежедневный пайплайн это не входит.

## Частые ошибки

- `Google service account is missing` — нет файла JSON или пустой `GOOGLE_SERVICE_ACCOUNT_JSON`.
- `GOOGLE_SHEET_ID is empty` — не вставлен ID таблицы.
- Нет доступа к таблице — таблица не расшарена на `client_email` из JSON.
- CoinGecko 429 — добавьте Demo key, не запускайте скрипт чаще чем раз в день.
- Пустые website/Telegram/X — токен слишком новый и ещё не заведён на CG/CMC, а в объявлении ссылок нет.
