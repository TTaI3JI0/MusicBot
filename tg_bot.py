"""
Учебный Telegram-бот с регистрацией.
Запуск: py tg_bot.py
Сценарий:
1. Нажать «Начать».
2. Ввести российский мобильный номер.
3. Ввести демонстрационный шестизначный код (он показывается в чате).
4. Придумать пароль без требований к сложности.
5. Номер и хеш пароля сохраняются в users.sqlite3.
"""

import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
import urllib.error
import urllib.request
from pathlib import Path

TOKEN = ""
DB_PATH = Path(__file__).with_name("users.sqlite3")
sessions = {}


def api(method, **params):
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data=json.dumps(params).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {error.code}: {details}") from error

    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Ошибка Telegram API"))
    return result["result"]


def keyboard(button_text, callback_data):
    return {
        "inline_keyboard": [
            [{"text": button_text, "callback_data": callback_data}]
        ]
    }


def show_screen(chat_id, text, markup=None, message_id=None):
    if message_id is not None:
        try:
            api(
                "editMessageText",
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=markup or {"inline_keyboard": []},
            )
            return message_id
        except Exception:
            try:
                api(
                    "editMessageReplyMarkup",
                    chat_id=chat_id,
                    message_id=message_id,
                    reply_markup=markup or {"inline_keyboard": []},
                )
                return message_id
            except Exception:
                pass

    sent = api("sendMessage", chat_id=chat_id, text=text, reply_markup=markup)
    return sent["message_id"]


def answer_callback(callback_id):
    try:
        api("answerCallbackQuery", callback_query_id=callback_id)
    except Exception:
        pass


def init_db(db):
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            uid INTEGER PRIMARY KEY,
            phone TEXT UNIQUE NOT NULL,
            salt BLOB NOT NULL,
            password_hash BLOB NOT NULL
        )
        """
    )
    db.commit()


def normalize_phone(value):
    phone = re.sub(r"[\s()\-]", "", value.strip())

    if phone.startswith("+7"):
        phone = phone[2:]
    elif phone.startswith("8") and len(phone) == 11:
        phone = phone[1:]
    elif phone.startswith("7") and len(phone) == 11:
        phone = phone[1:]

    return phone if re.fullmatch(r"9\d{9}", phone) else None


def start_registration(uid, message_id=None):
    sessions[uid] = {
        "step": "phone",
        "until": time.monotonic() + 600,
        "message_id": message_id,
    }
    return (
        "Начинаем!\n\n"
        "Введи российский мобильный номер.\n"
        "Например: 9123456789 или +7 912 345-67-89",
        keyboard("Отменить", "cancel"),
    )


def update_session_screen(uid, text, markup=None):
    session = sessions.get(uid)
    message_id = session.get("message_id") if session else None
    new_id = show_screen(uid, text, markup, message_id)
    if session is not None:
        session["message_id"] = new_id


def register(db, uid, msg):
    now = time.monotonic()
    session = sessions.get(uid)

    if not session:
        return "Нажми «Начать», чтобы пройти авторизацию.", keyboard("Начать", "start")

    if now >= session["until"]:
        sessions.pop(uid, None)
        return "Время вышло. Нажми «Начать» и попробуй ещё раз.", keyboard("Начать", "start")

    if session["step"] == "phone":
        phone = normalize_phone(msg)
        if phone is None:
            return (
                "Неверный формат номера.\n"
                "Введи российский мобильный номер: 10 цифр, первая — 9.",
                keyboard("Отменить", "cancel"),
            )

        code = f"{secrets.randbelow(1_000_000):06d}"
        session.update({
            "step": "code",
            "phone": phone,
            "code": code,
            "attempts_left": 3,
            "until": now + 180,
        })
        return (
            f"Номер принят.\n\nДемонстрационный код: {code}\n\nВведи эти 6 цифр.",
            keyboard("Отменить", "cancel"),
        )

    if session["step"] == "code":
        if not re.fullmatch(r"\d{6}", msg):
            return "Код должен состоять ровно из 6 цифр. Попробуй ещё раз.", keyboard("Отменить", "cancel")

        if msg != session["code"]:
            session["attempts_left"] -= 1
            if session["attempts_left"] <= 0:
                sessions.pop(uid, None)
                return "Попытки закончились. Нажми «Начать», чтобы повторить.", keyboard("Начать", "start")
            return f"Неверный код. Осталось попыток: {session['attempts_left']}.", keyboard("Отменить", "cancel")

        session.pop("code", None)
        session.update({"step": "password", "until": now + 300})
        return "Код принят!\n\nТеперь введи пароль и отправь его сообщением.", keyboard("Отменить", "cancel")

    if session["step"] == "password":
        if not msg.strip():
            return "Пароль не может быть пустым. Введи пароль ещё раз.", keyboard("Отменить", "cancel")

        salt = secrets.token_bytes(16)
        password_hash = hashlib.pbkdf2_hmac(
            "sha256", msg.encode("utf-8"), salt, 600_000
        )

        with db:
            db.execute(
                """
                INSERT INTO users (uid, phone, salt, password_hash)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(uid) DO UPDATE SET
                    phone = excluded.phone,
                    salt = excluded.salt,
                    password_hash = excluded.password_hash
                """,
                (uid, session["phone"], salt, password_hash),
            )

        sessions.pop(uid, None)
        return (
            "Готово! Данные сохранены.\n\n"
            "Чтобы пройти регистрацию ещё раз, нажми кнопку ниже.",
            keyboard("Начать заново", "restart"),
        )

    return "Нажми «Начать», чтобы пройти авторизацию.", keyboard("Начать", "start")


def delete_user_message(uid, message_id):
    try:
        api("deleteMessage", chat_id=uid, message_id=message_id)
    except Exception:
        pass


def handle_message(db, message):
    if message["chat"]["type"] != "private":
        return

    uid = message["chat"]["id"]
    msg = message.get("text", "")
    if not msg:
        return

    if msg.startswith("/start"):
        old = sessions.get(uid)
        message_id = old.get("message_id") if old else None
        text, markup = start_registration(uid, message_id)
        update_session_screen(uid, text, markup)
        return

    if msg == "/cancel":
        session = sessions.pop(uid, None)
        message_id = session.get("message_id") if session else None
        show_screen(uid, "Авторизация отменена. Нажми «Начать», если захочешь повторить.", keyboard("Начать", "start"), message_id)
        return

    reply, markup = register(db, uid, msg)
    delete_user_message(uid, message["message_id"])

    session = sessions.get(uid)
    message_id = session.get("message_id") if session else None
    new_id = show_screen(uid, reply, markup, message_id)
    if session is not None:
        session["message_id"] = new_id


def handle_callback(db, callback):
    answer_callback(callback["id"])
    message = callback.get("message")
    if not message or message["chat"]["type"] != "private":
        return

    uid = message["chat"]["id"]
    message_id = message["message_id"]
    action = callback.get("data", "")

    if action in ("start", "restart"):
        text, markup = start_registration(uid, message_id)
        update_session_screen(uid, text, markup)
    elif action == "cancel":
        sessions.pop(uid, None)
        show_screen(
            uid,
            "Авторизация отменена. Нажми «Начать», если захочешь повторить.",
            keyboard("Начать", "start"),
            message_id,
        )


def main():
    global TOKEN
    TOKEN = (os.getenv("BOT_TOKEN") or input("Токен от @BotFather: ")).strip()

    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", TOKEN):
        raise SystemExit("Неверный формат токена.")

    db = sqlite3.connect(DB_PATH)
    init_db(db)

    api("deleteWebhook", drop_pending_updates=False)
    offset = 0
    print("Бот запущен. Для остановки нажми Ctrl+C.")

    try:
        while True:
            try:
                updates = api(
                    "getUpdates",
                    offset=offset,
                    timeout=25,
                    allowed_updates=["message", "callback_query"],
                )
                for update in updates:
                    offset = update["update_id"] + 1
                    if "message" in update:
                        handle_message(db, update["message"])
                    elif "callback_query" in update:
                        handle_callback(db, update["callback_query"])

                now = time.monotonic()
                for uid in list(sessions):
                    if sessions[uid]["until"] <= now:
                        session = sessions.pop(uid)
                        mid = session.get("message_id")
                        if mid:
                            show_screen(
                                uid,
                                "Время регистрации истекло. Нажми «Начать», чтобы повторить.",
                                keyboard("Начать", "start"),
                                mid,
                            )

            except urllib.error.HTTPError as error:
                details = error.read().decode("utf-8", errors="replace")
                print(f"Ошибка Telegram API: HTTP {error.code}: {details}")
                if error.code in (401, 409):
                    raise SystemExit("Проверь токен и убедись, что запущена только одна копия бота.")
                time.sleep(5)
            except RuntimeError as error:
                print(f"Ошибка Telegram API: {error}")
                time.sleep(5)
            except (urllib.error.URLError, TimeoutError, OSError) as error:
                print(f"Ошибка соединения: {error}")
                time.sleep(5)

    except KeyboardInterrupt:
        print("\nБот остановлен.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
