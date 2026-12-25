"""Авторизация в Яндекс Музыке."""

from playwright.sync_api import Page, TimeoutError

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

    def fill_phone(self, phone_number: str) -> None:
        phone_form = self.page.get_by_test_id("text-field-input")
        phone_form.wait_for(state="visible", timeout=TIMEOUT)
        phone_form.press_sequentially(phone_number)

    def submit_login(self) -> None:
        login_button = self.page.get_by_role("button", name="Войти")
        login_button.wait_for(state="visible", timeout=TIMEOUT)
        login_button.click()

    def fill_push_code(self, push_code: str) -> None:
        push_form = self.page.get_by_test_id("code-field-segment").first
        push_form.wait_for(state="visible", timeout=TIMEOUT)
        push_form.click()
        self.page.keyboard.type(push_code)

    def choose_account(self) -> None:
        account_button = self.page.get_by_test_id("suggest-list-item-0")
        account_button.wait_for(state="visible", timeout=TIMEOUT)
        account_button.click()

    def fill_password(self, password: str) -> None:
        password_form = self.page.get_by_test_id("text-field-input")
        password_form.wait_for(state="visible", timeout=TIMEOUT)
        password_form.click()
        self.page.keyboard.type(password)

    def login(self) -> None:
        self.page.goto("https://music.yandex.ru/")
        retry(self.close_advertisement)

        # Закрытие рекламного окна может сразу перевести на страницу входа
        if (
            "passport.yandex.ru" not in self.page.url
            and not retry(self.click_login_and_listen)
        ):
            return

        phone_number = input("Введите номер телефона: ")
        if not retry(self.fill_phone, phone_number):
            return
        if not retry(self.submit_login):
            return

        push_code = input("Ваш пуш: ")
        if not retry(self.fill_push_code, push_code):
            return
        if not retry(self.choose_account):
            return

        password = input("Ваш пароль: ")
        if not retry(self.fill_password, password):
            return
        retry(self.submit_login)
