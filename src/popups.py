"""Закрытие всплывающих предложений штатной кнопкой Яндекс Музыки."""

import re
from time import monotonic
from urllib.parse import urlsplit

from playwright.sync_api import Error as BrowserError
from playwright.sync_api import Frame, Locator, Page, TimeoutError

CLOSE = re.compile(
    r"^(?:закрыть(?:\s+(?:рекламу|окно|баннер|предложение|диалог|попап|модальное окно|всплывающее окно))?"
    r"|не сейчас|нет,?\s*спасибо|close(?: ad)?|dismiss|[×✕✖])$",
    re.IGNORECASE,
)
POPUP = (
    '[role="dialog"], [aria-modal="true"], dialog, [class*="popup" i], '
    '[class*="modal" i], [class*="promo" i], [class*="banner" i], '
    '[class*="overlay" i], [data-testid*="promo" i], [data-testid*="modal" i], [role="alertdialog"]'
)


def _buttons(frame: Frame) -> Locator:
    named = frame.get_by_role("button", name=CLOSE).or_(frame.get_by_title(CLOSE))
    labelled = frame.get_by_label(CLOSE)
    icons = frame.locator(POPUP).locator(
        'button[class*="close" i], [role="button"][class*="close" i], '
        '[data-testid*="close" i], button:has(use[href*="close" i])'
    )
    return named.or_(labelled).or_(icons).filter(visible=True)


def _close_one(page: Page) -> bool:
    for frame in page.frames:
        if any(
            s in frame.url.lower()
            for s in ("captcha", "passport.yandex.", "id.yandex.")
        ):
            continue
        try:
            for button in _buttons(frame).element_handles():
                # Обычный крестик в шапке, плеере или форме входа не трогаем.
                suitable = button.evaluate(
                    """(el, popup) => {
                        const container = el.parentElement?.closest(popup);
                        if (el.closest('form, header, nav, footer, [role="search"]') && !container)
                            return false;
                        const dialog = el.closest('[role="dialog"], [aria-modal="true"], dialog, form');
                        if ((dialog || container)?.querySelector(
                            'input[type=password],input[type=tel],input[autocomplete=one-time-code],'
                            + '[data-testid="text-field-input"],[data-testid="code-field-segment"]'))
                            return false;
                        if (container || window !== window.top) return true;
                        for (let p = el; p; p = p.parentElement)
                            if (getComputedStyle(p).position === 'fixed') return true;
                        return /реклам|баннер/i.test(el.getAttribute('aria-label') ||
                            el.title || el.innerText || '');
                    }""",
                    POPUP,
                )
                if not suitable or not button.is_enabled():
                    continue
                try:
                    button.click(timeout=850)
                    button.wait_for_element_state("hidden", timeout=900)
                    return True
                except TimeoutError:
                    continue
        except BrowserError as exc:
            # При закрытии реклама может убрать весь iframe или сменить страницу.
            if frame.is_detached() or page.is_closed():
                continue
            if "not attached" in str(exc) or "Execution context was destroyed" in str(
                exc
            ):
                return True
            raise
    return False


_closing: set[Page] = set()


def dismiss_promos(page: Page, *, wait_ms: int = 0) -> None:
    # Клик по крестику сам вызывает обработчик Playwright.
    if page in _closing:
        return
    _closing.add(page)
    try:
        _dismiss(page, wait_ms)
    finally:
        _closing.remove(page)


def _dismiss(page: Page, wait_ms: int) -> None:
    deadline = monotonic() + wait_ms / 1000
    closed = 0
    while not page.is_closed() and urlsplit(page.url).hostname == "music.yandex.ru":
        if _close_one(page):
            closed += 1
            if closed >= 3:
                return
            deadline = monotonic() + 0.15
        elif monotonic() >= deadline:
            return
        page.wait_for_timeout(100)


def watch_promos(page: Page) -> None:
    """Если окно появилось уже во время клика, Playwright повторит действие."""
    trigger = (
        _buttons(page.main_frame)
        .or_(
            page.locator(
                'iframe[title*="реклам" i]:visible, iframe[id*="adfox" i]:visible, '
                'iframe[src*="adfox" i]:visible, [role="dialog"] iframe:visible'
            )
        )
        .first
    )
    page.add_locator_handler(trigger, lambda: dismiss_promos(page), no_wait_after=True)
