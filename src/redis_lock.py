import uuid

from src.redis_client import redis_client


class RedisLock:
    def __init__(self, telegram_id: int, ttl: int = 60):
        self.key = f"browser_lock:{telegram_id}"
        self.ttl = ttl
        self.token = str(uuid.uuid4())

    def acquire(self) -> bool:
        print("Вызван acquire из redis_lock.py")
        print("Ключ перед захватом:", redis_client.get(self.key))
        print("TTL перед захватом:", redis_client.ttl(self.key))
        result = redis_client.set(
            self.key,
            self.token,
            nx=True,
            ex=self.ttl
        )

        print("Результат Redis SET:", repr(result))
        print("Тип результата:", type(result))

        return result is True

    def release(self) -> bool:
        script = """
        if redis.call('GET', KEYS[1]) == ARGV[1] then
            return redis.call('DEL', KEYS[1])
        else
            return 0
        end
        """

        result = redis_client.eval(
            script,
            1,
            self.key,
            self.token
        )

        return result == 1

    def renew(self) -> bool:
        script = """
        if redis.call('GET', KEYS[1]) == ARGV[1] then
            return redis.call('EXPIRE', KEYS[1], ARGV[2])
        else
            return 0
        end
        """

        result = redis_client.eval(
            script,
            1,
            self.key,
            self.token,
            self.ttl
        )

        return result == 1