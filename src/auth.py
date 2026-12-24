from playwright.sync_api import TimeoutError


class AuthManager:
    def __init__(self, page):
        self.page = page

    def is_authenticated(self):
        self.page.goto("https://music.yandex.ru/")

        login_button = self.page.get_by_role(
            "button",
            name="Войти и слушать без ограничений"
        )

        try:
            login_button.wait_for(state="visible", timeout=10000)
            return False

        except TimeoutError:
            return True
        return not login_button.is_visible()


    def close_advertisement(self):
        try:
            button_close = self.page.get_by_label("Закрыть").nth(1)
            button_close.wait_for(state="visible", timeout=10000)
            button_close.click()
        except TimeoutError:
            print("Нет кнопки закрытия рекламы")

    def login(self):
        self.page.goto("https://music.yandex.ru/")

        self.close_advertisement()

        try:
            login_button = self.page.get_by_role(
                "button",
                name="Войти и слушать без ограничений"
            )
            login_button.wait_for(state="visible", timeout=10000)
            login_button.click()
        except TimeoutError:
            print("Нет кнопки входа")

        phone_number = input("Введите номер телефона: ")

        try:
            phone_form = self.page.get_by_test_id("text-field-input")
            phone_form.wait_for(state="visible", timeout=10000)
            phone_form.press_sequentially(phone_number)
        except TimeoutError:
            print("Нет поля под номер телефона")
            return

        try:
            push_button = self.page.get_by_role("button", name="Войти")
            push_button.wait_for(state="visible", timeout=10000)
            push_button.click()
        except TimeoutError:
            print("Нет кнопки для отправки пуша")
            return

        try:
            phone_push = input("Ваш пуш: ")
            push_form = self.page.get_by_test_id("code-field-segment").first
            push_form.wait_for(state="visible", timeout=10000)
            push_form.click()
            self.page.keyboard.type(phone_push)
        except TimeoutError:
            print("Нет поля пуш")
            return

        try:
            acc_button = self.page.get_by_test_id("suggest-list-item-0")
            acc_button.wait_for(state="visible", timeout=10000)
            acc_button.click()
        except TimeoutError:
            print("Нет кнопки аккаунта")
            return

        try:
            password = input("Ваш пароль: ")
            password_form = self.page.get_by_test_id("text-field-input")
            password_form.wait_for(state="visible", timeout=10000)
            password_form.click()
            self.page.keyboard.type(password)
        except TimeoutError:
            print("Нет поля пароля")
            return

        try:
            login_button = self.page.get_by_role("button", name="Войти")
            login_button.wait_for(state="visible", timeout=10000)
            login_button.click()
        except TimeoutError:
            print("Нет кнопки входа")
            return