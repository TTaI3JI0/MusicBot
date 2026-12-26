"""Проверка ввода и ответов Яндекса при входе."""

import re

from playwright.sync_api import Locator, Page

from src.music import TIMEOUT, MusicError

INPUT_ATTEMPTS = 3
ERRORS = '[role="alert"], [data-testid*="error"], [class*="Textinput-Hint_state_error"]'


def clean_phone(text: str) -> str:
    phone = re.sub(r"[\s().\-\u2010-\u2015\u2212]", "", text)
    if re.fullmatch(r"9[0-9]{9}", phone):
        return "+7" + phone
    if re.fullmatch(r"(?:8|\+?7)[0-9]{10}", phone):
        return "+7" + phone[-10:]
    if re.fullmatch(r"\+[1-689][0-9]{9,14}", phone):
        return phone
    raise ValueError("Проверьте номер. Например, 912 345-67-89 или +7 912 345-67-89.")


def clean_code(text: str) -> str:
    code = re.sub(r"[\s\-]", "", text)
    if not re.fullmatch(r"[0-9]{6}", code):
        raise ValueError("Код должен состоять ровно из 6 цифр.")
    return code


def clean_password(text: str) -> str:
    if not text.strip():
        raise ValueError("Пароль не может быть пустым.")
    return text


def type_phone(field: Locator, phone: str) -> None:
    """Заменяет номер в поле, учитывая уже подставленный префикс +7."""
    field.click(timeout=TIMEOUT)
    field.clear(timeout=TIMEOUT)
    prefix = re.sub(r"\D", "", field.input_value(timeout=TIMEOUT))
    if prefix == "7" and phone.startswith("+7"):
        field.press("End", timeout=TIMEOUT)
        field.press_sequentially(phone[2:], timeout=TIMEOUT)
    else:
        field.press_sequentially(phone, timeout=TIMEOUT)

    def matches() -> bool:
        value = field.input_value(timeout=TIMEOUT)
        return re.sub(r"\D", "", value) == phone.lstrip("+")

    if not matches():
        field.fill(phone, timeout=TIMEOUT)
        if not matches():
            raise MusicError("Не удалось заполнить номер целиком. Вход не отправлен.")


def clear_code(page: Page) -> None:
    """Стирает прошлый код, начиная с последней ячейки."""
    segments = page.get_by_test_id("code-field-segment")
    count = segments.count()
    segments.last.click()
    for _ in range(count + 1):
        page.keyboard.press("Backspace")


def page_error(page: Page) -> str:
    texts = page.locator(ERRORS).filter(visible=True).all_inner_texts()
    return " ".join(t.strip() for t in texts if t.strip())[:200]


def wait_answer(page: Page, accepted, still_here=None) -> str | None:
    """Ждёт реакции Яндекса. None значит принято, иначе текст ошибки."""
    for tick in range(30):
        if accepted():
            return None
        # Первые 3 секунды старую ошибку на странице не учитываем
        if tick >= 6 and (error := page_error(page)):
            return error
        page.wait_for_timeout(500)
    if still_here and not still_here():
        return None
    return "Яндекс не перешёл к следующему шагу."


def enter(ask, prompt: str, clean, submit, check) -> bool:
    """Спрашивает значение, пока его не примут. False: не удалось отправить."""
    note = ""
    rejected = 0
    while rejected < INPUT_ATTEMPTS:
        try:
            value = clean(ask(note + prompt))
        except ValueError as invalid:
            note = f"{invalid}\n\n"
            continue
        if not submit(value, rejected > 0):
            return False
        error = check()
        if error is None:
            return True
        rejected += 1
        note = (
            f"Не принято: {error}\nОсталось попыток: {INPUT_ATTEMPTS - rejected}\n\n"
        )
    raise MusicError("Слишком много неудачных попыток. Начните вход заново.")
