"""Точка входа в инициализацию Tg-бота."""

from pathlib import Path

from playwright.sync_api import sync_playwright

from src.auth import AuthManager


def main() -> None:
    with sync_playwright() as p:
        user_data_dir = Path(__file__).resolve().parent / "sessions" / "test_user"

        context = p.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir),
            headless=False,
            slow_mo=50,
        )

        try:
            page = context.pages[0] if context.pages else context.new_page()
            auth = AuthManager(page)

            if auth.is_authenticated():
                print("Пользователь уже авторизован")
            else:
                print("Требуется авторизация")
                if not auth.login():
                    return

            query = input("Введите название трека: ")
            tracks = auth.search_track(query)

            if not tracks:
                print("Треки не найдены")
            else:
                print("Список треков:")
                for number, (title, artist) in enumerate(tracks, start=1):
                    print(f"{number}. {artist} — {title}")

            input("Enter для закрытия...")
        finally:
            context.close()


if __name__ == "__main__":
    main()
