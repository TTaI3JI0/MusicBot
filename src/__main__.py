"""Точка входа в инициализацию Tg-бота."""

from playwright.sync_api import sync_playwright, TimeoutError
from pathlib import Path

def main():
    with sync_playwright() as p:
        user_data_dir = Path(__file__).resolve().parent / "sessions" / "test_user"

        context = p.chromium.launch_persistent_context(
            user_data_dir=str(user_data_dir),
            headless=False,
            slow_mo=50
        )

        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://music.yandex.ru/")

        try:
            button_close = page.get_by_label("Закрыть").nth(1)
            button_close.wait_for(state="visible", timeout=10000)
            button_close.click()
        except TimeoutError:
            print("Нет кнопки закрытия рекламы")
        finally:
            pass

        try:
            login_button = page.get_by_role(
                "button",
                name="Войти и слушать без ограничений"
            )
            login_button.wait_for(state="visible", timeout=10000)
            login_button.click()
        except TimeoutError:
            print("Нет кнопки входа")
        finally:
            pass

        phone_number = input("Введите номер телефона: ")

        try:
            phone_form = page.get_by_test_id("text-field-input")
            phone_form.wait_for(state="visible", timeout=10000)
            phone_form.press_sequentially(phone_number)
        except TimeoutError:
            print("Нет поля под номер телефона")
        finally:
            pass

        try:
            push_button = page.get_by_role(
                "button",
                name="Войти")
            push_button.wait_for(state="visible", timeout=10000)
            push_button.click()
        except TimeoutError:
            print("Нет конпки для отправки пуша")
        finally:
            pass

        try:
            phone_push = input("Ваш пуш: ")
            phush_form = page.get_by_test_id("code-field-segment").first

            phush_form.wait_for(state="visible", timeout=10000)
            phush_form.click()
            page.keyboard.type(phone_push)

        except TimeoutError:
            print("Нет поля пуш")
        finally:
            pass

        try:
            acc_button = page.get_by_test_id("suggest-list-item-0")
            acc_button.wait_for(state="visible", timeout=10000)
            acc_button.click()
        except TimeoutError:
            print("Нет кнопки аккаунта")
        finally:
            pass

        try:
            password = input("Ваш пароль: ")
            password_form = page.get_by_test_id("text-field-input")
            password_form.wait_for(state="visible", timeout=10000)
            password_form.click()
            page.keyboard.type(password)

        except TimeoutError:
            print("Нет пароля")
        finally:
            pass

        try:
            push_button = page.get_by_role(
                "button",
                name="Войти")
            push_button.wait_for(state="visible", timeout=10000)
            push_button.click()
        except TimeoutError:
            print("Нет конпки входа")
        finally:
            pass

        # buttons = page.get_by_role("button")
        # for i in range(buttons.count()):
        #     b = buttons.nth(i)
        #     print(f"Кнопка {i}:",
        #           "Текст:", b.inner_text(),
        #           "ARIA:", b.get_attribute("aria-label"),
        #           "Класс:", b.get_attribute("class"),
        #           "Видима:", b.is_visible())

        input("Enter для закрытия...")
        context.close()

        # page.get_by_role("button", name="Войти").click()
        # page.wait_for_timeout(1000)
        #
        # page.get_by_label("text-field-input").press_sequentially(phone_number)



if __name__ == "__main__":
    main()
