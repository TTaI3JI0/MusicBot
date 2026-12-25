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

    def login(self) -> bool:
        self.page.goto("https://music.yandex.ru/")
        retry(self.close_advertisement)

        # Закрытие рекламного окна может сразу перевести на страницу входа
        if (
            "passport.yandex.ru" not in self.page.url
            and not retry(self.click_login_and_listen)
        ):
            return False

        phone_number = input("Введите номер телефона: ")
        if not retry(self.fill_phone, phone_number):
            return False
        if not retry(self.submit_login):
            return False

        push_code = input("Ваш пуш: ")
        if not retry(self.fill_push_code, push_code):
            return False
        if not retry(self.choose_account):
            return False

        password = input("Ваш пароль: ")
        if not retry(self.fill_password, password):
            return False
        return retry(self.submit_login)

    def open_search(self) -> None:
        search_link = self.page.locator('a[href="/search"]').first
        search_link.wait_for(state="visible", timeout=TIMEOUT)
        search_link.click()

    def enter_search_query(self, query: str) -> None:
        search_input = self.page.locator('input[type="search"]')
        search_input.wait_for(state="visible", timeout=TIMEOUT)
        search_input.fill(query)
        search_input.press("Enter")

    def open_tracks_tab(self) -> None:
        tracks_tab = self.page.get_by_role("tab", name="Треки")
        tracks_tab.wait_for(state="visible", timeout=TIMEOUT)
        tracks_tab.click()
        self.page.locator('a[href*="/track/"]').first.wait_for(
            state="visible",
            timeout=TIMEOUT,
        )
        self.page.wait_for_timeout(500)

    def get_tracks(self) -> list[tuple[str, str]]:
        tracks = []
        track_links = self.page.locator('a[href*="/track/"]')

        for i in range(track_links.count()):
            link = track_links.nth(i)
            title = link.inner_text().strip()

            card = link.locator(
                "xpath=ancestor::div[contains(@class, 'HorizontalCardContainer')][1]"
            )
            artist_links = card.locator('a[href^="/artist/"]')
            artists = [
                artist.strip()
                for artist in artist_links.all_inner_texts()
                if artist.strip()
            ]
            artist = ", ".join(artists)

            tracks.append((title, artist))

        return tracks

    def choose_track(self, tracks: list[tuple[str, str]]) -> int | None:
        if not tracks:
            print("Треки не найдены")
            return None

        print("\nНайденные треки:")

        for index, (title, artist) in enumerate(tracks, start=1):
            print(f"{index}. {title} — {artist}")

        try:
            choice = int(input("\nВведите номер трека: "))
        except ValueError:
            print("Введите число")
            return None

        if not 1 <= choice <= len(tracks):
            print("Такого номера нет")
            return None

        return choice - 1

    def play_track(self, index: int) -> bool:
        track_links = self.page.locator('a[href*="/track/"]')
        track = track_links.nth(index)

        try:
            track.wait_for(state="visible", timeout=TIMEOUT)

            # Находим карточку выбранного трека
            card = track.locator(
                "xpath=ancestor::div[contains(@class, 'HorizontalCardContainer')][1]"
            )

            # Наводим курсор на карточку
            card.hover()

            # Находим кнопку воспроизведения
            play_button = card.get_by_role(
                "button",
                name="Воспроизведение"
            )

            play_button.wait_for(state="visible", timeout=TIMEOUT)
            play_button.click()

            print("Воспроизведение запущено")
            return True

        except TimeoutError:
            print("Не удалось запустить воспроизведение")
            return False

    def search_track(self, query: str) -> list[tuple[str, str]]:
        retry(self.close_advertisement)

        if not retry(self.open_search):
            return []
        if not retry(self.enter_search_query, query):
            return []

        retry(self.close_advertisement)

        if not retry(self.open_tracks_tab):
            return []

        tracks = self.get_tracks()

        index = self.choose_track(tracks)

        if index is None:
            return tracks

        self.play_track(index)

        return tracks
