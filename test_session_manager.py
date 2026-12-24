from src.session_manager import SessionManager
from src.auth import AuthManager

manager = SessionManager(123456789)

try:
    page = manager.start()

    auth = AuthManager(page)

    if auth.is_authenticated():
        print("Пользователь авторизован")
    else:
        print("Требуется авторизация")
        auth.login()

    page.goto("https://music.yandex.ru/")

    input("Браузер открыт. Нажми Enter для проверки...")

    manager.check_lock()

except RuntimeError as error:
    print(f"Ошибка сессии: {error}")

finally:
    manager.close()
    print("Сессия закрыта")