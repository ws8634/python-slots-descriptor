import time
import asyncio
import threading
import os
import shutil
from pathlib import Path
from datetime import datetime

from cache import (
    LRUCache,
    DiskCache,
    MultiLevelCache,
    cached,
    CacheDecorator,
    AsyncCache,
    create_memory_cache,
    create_disk_cache,
    create_multi_level_cache,
    CacheStats
)
from lazy import (
    LazyObject,
    LazyProperty,
    lazy_property,
    lazy_class,
    DeferredCallable,
    defer,
    DependencyInjector
)
from serializers import (
    JSONSerializer,
    PickleSerializer,
    Base64Serializer,
    get_serializer
)


DEMO_CACHE_DIR = Path("./demo_cache")


class Logger:
    def __init__(self):
        self.indent = 0

    def log(self, message: str, level: str = "INFO"):
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        indent_str = "  " * self.indent
        print(f"[{timestamp}] [{level:5s}] {indent_str}{message}")

    def section(self, title: str):
        self.log("=" * 60)
        self.log(f" {title}")
        self.log("=" * 60)

    def sub_section(self, title: str):
        self.log("-" * 40)
        self.log(f" {title}")
        self.log("-" * 40)


logger = Logger()


class PickleDemoClass:
    def __init__(self, x):
        self.x = x

    def __repr__(self):
        return f"PickleDemoClass(x={self.x})"


def demo_serializers():
    logger.section("1. 缓存序列化器演示 (serializers.py)")

    logger.sub_section("1.1 JSON Serializer")
    json_serializer = JSONSerializer(indent=2)
    test_data = {
        "name": "test",
        "value": 123,
        "list_data": [1, 2, 3],
        "nested": {"key": "value"},
        "timestamp": datetime.now()
    }
    logger.log(f"原始数据: {test_data}")

    serialized = json_serializer.serialize(test_data)
    logger.log(f"JSON 序列化后 (bytes长度: {len(serialized)}):")
    print(serialized.decode("utf-8"))

    deserialized = json_serializer.deserialize(serialized)
    logger.log(f"反序列化后: {deserialized}")

    logger.sub_section("1.2 Pickle Serializer")
    pickle_serializer = PickleSerializer()

    obj = PickleDemoClass(42)
    logger.log(f"原始对象: {obj}")

    pickled = pickle_serializer.serialize(obj)
    logger.log(f"Pickle 序列化后 (bytes长度: {len(pickled)})")

    unpickled = pickle_serializer.deserialize(pickled)
    logger.log(f"反序列化后: {unpickled}")

    logger.sub_section("1.3 Base64 Serializer")
    base64_serializer = Base64Serializer(JSONSerializer())
    data = {"test": "value"}
    encoded = base64_serializer.serialize(data)
    logger.log(f"Base64 编码后: {encoded[:50]}...")
    decoded = base64_serializer.deserialize(encoded)
    logger.log(f"解码后: {decoded}")

    logger.sub_section("1.4 工厂函数 get_serializer")
    for fmt in ["json", "pickle", "base64", "base64_json"]:
        serializer = get_serializer(fmt)
        logger.log(f"格式 '{fmt}' -> {serializer.format_name}")


def demo_lazy_loading():
    logger.section("2. 懒加载演示 (lazy.py)")

    logger.sub_section("2.1 LazyObject 懒加载对象")

    init_count = [0]

    class HeavyResource:
        def __init__(self, name: str):
            init_count[0] += 1
            self.name = name
            self.created_at = time.time()
            logger.log(f"  [HeavyResource] 初始化 '{name}' (计数: {init_count[0]})")
            time.sleep(0.1)

        def process(self, data: str) -> str:
            return f"{self.name}: {data.upper()}"

        def __repr__(self):
            return f"HeavyResource({self.name})"

    logger.log("创建 LazyObject 包装器...")
    lazy_resource = LazyObject(HeavyResource, "database_connection")
    logger.log(f"LazyObject 创建完成, 初始化状态: {lazy_resource.is_initialized}")

    logger.log("首次访问属性...")
    result = lazy_resource.process("hello")
    logger.log(f"执行结果: {result}")
    logger.log(f"初始化状态: {lazy_resource.is_initialized}")

    logger.log("再次访问 (应使用已初始化的实例)...")
    result2 = lazy_resource.process("world")
    logger.log(f"执行结果: {result2}")
    logger.log(f"初始化计数保持: {init_count[0]} (应为 1)")

    logger.sub_section("2.2 LazyProperty 懒加载属性")

    class UserProfile:
        def __init__(self, user_id: int):
            self.user_id = user_id
            self._db_access_count = 0
            logger.log(f"[UserProfile] 创建用户 {user_id} 的配置文件对象")

        @lazy_property
        def full_profile(self) -> dict:
            self._db_access_count += 1
            logger.log(f"  [UserProfile] 从数据库加载用户 {self.user_id} 的完整配置 (第 {self._db_access_count} 次)")
            time.sleep(0.1)
            return {
                "user_id": self.user_id,
                "name": f"User_{self.user_id}",
                "email": f"user{self.user_id}@example.com",
                "settings": {"theme": "dark", "notifications": True}
            }

        @lazy_property
        def expensive_calculation(self) -> int:
            logger.log("  [UserProfile] 执行昂贵计算...")
            time.sleep(0.1)
            return sum(i * i for i in range(1000))

    user = UserProfile(123)
    logger.log("UserProfile 实例创建完成")

    logger.log("首次访问 full_profile...")
    profile1 = user.full_profile
    logger.log(f"获取到: {profile1}")

    logger.log("再次访问 full_profile...")
    profile2 = user.full_profile
    logger.log(f"获取到: {profile2}")
    logger.log(f"两次访问是否为同一对象: {profile1 is profile2}")

    logger.log(f"数据库访问计数: {user._db_access_count} (应为 1)")

    logger.sub_section("2.3 lazy_class 类装饰器")

    @lazy_class
    class ExpensiveService:
        def __init__(self, config: dict):
            self.config = config
            logger.log(f"  [ExpensiveService] 初始化，配置: {config}")
            time.sleep(0.1)

        def do_work(self, task: str) -> str:
            return f"处理任务: {task}"

    logger.log("创建 ExpensiveService 实例 (使用 @lazy_class)...")
    service = ExpensiveService({"timeout": 30, "retries": 3})
    logger.log(f"实例创建后状态: is_initialized = {service.is_initialized}")

    logger.log("调用 do_work 方法...")
    result = service.do_work("test_task")
    logger.log(f"执行结果: {result}")
    logger.log(f"执行后状态: is_initialized = {service.is_initialized}")

    logger.sub_section("2.4 DeferredCallable 延迟执行")

    def expensive_operation(x: int, y: int) -> int:
        logger.log(f"  [expensive_operation] 执行 {x} + {y}")
        time.sleep(0.1)
        return x + y

    logger.log("创建 DeferredCallable...")
    deferred = defer(expensive_operation, 10, 20)
    logger.log(f"是否已执行: {deferred.is_executed}")

    logger.log("调用 execute()...")
    result1 = deferred.execute()
    logger.log(f"执行结果: {result1}")

    logger.log("再次调用 execute()...")
    result2 = deferred.execute()
    logger.log(f"结果: {result2} (使用缓存)")
    logger.log(f"两次结果相同: {result1 == result2}")

    logger.sub_section("2.5 DependencyInjector 依赖注入容器")

    injector = DependencyInjector()

    class DatabaseConnection:
        def __init__(self, db_name: str):
            self.db_name = db_name
            logger.log(f"  [DatabaseConnection] 连接到 {db_name}")

        def query(self, sql: str) -> list:
            return [{"id": 1, "sql": sql}]

    class ApiClient:
        def __init__(self, base_url: str, api_key: str):
            self.base_url = base_url
            self.api_key = api_key
            logger.log(f"  [ApiClient] 初始化客户端 {base_url}")

        def fetch_data(self) -> dict:
            return {"data": "from_api"}

    logger.log("注册服务到依赖注入容器...")
    injector.register_factory("db", DatabaseConnection, "main_database", lazy=True)
    injector.register_factory("api", ApiClient, "https://api.example.com", "secret_key", lazy=True)

    logger.log(f"注册后 - db 初始化: {injector.is_initialized('db')}")
    logger.log(f"注册后 - api 初始化: {injector.is_initialized('api')}")

    logger.log("首次获取 db 服务...")
    db = injector["db"]
    logger.log(f"db 初始化状态: {injector.is_initialized('db')}")
    logger.log(f"api 初始化状态: {injector.is_initialized('api')} (仍未初始化)")

    logger.log(f"已初始化的服务: {list(injector.get_all_initialized().keys())}")


def demo_cache_basic():
    logger.section("3. 基础缓存演示 (cache.py)")

    logger.sub_section("3.1 LRUCache 内存缓存")

    cache = LRUCache(maxsize=5, default_ttl=60)

    logger.log(f"缓存大小限制: {cache.maxsize}")
    logger.log(f"当前大小: {cache.size()}")

    logger.log("添加数据...")
    for i in range(5):
        cache.set(f"key_{i}", f"value_{i}")
        logger.log(f"  set(key_{i}, value_{i}) -> 大小: {cache.size()}")

    logger.log(f"当前缓存键: {cache.keys()}")

    logger.log("超出容量添加新数据 (触发 LRU 淘汰)...")
    cache.set("key_5", "value_5")
    logger.log(f"  set(key_5, value_5) -> 大小: {cache.size()}")
    logger.log(f"当前缓存键: {cache.keys()}")
    logger.log(f"key_0 是否存在: {cache.exists('key_0')} (应已被淘汰)")

    logger.log("访问 key_1 (将其移到最近使用位置)...")
    val = cache.get("key_1")
    logger.log(f"  get(key_1) = {val}")

    logger.log("添加 key_6...")
    cache.set("key_6", "value_6")
    logger.log(f"当前缓存键: {cache.keys()} (key_2 应被淘汰而非 key_1)")

    logger.sub_section("3.2 缓存过期策略")

    ttl_cache = LRUCache(maxsize=100, default_ttl=None)

    logger.log("设置 1 秒过期的数据...")
    ttl_cache.set("expire_1s", "will_expire", ttl=1)
    ttl_cache.set("no_expire", "never_expires", ttl=None)

    logger.log(f"立即获取 expire_1s: {ttl_cache.get('expire_1s')}")
    logger.log(f"expire_1s 的 TTL: {ttl_cache.ttl('expire_1s'):.2f}s")
    logger.log(f"no_expire 的 TTL: {ttl_cache.ttl('no_expire')} (None = 永不过期)")

    logger.log("等待 1.1 秒让数据过期...")
    time.sleep(1.1)

    logger.log(f"过期后获取 expire_1s: {ttl_cache.get('expire_1s')} (应为 None)")
    logger.log(f"过期后获取 no_expire: {ttl_cache.get('no_expire')} (应仍存在)")

    stats = ttl_cache.stats()
    logger.log(f"过期统计: expirations={stats.expirations}, hits={stats.hits}, misses={stats.misses}")

    logger.sub_section("3.3 批量操作")

    batch_cache = LRUCache(maxsize=100)

    logger.log("批量设置数据...")
    result = batch_cache.set_many({
        "a": 1,
        "b": 2,
        "c": 3,
        "d": 4
    })
    logger.log(f"成功设置 {result} 条")

    logger.log("批量获取数据...")
    values = batch_cache.get_many(["a", "c", "e", "b"])
    logger.log(f"获取结果: {values}")

    logger.log("批量删除数据...")
    deleted = batch_cache.delete_many(["a", "c", "nonexistent"])
    logger.log(f"成功删除 {deleted} 条")
    logger.log(f"剩余键: {batch_cache.keys()}")


def demo_cache_decorator():
    logger.section("4. 缓存装饰器演示")

    logger.sub_section("4.1 同步函数缓存")

    call_count = [0]

    @cached(ttl=60, maxsize=100)
    def expensive_computation(x: int, y: int) -> int:
        call_count[0] += 1
        logger.log(f"  [expensive_computation] 计算 {x} + {y} (第 {call_count[0]} 次执行)")
        time.sleep(0.1)
        return x + y

    logger.log("首次调用 expensive_computation(1, 2)...")
    result1 = expensive_computation(1, 2)
    logger.log(f"结果: {result1}, 执行次数: {call_count[0]}")

    logger.log("再次调用 expensive_computation(1, 2)...")
    result2 = expensive_computation(1, 2)
    logger.log(f"结果: {result2}, 执行次数: {call_count[0]} (未增加 - 使用缓存)")

    logger.log("调用 expensive_computation(3, 4)...")
    result3 = expensive_computation(3, 4)
    logger.log(f"结果: {result3}, 执行次数: {call_count[0]} (增加 - 新参数)")

    logger.sub_section("4.2 可配置的缓存装饰器类")

    calc_count = [0]

    def calculate(x: int) -> int:
        calc_count[0] += 1
        logger.log(f"  [calculate] 计算 {x} * 2 (第 {calc_count[0]} 次)")
        return x * 2

    decorator = CacheDecorator(ttl=30)
    cached_calc = decorator(calculate)

    logger.log("调用 cached_calc(5)...")
    r1 = cached_calc(5)
    logger.log(f"结果: {r1}")

    logger.log("调用 cached_calc(5)...")
    r2 = cached_calc(5)
    logger.log(f"结果: {r2}")

    logger.log("手动使缓存失效...")
    invalidated = decorator.invalidate(calculate, 5)
    logger.log(f"失效操作: {invalidated}")

    logger.log("再次调用 cached_calc(5)...")
    r3 = cached_calc(5)
    logger.log(f"结果: {r3}, 执行次数: {calc_count[0]} (应增加)")

    stats = decorator.stats()
    logger.log(f"统计信息: hits={stats.hits}, misses={stats.misses}, hit_rate={stats.hit_rate:.2%}")


async def demo_async_cache():
    logger.section("5. 异步缓存演示")

    logger.sub_section("5.1 异步函数缓存装饰器")

    async_call_count = [0]

    @cached(ttl=60)
    async def async_expensive_op(x: int) -> int:
        async_call_count[0] += 1
        logger.log(f"  [async_expensive_op] 异步计算 {x} ** 2 (第 {async_call_count[0]} 次)")
        await asyncio.sleep(0.1)
        return x * x

    logger.log("首次调用 async_expensive_op(10)...")
    r1 = await async_expensive_op(10)
    logger.log(f"结果: {r1}, 执行次数: {async_call_count[0]}")

    logger.log("再次调用 async_expensive_op(10)...")
    r2 = await async_expensive_op(10)
    logger.log(f"结果: {r2}, 执行次数: {async_call_count[0]} (使用缓存)")

    logger.sub_section("5.2 AsyncCache 异步安全包装器")

    async_cache = AsyncCache(maxsize=100)

    logger.log("异步设置缓存...")
    await async_cache.set("async_key", "async_value")
    logger.log(f"设置完成, 大小: {await async_cache.size()}")

    logger.log("异步获取缓存...")
    value = await async_cache.get("async_key")
    logger.log(f"获取到: {value}")

    logger.log("检查存在性...")
    exists = await async_cache.exists("async_key")
    logger.log(f"存在: {exists}")


def demo_disk_cache():
    logger.section("6. 磁盘缓存演示")

    cache_dir = DEMO_CACHE_DIR
    if cache_dir.exists():
        shutil.rmtree(cache_dir)

    logger.sub_section("6.1 DiskCache 基本操作")

    disk_cache = DiskCache(
        cache_dir=cache_dir,
        maxsize=100,
        serializer="pickle"
    )

    logger.log(f"缓存目录: {disk_cache.cache_dir.absolute()}")

    logger.log("设置数据到磁盘缓存...")
    disk_cache.set("user_1", {"name": "Alice", "age": 30})
    disk_cache.set("user_2", {"name": "Bob", "age": 25})

    logger.log(f"缓存大小: {disk_cache.size()}")
    logger.log(f"缓存键: {disk_cache.keys()}")

    logger.log("从磁盘缓存获取...")
    user1 = disk_cache.get("user_1")
    logger.log(f"user_1: {user1}")

    logger.sub_section("6.2 JSON 序列化磁盘缓存")

    json_cache_dir = cache_dir / "json_cache"
    json_cache = DiskCache(
        cache_dir=json_cache_dir,
        maxsize=100,
        serializer="json"
    )

    test_data = {
        "timestamp": datetime.now(),
        "list": [1, 2, 3],
        "nested": {"a": "b"}
    }

    logger.log(f"设置数据 (JSON 序列化): {test_data}")
    json_cache.set("test_data", test_data)

    loaded = json_cache.get("test_data")
    logger.log(f"加载数据: {loaded}")

    logger.sub_section("6.3 磁盘缓存持久化")

    logger.log("关闭磁盘缓存...")
    disk_cache.close()
    json_cache.close()

    logger.log("重新打开磁盘缓存验证持久化...")
    new_cache = DiskCache(
        cache_dir=cache_dir,
        maxsize=100,
        serializer="pickle"
    )

    logger.log(f"重新加载后缓存键: {new_cache.keys()}")
    logger.log(f"重新加载后 user_2: {new_cache.get('user_2')}")

    new_cache.close()


def demo_multi_level_cache():
    logger.section("7. 多级缓存演示")

    cache_dir = DEMO_CACHE_DIR / "multi_level"
    if cache_dir.exists():
        shutil.rmtree(cache_dir)

    logger.sub_section("7.1 创建多级缓存 (内存 + 磁盘)")

    multi_cache = create_multi_level_cache(
        memory_maxsize=5,
        disk_dir=cache_dir,
        disk_maxsize=100,
        default_ttl=60
    )

    logger.log("多级缓存已创建: 内存层(容量5) + 磁盘层(容量100)")

    logger.sub_section("7.2 多级缓存数据流动")

    logger.log("添加 10 条数据 (超过内存容量)...")
    for i in range(10):
        multi_cache.set(f"data_{i}", f"value_{i}")
        logger.log(f"  set(data_{i})")

    logger.log("检查内存层和磁盘层...")
    levels = multi_cache._levels
    logger.log(f"内存层大小: {levels[0].size()}")
    logger.log(f"磁盘层大小: {levels[1].size()}")

    logger.log("获取 data_0 (不在内存中，但在磁盘中)...")
    value = multi_cache.get("data_0")
    logger.log(f"获取结果: {value}")
    logger.log(f"获取后内存层大小: {levels[0].size()} (data_0 应已提升到内存)")

    logger.log("获取 data_0 再次 (应命中内存)...")
    value2 = multi_cache.get("data_0")
    logger.log(f"获取结果: {value2}")

    stats = multi_cache.stats()
    logger.log(f"多级缓存统计: hits={stats.hits}, misses={stats.misses}, hit_rate={stats.hit_rate:.2%}")

    multi_cache.close()


def demo_cache_monitoring():
    logger.section("8. 缓存监控演示")

    logger.sub_section("8.1 缓存统计信息")

    cache = LRUCache(maxsize=100)

    logger.log("执行一系列缓存操作...")

    for i in range(10):
        cache.set(f"key_{i}", f"value_{i}")

    for i in range(15):
        cache.get(f"key_{i}")

    cache.delete("key_5")
    cache.delete("key_100")

    cache.set("expired", "will_expire", ttl=0.1)
    time.sleep(0.15)
    cache.get("expired")

    stats = cache.stats()
    logger.log("=" * 40)
    logger.log("缓存统计信息:")
    logger.log(f"  命中次数 (hits): {stats.hits}")
    logger.log(f"  未命中次数 (misses): {stats.misses}")
    logger.log(f"  淘汰次数 (evictions): {stats.evictions}")
    logger.log(f"  过期次数 (expirations): {stats.expirations}")
    logger.log(f"  设置次数 (sets): {stats.sets}")
    logger.log(f"  删除次数 (deletes): {stats.deletes}")
    logger.log(f"  总访问次数: {stats.total_accesses}")
    logger.log(f"  命中率: {stats.hit_rate:.2%}")
    logger.log("=" * 40)

    logger.sub_section("8.2 重置统计")

    logger.log("重置统计信息...")
    cache.reset_stats()
    new_stats = cache.stats()
    logger.log(f"重置后统计: hits={new_stats.hits}, misses={new_stats.misses}")


def demo_thread_safety():
    logger.section("9. 并发安全测试")

    logger.sub_section("9.1 多线程缓存访问")

    cache = LRUCache(maxsize=1000, thread_safe=True)
    thread_count = 50
    operations_per_thread = 100
    errors = []

    def worker(thread_id: int):
        try:
            for i in range(operations_per_thread):
                key = f"thread_{thread_id}_key_{i}"
                value = f"value_{thread_id}_{i}"

                cache.set(key, value)
                read_value = cache.get(key)

                if read_value != value:
                    errors.append(f"线程 {thread_id}: 期望值 {value}, 实际值 {read_value}")
        except Exception as e:
            errors.append(f"线程 {thread_id}: 异常 {e}")

    logger.log(f"启动 {thread_count} 个线程，每个线程执行 {operations_per_thread} 次操作...")

    threads = []
    start_time = time.time()

    for i in range(thread_count):
        t = threading.Thread(target=worker, args=(i,))
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    elapsed = time.time() - start_time
    total_ops = thread_count * operations_per_thread

    logger.log(f"所有线程完成，耗时 {elapsed:.3f} 秒")
    logger.log(f"总操作数: {total_ops}")
    logger.log(f"吞吐量: {total_ops / elapsed:.0f} ops/秒")
    logger.log(f"错误数: {len(errors)}")

    if errors:
        for err in errors[:10]:
            logger.log(f"  错误: {err}", level="ERROR")
    else:
        logger.log("✓ 所有操作成功完成，线程安全验证通过")

    stats = cache.stats()
    logger.log(f"缓存统计: hits={stats.hits}, sets={stats.sets}")

    logger.sub_section("9.2 懒加载线程安全测试")

    init_count = [0]
    init_lock = threading.Lock()

    class SharedResource:
        def __init__(self):
            with init_lock:
                init_count[0] += 1
                time.sleep(0.01)

    lazy_obj = LazyObject(SharedResource, thread_safe=True)

    def lazy_worker():
        _ = lazy_obj.instance

    logger.log("测试 LazyObject 的线程安全初始化...")
    init_count[0] = 0

    threads = [threading.Thread(target=lazy_worker) for _ in range(100)]

    for t in threads:
        t.start()
    for t in threads:
        t.join()

    logger.log(f"初始化计数: {init_count[0]} (应为 1)")
    logger.log(f"是否为单例: {init_count[0] == 1}")

    if init_count[0] == 1:
        logger.log("✓ LazyObject 线程安全验证通过")
    else:
        logger.log("✗ LazyObject 线程安全验证失败", level="ERROR")


async def run_all_demos():
    demo_serializers()
    demo_lazy_loading()
    demo_cache_basic()
    demo_cache_decorator()
    await demo_async_cache()
    demo_disk_cache()
    demo_multi_level_cache()
    demo_cache_monitoring()
    demo_thread_safety()

    logger.section("演示完成")
    logger.log("所有功能演示已完成！")

    if DEMO_CACHE_DIR.exists():
        shutil.rmtree(DEMO_CACHE_DIR)
        logger.log(f"已清理临时缓存目录: {DEMO_CACHE_DIR}")


def main():
    logger.section("Python 缓存与懒加载工具库演示")
    logger.log(f"演示开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.log("=" * 60)

    asyncio.run(run_all_demos())


if __name__ == "__main__":
    main()
