# Упрощённый план: один контейнер, Playwright, без БД

## Стек

- **Python 3.12 + Playwright** (официальный образ `mcr.microsoft.com/playwright/python`, браузер уже внутри)
- **FastAPI** (один файл, 2-3 эндпоинта для бота). Если бот на Python и живёт рядом, можно вообще без HTTP и просто импортировать модуль.
- **Docker + docker-compose**, один сервис и один volume
- **Состояние:** файл `storage_state.json` (куки и сессия Playwright) на volume вместо БД
- **Очередь:** `asyncio.Queue` внутри процесса, без Redis и Celery
- **Секреты:** `.env` (в `.gitignore`) или docker secrets

## Архитектура

```
[Telegram Bot] --HTTP--> [контейнер: FastAPI + Playwright] --> [volume: /data]
                                                                 ├─ storage_state.json
                                                                 └─ downloads/
```

## Этапы

**1. Прототип (1-2 дня, локально, без Docker)**
- Скрипт на Playwright: открыть Яндекс ID, залогиниться, сохранить `context.storage_state(path=...)`.
- Проверить, что после перезапуска сессия подхватывается без повторного логина.
- Найти селекторы плеера или способ получения трека (перехват сетевых запросов через `page.on("response")` часто надёжнее кликов по DOM).

**2. Обёртка в сервис (1 день)**
- Класс `YandexMusicSession` с методами `login()`, `play(track_url)`, `download(track_url)`.
- FastAPI: `POST /play`, `POST /download`, `GET /status`.
- Один браузерный контекст и одна очередь, задачи выполняются по очереди.

**3. Docker (полдня)**
- Dockerfile + compose, volume `/data`, `restart: unless-stopped`, `shm_size: 1gb` (Chromium без этого падает).

**4. Минимум надёжности (полдня)**
- Таймауты и пара ретраев на действия.
- Скриншот в `/data/errors/` при падении, это очень помогает при отладке.
- Логи в stdout (`docker logs`), токены и пароли не логировать.

## Главная практическая проблема: капча и 2FA

Яндекс может показать капчу или запросить код при логине из контейнера (особенно с серверного IP). Поэтому:
- Первый логин лучше сделать **вручную** (локально с `headless=False`), сохранить `storage_state.json` и положить его на volume. Дальше контейнер живёт на готовой сессии.
- Автологин по кредам оставить как запасной вариант.

## Каркас

**Dockerfile**
```dockerfile
FROM mcr.microsoft.com/playwright/python:v1.49.0-noble
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**docker-compose.yml**
```yaml
services:
  music:
    build: .
    env_file: .env
    volumes:
      - ./data:/data
    ports:
      - "127.0.0.1:8000:8000"
    shm_size: 1gb
    restart: unless-stopped
```

**requirements.txt**
```
fastapi
uvicorn
playwright==1.49.0
```

Версия `playwright` в requirements должна совпадать с тегом образа.

## Что нужно уточнить в ТЗ

1. Что значит «слушать»: просто воспроизвести, скачать файл или что-то ещё? От этого зависит, нужен ли вообще headless-плеер или хватит перехвата аудио-запроса.
2. Один аккаунт или несколько? (При нескольких нужен отдельный `storage_state` на каждый.)
3. Нужна ли подписка Яндекс Плюс на аккаунте? Без неё часть треков недоступна.

И одно замечание: автоматизированное прослушивание или скачивание обычно нарушает пользовательское соглашение Яндекса, так что стоит зафиксировать с клиентом, что аккаунты его и риски на нём.

Если хочешь, напишу рабочий `src/__main__.py` с логином, сохранением сессии и эндпоинтами.