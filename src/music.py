"""Поиск и управление кнопкой воспроизведения на странице Яндекс Музыки."""

import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from playwright.sync_api import Locator, Page, TimeoutError

from src.popups import dismiss_promos

MUSIC_URL = "https://music.yandex.ru/"
TIMEOUT = 10_000
LOGIN = re.compile(r"^Войти(?: и слушать без ограничений)?$", re.IGNORECASE)
REGION = "недоступна в вашем регионе"
CAPTCHA = re.compile(
    r"Yandex SmartCaptcha|подтвердите, что запросы отправляли вы", re.IGNORECASE
)
EMPTY = re.compile(
    r"ничего\s+не\s+(?:нашл[ио]|найдено)|не\s+удалось\s+ничего\s+найти|"
    r"трек(?:и\s+не\s+найдены|ов\s+нет)|нет\s+треков|по\s+вашему\s+запросу\s+ничего",
    re.IGNORECASE,
)
PLAY = re.compile(
    r"^(?:воспроизведение|воспроизвести|слушать|продолжить|играть|play)(?:\s|$)",
    re.IGNORECASE,
)
PAUSE = re.compile(
    r"^(?:пауза|приостановить|поставить на паузу|pause)(?:\s|$)", re.IGNORECASE
)
CARD = 'div[class*="HorizontalCardContainer"]'
TRACKS_TAB = re.compile(r"^Треки(?:\s|$)", re.IGNORECASE)
SEARCH_FIELD = 'input[type="search"]:visible'
TRACK = 'a[href*="/track/"]'
PLAYER = (
    'footer, [aria-label="Плеер"], [data-testid="player"], '
    '[class*="PlayerBar"], [class*="PlayerDesktop"], [class*="Player_root"], '
    '[class*="PlayerBlock_root"], [class*="PlayerBlockDesktop_root"]'
)
SEEK = re.compile(
    r"перемот|позици|прогресс|длительност|время|seek|progress|timeline", re.IGNORECASE
)


class MusicError(RuntimeError):
    """Сообщение, которое можно показать пользователю."""


class AccessError(MusicError):
    """Поиск нужно прервать до новой проверки входа."""


class LoginRequired(AccessError):
    def __init__(self) -> None:
        super().__init__("Вход не выполнен. Нажмите «Войти».")


def login_button(page: Page) -> Locator:
    return (
        page.get_by_role("button", name=LOGIN)
        .or_(page.get_by_role("link", name=LOGIN))
        .filter(visible=True)
        .first
    )


def access_notice(page: Page) -> Locator:
    return (
        page.get_by_text(REGION).or_(page.get_by_text(CAPTCHA)).or_(login_button(page))
    )


def check_access(page: Page) -> None:
    if page.get_by_text(REGION).filter(visible=True).count():
        raise AccessError("Яндекс Музыка недоступна в вашем регионе.")
    if page.get_by_text(CAPTCHA).filter(visible=True).count():
        raise AccessError("Яндекс запросил проверку в браузере. Вход не подтверждён.")
    if (
        urlsplit(page.url).hostname == "passport.yandex.ru"
        or login_button(page).is_visible()
    ):
        raise LoginRequired()


@dataclass(frozen=True)
class Track:
    title: str
    artist: str
    href: str

    def __str__(self) -> str:
        return f"{self.artist} — {self.title}" if self.artist else self.title


class MusicPlayer:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.repeat_one = False
        self.tracks: list[Track] = []
        self.current: Track | None = None
        self.paused = False

    def open_search(self) -> None:
        # После проверки сессии в соседней вкладке здесь может быть about:blank.
        current = urlsplit(self.page.url)
        if current.hostname != "music.yandex.ru":
            self.page.goto(MUSIC_URL, wait_until="domcontentloaded")
            dismiss_promos(self.page, wait_ms=650)
        else:
            dismiss_promos(self.page)
        check_access(self.page)
        field = self.page.locator(SEARCH_FIELD).first
        if current.path.startswith("/search") and field.is_visible():
            field.fill("", timeout=TIMEOUT)
            previous = self.page.get_by_role("tab", name=TRACKS_TAB).or_(
                self.page.get_by_text(EMPTY)
            )
            try:
                previous.filter(visible=True).first.wait_for(
                    state="hidden", timeout=1500
                )
            except TimeoutError:
                # Иначе старая выдача может быть принята за новую.
                self.page.goto(MUSIC_URL + "search", wait_until="domcontentloaded")
                check_access(self.page)
            return
        search = self.page.locator('a[href="/search"]:visible').first
        search.click(timeout=TIMEOUT)

    def enter_search_query(self, query: str) -> None:
        field = self.page.locator(SEARCH_FIELD).first
        field.fill(query, timeout=TIMEOUT)
        field.press("Enter", timeout=TIMEOUT)

    def _wait_results(self, target: Locator) -> bool:
        empty = self.page.get_by_text(EMPTY).filter(visible=True).first
        problem = access_notice(self.page)
        target.or_(empty).or_(problem).filter(visible=True).first.wait_for(
            state="visible", timeout=TIMEOUT
        )
        check_access(self.page)
        if target.is_visible():
            return True
        if empty.is_visible():
            return False
        raise MusicError("Не удалось прочитать результаты поиска.")

    def _cards(self) -> Locator:
        # Плеер и рекомендации тоже содержат ссылки /track/.
        scope = self.page.locator('[role="tabpanel"]:visible').first
        if not scope.count():
            scope = self.page.locator("main:visible").first
        if not scope.count():
            scope = self.page.locator("body")
        return scope.locator(CARD).filter(visible=True, has=self.page.locator(TRACK))

    def open_tracks_tab(self) -> bool:
        tab = self.page.get_by_role("tab", name=TRACKS_TAB).first
        if not self._wait_results(tab):
            return False
        if tab.get_attribute("aria-selected") != "true":
            tab.click(timeout=TIMEOUT)
        return self._wait_results(
            self._cards().locator(TRACK).filter(visible=True).first
        )

    def get_tracks(self) -> list[Track]:
        # Снимаем список за один вызов, пока страница не перестроила карточки.
        rows = self._cards().evaluate_all(
            """cards => cards.map(card => {
                const text = el => el.innerText.trim().replace(/\\s+/g, ' ');
                const links = selector => [...card.querySelectorAll(selector)]
                    .filter(a => a.getClientRects().length && text(a));
                const link = links('a[href*="/track/"]')[0];
                if (!link) return null;
                const artists = links('a[href*="/artist/"]').map(text);
                return {title: text(link), artist: [...new Set(artists)].join(', '),
                        href: link.getAttribute('href')};
            }).filter(Boolean)"""
        )
        results: dict[str, Track] = {}
        for row in rows:
            track = Track(**row)
            results.setdefault(urlsplit(track.href).path, track)
        return list(results.values())

    def _loaded_tracks(self) -> list[Track]:
        # У вкладки сначала может появиться одна строка, затем остальные.
        # Ждём неизменного списка, но ограничиваем время при постоянных обновлениях.
        previous = self.get_tracks()
        stable = 0
        for _ in range(20):
            self.page.wait_for_timeout(150)
            current = self.get_tracks()
            if current and current == previous:
                stable += 1
                if stable == 3:
                    return current
            else:
                stable = 0
            previous = current
        check_access(self.page)
        return previous

    def search_track(self, query: str) -> list[Track]:
        self.tracks = []
        if not query.strip():
            raise MusicError("Введите название трека.")
        try:
            self.open_search()
            self.enter_search_query(query.strip())
            dismiss_promos(self.page)
            if not self.open_tracks_tab():
                return []
            self.tracks = self._loaded_tracks()
            if not self.tracks:
                raise MusicError("Не удалось прочитать названия треков.")
            return self.tracks
        except TimeoutError as exc:
            check_access(self.page)
            raise MusicError("Яндекс Музыка не успела показать результаты.") from exc

    def choose_track(self, answer: str) -> int:
        value = answer.strip()
        if not value.isascii() or not value.isdecimal():
            raise ValueError("Введите номер трека цифрами.")
        if len(value) > 10 or not 1 <= int(value) <= len(self.tracks):
            raise ValueError(f"Такого номера нет. Выберите от 1 до {len(self.tracks)}.")
        return int(value) - 1

    def _card(self, track: Track) -> Locator:
        # При изменении порядка ищем сохранённую ссылку, а не новый nth(index).
        href = json.dumps(track.href, ensure_ascii=False)
        link = self.page.locator(f"a[href={href}]", has_text=track.title)
        return self._cards().filter(has=link).first

    def play_track(self, index: int) -> bool:
        if not 0 <= index < len(self.tracks):
            return False
        dismiss_promos(self.page)
        check_access(self.page)
        track = self.tracks[index]
        card = self._card(track)
        if not card.count():
            return False
        try:
            card.hover(timeout=TIMEOUT)
            pause = card.get_by_role("button", name=PAUSE).first
            if not pause.is_visible():
                card.get_by_role("button", name=PLAY).first.click(timeout=TIMEOUT)
                pause.wait_for(state="visible", timeout=TIMEOUT)
            self.current = track
            self.paused = False
            return True
        except TimeoutError:
            check_access(self.page)
            return False

    def _controls(self) -> Locator:
        """Находим плеер именно выбранной записи, даже если список уже изменён."""
        check_access(self.page)
        track = self.current
        if track is None:
            raise MusicError("Выберите трек ещё раз.")
        controls = self.page.get_by_role("button", name=PLAY).or_(
            self.page.get_by_role("button", name=PAUSE)
        )
        panels = self.page.locator(PLAYER).filter(visible=True, has=controls)
        if panels.count():
            path = urlsplit(track.href).path.rstrip("/")
            suffix = "/track/" + path.rsplit("/", 1)[-1]
            link = self.page.locator(
                f"a[href$={json.dumps(suffix)}], a[href*={json.dumps(suffix + '?')}], "
                f"a[href*={json.dumps(suffix + '#')}]"
            )
            matching = panels.filter(has=link).first
            if matching.count():
                return matching
            if panels.locator(TRACK).count():
                self.current = None
                raise MusicError("В плеере уже другой трек. Выберите трек ещё раз.")
        card = self._card(track)
        if card.count():
            card.hover(timeout=TIMEOUT)
            return card
        self.current = None
        raise MusicError("Не удалось найти выбранный трек в плеере.")

    def set_paused(self, paused: bool) -> None:
        dismiss_promos(self.page)
        panel = self._controls()
        # Повторный запрос паузы не должен включать музыку обратно.
        expected = panel.get_by_role("button", name=PLAY if paused else PAUSE).first
        if not expected.is_visible():
            action = panel.get_by_role("button", name=PAUSE if paused else PLAY).first
            action.click(timeout=TIMEOUT)
            expected.wait_for(state="visible", timeout=TIMEOUT)
        self.paused = paused

    def set_repeat_one(self, enabled: bool) -> None:
        """Включает или выключает повтор текущего трека."""
        dismiss_promos(self.page)
        panel = self._controls()

        repeat_button = self.page.locator(
            'button[aria-label*="Повтор"]'
        ).filter(visible=True).first

        repeat_button.wait_for(state="visible", timeout=TIMEOUT)

        for _ in range(3):
            mode = repeat_button.get_attribute("aria-label")

            if enabled and mode == "Повтор трека":
                self.repeat_one = True
                return

            if not enabled and mode == "Повтор":
                self.repeat_one = False
                return

            repeat_button.click(timeout=TIMEOUT)
            self.page.wait_for_timeout(500)

        mode = repeat_button.get_attribute("aria-label")

        if enabled and mode != "Повтор трека":
            raise MusicError("Не удалось включить повтор одного трека.")

        if not enabled and mode != "Повтор":
            raise MusicError("Не удалось выключить повтор.")

    @staticmethod
    def _rewind_slider(timeline: Locator) -> bool:
        if timeline.evaluate("""el => !!el.closest('[class*="volume" i]') ||
                /громк|volume/i.test(el.getAttribute("aria-label") || el.title || '')"""):
            return False
        # Нативный ползунок понимает Home. У некоторых виджетов работает
        # только нажатие у левой границы шкалы.
        for use_keyboard in (True, False):
            if use_keyboard:
                timeline.press("Home", timeout=1500)
            else:
                bounds = timeline.bounding_box(timeout=1000)
                if not bounds or bounds["width"] < 20:
                    return False
                timeline.click(
                    position={"x": 1, "y": bounds["height"] / 2}, timeout=1500
                )
            for _ in range(6):
                if timeline.evaluate(
                    """el => {
                    const input = el.tagName === 'INPUT';
                    const now = input ? el.value : el.getAttribute('aria-valuenow');
                    const min = Number(input ? el.min : el.getAttribute('aria-valuemin'));
                    const max = Number((input ? el.max : el.getAttribute('aria-valuemax')) || 100);
                    return now !== null && Math.abs(Number(now) - min) <= Math.min(1, (max-min)*0.01);
                }""",
                    timeout=1000,
                ):
                    return True
                timeline.page.wait_for_timeout(100)
        return False

    def restart(self) -> None:
        dismiss_promos(self.page)
        panel = self._controls()
        # Только шкала времени. Другой ползунок в том же плеере меняет громкость.
        timeline = (
            panel.get_by_role("slider", name=SEEK)
            .or_(
                panel.locator(
                    ':is([class*="ProgressBar"],[class*="SeekBar"],[data-testid="progress"]) '
                    ':is([role="slider"],input[type="range"])'
                )
            )
            .filter(visible=True)
            .first
        )
        if timeline.count() and self._rewind_slider(timeline):
            self.set_paused(False)
            return
        # Запасной вариант для плеера с единственным загруженным элементом audio.
        # Не трогаем кнопки «Предыдущий трек» и «Повтор».
        rewound = self.page.locator("audio").evaluate_all("""elements => {
            const ready = elements.filter(el => el.readyState >= 1 && el.seekable.length);
            if (ready.length !== 1 || ready[0].seekable.start(0) > 0) return false;
            ready[0].currentTime = 0;
            return ready[0].currentTime < 0.5;
        }""")
        if not rewound:
            raise MusicError("Не удалось перемотать трек к началу.")
        self.set_paused(False)
