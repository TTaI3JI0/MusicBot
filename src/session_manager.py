import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from src.redis_lock import RedisLock


class SessionManager:
    def __init__(self, telegram_id: int):
        self.telegram_id = telegram_id

        # Отдельная папка браузерного профиля для каждого пользователя
        self.user_data_dir = (
            Path(__file__).resolve().parent
            / "sessions"
            / str(telegram_id)
        )

        self.lock = RedisLock(telegram_id, ttl=300)

        self.playwright_manager = None
        self.playwright = None
        self.context = None
        self.page = None

        self.heartbeat_thread = None;
        self.heartbeat_stop = threading.Event();
        self.lock_lost = threading.Event();



        self.lock_acquired = False

    def start(self):
        # Сначала получаем блокировку
        if not self.lock.acquire():
            raise RuntimeError(
                f"Сессия пользователя {self.telegram_id} уже используется"
            )

        self.lock_acquired = True

        try:
            # Создаём папку профиля, если её ещё нет
            self.user_data_dir.mkdir(parents=True, exist_ok=True)

            # Запускаем Playwright
            self.playwright_manager = sync_playwright()
            self.playwright = self.playwright_manager.start()

            # Открываем браузер с постоянным профилем
            self.context = self.playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.user_data_dir),
                headless=False,
                slow_mo=50
            )

            # Получаем существующую страницу или создаём новую
            self.page = (
                self.context.pages[0]
                if self.context.pages
                else self.context.new_page()
            )
            self.heartbeat_thread = threading.Thread(
                target=self._heartbeat,
                daemon=True
            )

            self.heartbeat_thread.start()

            return self.page

        except Exception:
            self.close()
            raise

    def close(self):
        try:
            if self.heartbeat_thread:
                self.heartbeat_stop.set()
                self.heartbeat_thread.join()

            if self.context:
                self.context.close()
                self.context = None

        finally:
            try:
                if self.playwright:
                    self.playwright.stop()
                    self.playwright = None
                    self.playwright_manager = None

            finally:
                if self.lock_acquired:
                    self.lock.release()
                    self.lock_acquired = False

    def _heartbeat(self):
        while not self.heartbeat_stop.wait(100):
            if not self.lock.renew():
                self.lock_lost.set()
                break

    def check_lock(self):
        if self.lock_lost.is_set():
            raise RuntimeError("Redis Lock потерян")