"""Telegram-интерфейс MusicBot. Запуск: py -m src с BOT_TOKEN в окружении."""

import json
import os
import re
import time
import urllib.error
import urllib.request
from http.client import HTTPException

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import TimeoutError as BrowserTimeout

from src.auth import AuthManager
from src.music import (
    MUSIC_URL,
    AccessError,
    LoginRequired,
    MusicError,
    MusicPlayer,
    Track,
)

TOKEN = (os.getenv("BOT_TOKEN") or "").strip()
PROMPT = "Напишите название трека."
HELP = (
    "Отправьте название и нажмите на нужный трек. "
    "Звук идёт в браузере на компьютере с ботом.\n"
    "«Пауза» сменится на «Продолжить». «Заново» включит тот же трек с начала.\n"
    "/cancel — отменить выбор\n/status — проверить вход\n/close — остановить бота"
)


class TelegramError(RuntimeError):
    """Ошибка без токена и содержимого сообщения."""


def validate_config() -> int | None:
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", TOKEN):
        raise SystemExit("Не задан корректный BOT_TOKEN в переменной окружения.")
    owner = (os.getenv("OWNER_ID") or "").strip()
    if owner and not re.fullmatch(r"[1-9][0-9]{0,18}", owner):
        raise SystemExit("В OWNER_ID нужен числовой ID личного чата.")
    return int(owner) if owner else None


def api(method: str, **params):
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=json.dumps(params).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        try:
            details = error.read()
        except OSError, AttributeError, KeyError, ValueError:
            details = b""
        error.close()

        if method == "editMessageText" and b"message is not modified" in details:
            return True
        if error.code == 401:
            raise SystemExit("Telegram отклонил BOT_TOKEN.") from None
        if error.code == 409 and method == "getUpdates":
            raise SystemExit("Уже запущена другая копия бота.") from None
        raise TelegramError(f"Telegram API HTTP {error.code}") from None
    except OSError, ValueError, HTTPException:
        raise TelegramError("Нет ответа от Telegram.") from None
    if not isinstance(result, dict) or not result.get("ok") or "result" not in result:
        raise TelegramError("Ошибка Telegram API.")
    return result["result"]


LOGIN_MENU = {
    "inline_keyboard": [
        [
            {"text": "🔑 Войти", "callback_data": "/login"},
            {"text": "✅ Проверить вход", "callback_data": "/status"},
        ],
    ]
}
STATUS_MENU = {
    "inline_keyboard": [[{"text": "Проверить вход", "callback_data": "/status"}]]
}
PAGE_SIZE = 8
CANCEL = {"inline_keyboard": [[{"text": "✖ Отмена", "callback_data": "/cancel"}]]}


CODE_MENU = {
    "inline_keyboard": [
        [{"text": "🔁 Отправить код повторно", "callback_data": "/resend"}],
        *CANCEL["inline_keyboard"],
    ]
}


class Cancelled(Exception):
    """Пользователь прервал вход."""

    def __init__(self, command: str):
        super().__init__(command)
        self.command = command


def send(chat_id: int, text: str, markup: dict | None = None):
    if markup:
        return api("sendMessage", chat_id=chat_id, text=text, reply_markup=markup)
    return api("sendMessage", chat_id=chat_id, text=text)


def try_api(method: str, **params) -> bool:
    """Для необязательных действий: ошибка не должна останавливать бота."""
    try:
        api(method, **params)
        return True
    except TelegramError as error:
        print(f"{method}: {error}")
        return False


def read_events():
    """Сообщения и нажатия кнопок из личных чатов по одному."""
    offset = 0
    while True:
        try:
            updates = api(
                "getUpdates",
                offset=offset,
                timeout=20,
                allowed_updates=["message", "callback_query"],
            )
        except TelegramError as error:
            print(f"Нет связи с Telegram, повтор через 3 секунды: {error}")
            time.sleep(3)
            continue
        for update in updates:
            offset = update["update_id"] + 1
            query = update.get("callback_query")
            if query:
                try_api("answerCallbackQuery", callback_query_id=query["id"])
                message = query.get("message", {})
                text = query.get("data", "")
            else:
                message = update.get("message", {})
                text = message.get("text") or ""
            chat = message.get("chat", {})
            if chat.get("type") != "private" or not text:
                continue
            yield {
                "chat_id": chat["id"],
                "text": text,
                "message_id": None if query else message.get("message_id"),
                "button_message_id": message.get("message_id") if query else None,
                "offset": offset,
            }


class ChatScreen:
    """Всё общение идёт через одно сообщение, которое редактируется."""

    def __init__(self, chat_id: int):
        self.chat_id = chat_id
        self.message_id: int | None = None
        self.markup: dict | None = None
        self.actions: set[str] = set()
        self.warning = ""

    @property
    def active_id(self) -> int | None:
        return self.message_id if self.actions else None

    def accepts(self, event: dict) -> bool:
        if event["chat_id"] != self.chat_id:
            return False
        if event["message_id"] is not None:
            return True
        return (
            self.active_id is not None
            and event.get("button_message_id") == self.active_id
            and event["text"] in self.actions
        )

    def delete(self, message_id: int) -> None:
        """Убирает сообщение пользователя, чтобы экран бота оставался внизу."""
        if not try_api("deleteMessage", chat_id=self.chat_id, message_id=message_id):
            self.warning = "Не смог удалить ваше сообщение, удалите его сами.\n\n"

    def clear(self) -> None:
        if self.actions:
            try_api(
                "editMessageReplyMarkup",
                chat_id=self.chat_id,
                message_id=self.message_id,
                reply_markup={"inline_keyboard": []},
            )
        self.actions.clear()
        self.markup = None

    def show(self, text: str, markup: dict | None = None) -> None:
        text, self.warning = self.warning + text, ""
        old = self.message_id
        if old is None or not try_api(
            "editMessageText",
            chat_id=self.chat_id,
            message_id=old,
            text=text,
            reply_markup=markup or {"inline_keyboard": []},
        ):
            self.message_id = send(self.chat_id, text, markup)["message_id"]
            if old is not None:
                try_api("deleteMessage", chat_id=self.chat_id, message_id=old)
        self.markup = markup
        rows = (markup or {}).get("inline_keyboard", [])
        self.actions = {button["callback_data"] for row in rows for button in row}

    def show_notice(self, text: str, markup: dict) -> None:
        """Ошибка при отправке уведомления не должна прерывать работу бота."""
        try:
            self.show(text, markup)
        except TelegramError as exc:
            print(f"Не удалось обновить чат: {exc}")


def _short(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def track_page(tracks: list[Track], page: int) -> tuple[str, dict]:
    """На кнопке видны и исполнитель, и название. В данных только номер."""
    pages = (len(tracks) + PAGE_SIZE - 1) // PAGE_SIZE
    if not 0 <= page < pages:
        raise ValueError("Такой страницы нет.")
    start = page * PAGE_SIZE
    rows = []
    for number, track in enumerate(tracks[start : start + PAGE_SIZE], start + 1):
        prefix = f"{number}. "
        artist = _short(track.artist, 23)
        label = f"{artist} — {track.title}" if artist else track.title
        rows.append(
            [{"text": _short(prefix + label, 60), "callback_data": f"play:{number}"}]
        )
    navigation = []
    if page > 0:
        navigation.append({"text": "← Назад", "callback_data": f"page:{page - 1}"})
    if page + 1 < pages:
        navigation.append({"text": "Вперёд →", "callback_data": f"page:{page + 1}"})
    if navigation:
        rows.append(navigation)
    rows.extend(CANCEL["inline_keyboard"])
    title = "Выберите трек"
    if pages > 1:
        title += f" · стр. {page + 1} из {pages}"
    return title, {"inline_keyboard": rows}


def access_menu(error: AccessError) -> dict:
    return LOGIN_MENU if isinstance(error, LoginRequired) else STATUS_MENU


def playback_menu(paused: bool, repeat_one: bool = False) -> dict:
    toggle = (
        {"text": "▶️ Продолжить", "callback_data": "resume"}
        if paused
        else {"text": "⏸️ Пауза", "callback_data": "pause"}
    )

    repeat = (
        {"text": "🔁 Выключить повтор", "callback_data": "repeat_off"}
        if repeat_one
        else {"text": "🔁 Включить повтор", "callback_data": "repeat_on"}
    )

    return {
        "inline_keyboard": [
            [toggle, {"text": "↺ Заново", "callback_data": "restart"}],
            [repeat],
        ]
    }



def handle_playback(screen: ChatScreen, player: MusicPlayer, action: str) -> None:
    track = player.current
    if track is None:
        screen.show(PROMPT)
        return
    try:
        if action == "restart":
            screen.show("Перематываю к началу…")
            player.restart()

        elif action in ("repeat_on", "repeat_off"):
            enabled = action == "repeat_on"
            player.set_repeat_one(enabled)

        else:
            player.set_paused(action == "pause")

        status = "На паузе" if player.paused else "Сейчас играет в браузере"
        result = f"{status}: {str(track)[:1900]}"
    except AccessError as exc:
        player.current = None
        screen.show(str(exc), access_menu(exc))
        raise
    except MusicError as exc:
        result = str(exc)
    except BrowserError:
        result = "Плеер не подтвердил действие. Проверьте окно Яндекс Музыки."
    menu = playback_menu(
        player.paused,
        getattr(player, "repeat_one", False)
    ) if player.current else None

    screen.show(f"{result}\n\n{PROMPT}", menu)


def handle_track(
    screen: ChatScreen, player: MusicPlayer, text: str, *, button: bool
) -> None:
    if button and text in (
            "pause",
            "resume",
            "restart",
            "repeat_on",
            "repeat_off",
    ):
        handle_playback(screen, player, text)
        return
    if button and text.startswith("page:"):
        page = int(text.removeprefix("page:"))
        screen.show(*track_page(player.tracks, page))
        return
    if not text:
        return

    index = None
    if button:
        if not text.startswith("play:"):
            return
        text = text.removeprefix("play:")


    if player.tracks and (button or text.isdecimal()):
        try:
            index = player.choose_track(text)
        except ValueError as invalid:
            title = (screen.markup and "Выберите трек") or PROMPT
            screen.show(f"{invalid}\n\n{title}", screen.markup)
            return
    if index is None:
        player.tracks.clear()
        screen.show("Ищу треки…")
    else:
        screen.show("Запускаю трек…")

    try:
        if index is not None:
            selected = player.tracks[index]
            if player.play_track(index):
                result = f"Сейчас играет в браузере: {str(selected)[:1900]}"
                player.tracks.clear()
                screen.show(
                    f"{result}\n\n{PROMPT}",
                    playback_menu(player.paused, player.repeat_one)
                )

                return
            else:
                result = "Не удалось подтвердить воспроизведение трека."
                player.current = None
            player.tracks.clear()
        else:
            tracks = player.search_track(text)
            if tracks:
                screen.show(*track_page(tracks, 0))
                return
            result = "Треки не найдены."
    except AccessError as exc:
        player.tracks.clear()
        player.current = None
        screen.show(str(exc), access_menu(exc))
        raise
    except (MusicError, BrowserError) as exc:
        player.tracks.clear()
        result = (
            str(exc) if isinstance(exc, MusicError) else "Яндекс Музыка не отвечает."
        )
    menu = playback_menu(player.paused) if player.current else None
    screen.show(f"{result}\n\n{PROMPT}", menu)


def main(auth: AuthManager) -> None:
    owner_chat_id = validate_config()
    screen = ChatScreen(owner_chat_id) if owner_chat_id is not None else None
    player = MusicPlayer(auth.page)
    authenticated = False
    try:
        api("deleteWebhook", drop_pending_updates=False)
    except TelegramError as exc:
        raise SystemExit(str(exc)) from None
    print("Telegram-бот запущен.")
    events = read_events()
    notified: set[int] = set()

    def notify_once(chat_id: int, text: str) -> None:
        if chat_id not in notified and try_api(
            "sendMessage", chat_id=chat_id, text=text
        ):
            notified.add(chat_id)

    def stop(chat_id: int, offset: int) -> None:
        assert screen is not None
        screen.show_notice("Останавливаю MusicBot и закрываю браузер.", {})
        # Подтверждаем команду, чтобы она не пришла снова после перезапуска.
        try_api("getUpdates", offset=offset, timeout=0)

    def ask(prompt: str, resend=None) -> str:
        assert screen is not None
        owner_chat_id = screen.chat_id
        markup = CODE_MENU if resend else CANCEL
        screen.show(prompt, markup)
        while True:
            event = next(events)
            if event["chat_id"] != owner_chat_id:
                notify_once(event["chat_id"], "Этот экземпляр MusicBot занят.")
                continue
            if not screen.accepts(event):
                continue
            text = event["text"]
            if event["message_id"] is not None:

                screen.delete(event["message_id"])
            if text in ("/cancel", "/start"):
                raise Cancelled(text)
            if text == "/close":
                stop(owner_chat_id, event["offset"])
                raise Cancelled(text)
            if text == "/resend" and resend:
                if resend():
                    reply = "Запросил код повторно. Введите новый код."
                else:
                    reply = (
                        "Сейчас Яндекс не даёт отправить код повторно. "
                        "Подождите немного и нажмите ещё раз или введите код."
                    )
                screen.show(reply, markup)
                continue
            if event["message_id"] is None or text in (
                "/login",
                "/help",
                "/status",
                "/resend",
            ):
                continue
            screen.show("Проверяю…")
            return text

    for event in events:
        chat_id, text = event["chat_id"], event["text"].strip()
        button = event["message_id"] is None
        if screen is None:
            if button:
                continue
            if text not in ("/start", "/help", "/login", "/status"):
                notify_once(chat_id, "Отправьте /start, чтобы начать.")
                continue
            screen = ChatScreen(chat_id)
        if screen.chat_id != chat_id:
            notify_once(
                chat_id, "Этот экземпляр MusicBot уже используется другим чатом."
            )
            continue
        if not screen.accepts(event):
            continue

        try:
            if not button:
                screen.delete(event["message_id"])
            if text == "/help" and authenticated:
                menu = playback_menu(player.paused) if player.current else None
                screen.show(f"{HELP}\n\n{PROMPT}", menu)
            elif text in ("/start", "/help", "/status", "/login"):
                authenticated = False
                screen.show("Проверяю вход…")
                player.tracks.clear()
                note = ""
                if text == "/help":
                    note = HELP + "\n\n"
                authenticated = auth.is_authenticated()
                # Проверка входа перезагружает страницу, музыка останавливается.
                player.current = None
                if text == "/login" and not authenticated:
                    if not auth.login(ask):
                        raise MusicError("Не удалось войти. Попробуйте ещё раз.")
                    # Даём Яндексу завершить вход до перехода на другую страницу.
                    try:
                        auth.page.wait_for_url(MUSIC_URL + "**", timeout=30_000)
                    except BrowserTimeout:
                        raise MusicError("Яндекс не подтвердил авторизацию.") from None
                    authenticated = auth.is_authenticated()
                    if not authenticated:
                        raise MusicError("Яндекс не подтвердил авторизацию.")
                if authenticated:
                    menu = playback_menu(player.paused) if player.current else None
                    screen.show(f"{note}Вы вошли в Яндекс Музыку.\n\n{PROMPT}", menu)
                else:
                    player.current = None
                    screen.show(f"{note}Вход не выполнен. Нажмите «Войти».", LOGIN_MENU)
            elif text == "/close":
                stop(chat_id, event["offset"])
                return
            elif text == "/cancel" and authenticated:
                player.tracks.clear()
                menu = playback_menu(player.paused) if player.current else None
                screen.show(PROMPT, menu)
            elif text.startswith("/"):
                screen.show(
                    "Неизвестная команда. Список команд — /help.", screen.markup
                )
            elif authenticated:
                try:
                    handle_track(screen, player, text, button=button)
                except AccessError:
                    authenticated = False
            else:
                screen.show("Сначала войдите в Яндекс Музыку.", LOGIN_MENU)
        except Cancelled as cancelled:
            if cancelled.command == "/close":
                return
            screen.show_notice("Вход отменён.", LOGIN_MENU)
        except (MusicError, BrowserError) as exc:
            reason = (
                str(exc)
                if isinstance(exc, MusicError)
                else "Не удалось открыть Яндекс Музыку."
            )
            markup = access_menu(exc) if isinstance(exc, AccessError) else LOGIN_MENU
            screen.show_notice(reason, markup)
        except TelegramError as exc:
            screen.clear()
            player.tracks.clear()
            print(f"Не удалось обновить чат: {exc}")


if __name__ == "__main__":
    raise SystemExit("Запускай проект командой `py -m src`.")
