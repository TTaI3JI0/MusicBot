# MusicBot

Телеграм-бот управляет Яндекс Музыкой в Chromium на компьютере, где запущен проект. Звук идёт через этот компьютер. Файлы в чат не отправляются.

## Запуск в Windows

```powershell
python -m pip install uv
uv sync --locked --python 3.14
uv run --locked python -m playwright install chromium
```

В том же окне укажи числовой ID своего личного чата с ботом и введи токен от BotFather.

```powershell
$env:OWNER_ID = Read-Host "Твой числовой Telegram ID"
$env:BOT_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host "BOT_TOKEN" -AsSecureString)).Password
uv run --locked python -m src
```