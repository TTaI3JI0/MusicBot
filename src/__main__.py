"""Точка входа в инициализацию Tg-бота."""
from playwright.sync_api import sync_playwright


with sync_playwright() as p:
    browser = p.chromium.launch(headless=False, slow_mo=50)
    page = browser.new_page()
    page.goto("https://music.yandex.ru/")
    page.get_by_label("Закрыть").nth(1).click()
    page.get_by_label("Ваш профиль").click()
    page.wait_for_timeout(1000)

    browser.close()


def main():
    pass

if __name__ == "__main__":
    main()