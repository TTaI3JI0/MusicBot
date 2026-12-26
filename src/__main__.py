"""Точка входа. Запуск браузера и бота"""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from src.auth import AuthManager
from src.popups import watch_promos
from tg_bot import main as run_telegram_bot
from tg_bot import validate_config


def main() -> None:
    validate_config()
    user_data_dir = Path(__file__).resolve().parent / "sessions" / "test_user"
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir),
            locale="ru-RU",
            headless=False,
            slow_mo=50,
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            watch_promos(page)
            auth = AuthManager(page)
            run_telegram_bot(auth)
        finally:
            context.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Бот остановлен.")
