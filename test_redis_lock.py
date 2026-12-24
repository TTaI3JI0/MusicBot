from src.redis_lock import RedisLock

lock1 = RedisLock(123456789, ttl=10)
lock2 = RedisLock(123456789, ttl=10)

print("Первый захват:", lock1.acquire())
print("Второй захват:", lock2.acquire())

print("Продление первым:", lock1.renew())
print("Продление вторым:", lock2.renew())

print("Освобождение вторым:", lock2.release())
print("Освобождение первым:", lock1.release())

print("Повторный захват:", lock2.acquire())
print("Освобождение второй блокировки:", lock2.release())