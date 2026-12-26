"""Авторизация в Яндекс Музыке."""

from urllib.parse import urlsplit

from playwright.sync_api import Page, TimeoutError

from src.checks import (
    clean_code,
    clean_password,
    clean_phone,
    clear_code,
    enter,
    type_phone,
    wait_answer,
)

ATTEMPTS = 5
TIMEOUT = 10_000


def retry(action, *args):
    """Повторяет действие до 5 раз при TimeoutError."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            action(*args)
            return True
        except TimeoutError:
            print(
                f"Не удалось выполнить {action.__name__} "
                f"(попытка {attempt}/{ATTEMPTS})"
            )
    return False


class AuthManager:
    def __init__(self, page: Page):
        self.page = page

    def is_authenticated(self) -> bool:
        self.page.goto("https://music.yandex.ru/")

        login_button = self.page.get_by_role(
            "button",
            name="Войти и слушать без ограничений",
        )

        try:
            login_button.wait_for(state="visible", timeout=TIMEOUT)
            return False
        except TimeoutError:
            return True

    def close_advertisement(self) -> None:
        close_buttons = self.page.get_by_label("Закрыть")

        for i in range(close_buttons.count()):
            button = close_buttons.nth(i)
            if button.is_visible():
                button.click()
                return

        print("Нет кнопки закрытия рекламы")

    def click_login_and_listen(self) -> None:
        login_button = self.page.get_by_role(
            "button",
            name="Войти и слушать без ограничений",
        )
        login_button.wait_for(state="visible", timeout=TIMEOUT)
        login_button.click()

    def fill_phone(self, phone_number: str, again: bool = False) -> None:
        phone_form = self.page.get_by_test_id("text-field-input")
        phone_form.wait_for(state="visible", timeout=TIMEOUT)
        type_phone(phone_form, phone_number)

    def submit_login(self) -> None:
        login_button = self.page.get_by_role("button", name="Войти")
        login_button.wait_for(state="visible", timeout=TIMEOUT)
        login_button.click()

    def fill_push_code(self, push_code: str, again: bool = False) -> None:
        push_form = self.page.get_by_test_id("code-field-segment").first
        push_form.wait_for(state="visible", timeout=TIMEOUT)
        if again:
            clear_code(self.page)
        push_form.click()
        self.page.keyboard.type(push_code)

    def choose_account(self) -> None:
        account_button = self.page.get_by_test_id("suggest-list-item-0")
        account_button.wait_for(state="visible", timeout=TIMEOUT)
        account_button.click()

    def fill_password(self, password: str, again: bool = False) -> None:
        password_form = self.page.get_by_test_id("text-field-input")
        password_form.wait_for(state="visible", timeout=TIMEOUT)
        if again:
            password_form.clear()
        password_form.click()
        self.page.keyboard.type(password)

    def login(self, ask=input) -> bool:
        self.page.goto("https://music.yandex.ru/")
        retry(self.close_advertisement)

        # Закрытие рекламного окна может сразу перевести на страницу входа
        if (
            "passport.yandex.ru" not in self.page.url
            and not retry(self.click_login_and_listen)
        ):
            return False

        code_field = self.page.get_by_test_id("code-field-segment").first
        account = self.page.get_by_test_id("suggest-list-item-0")
        password_field = self.page.locator('input[type="password"]').first

        def logged_in() -> bool:
            return urlsplit(self.page.url).hostname == "music.yandex.ru"

        def next_step() -> bool:
            return logged_in() or account.is_visible() or password_field.is_visible()

        def send_phone(value: str, again: bool) -> bool:
            return retry(self.fill_phone, value, again) and retry(self.submit_login)

        def send_code(value: str, again: bool) -> bool:
            return retry(self.fill_push_code, value, again)

        def send_password(value: str, again: bool) -> bool:
            return retry(self.fill_password, value, again) and retry(self.submit_login)

        if not enter(
            ask,
            "Введите номер телефона: ",
            clean_phone,
            send_phone,
            lambda: wait_answer(
                self.page, lambda: code_field.is_visible() or next_step()
            ),
        ):
            return False

        if code_field.is_visible() and not enter(
            ask,
            "Ваш пуш: ",
            clean_code,
            send_code,
            lambda: wait_answer(
                self.page, next_step, still_here=code_field.is_visible
            ),
        ):
            return False

        # Выбор аккаунта Яндекс показывает не всегда
        if not logged_in() and account.is_visible():
            if not retry(self.choose_account):
                return False
            if wait_answer(
                self.page,
                lambda: logged_in() or password_field.is_visible(),
                still_here=account.is_visible,
            ):
                return False

        # Пароль тоже нужен не всегда
        if logged_in() or not password_field.is_visible():
            return True

        return enter(
            ask,
            "Ваш пароль: ",
            clean_password,
            send_password,
            lambda: wait_answer(
                self.page, logged_in, still_here=password_field.is_visible
            ),
        )