import sys
import threading
import time
from datetime import datetime
from typing import Any

from descriptors import (
    LazyProperty,
    CachedProperty,
    ReadOnlyProperty,
    TypedProperty,
    ValidatedProperty,
    NotNullProperty,
    lazy_property,
    cached_property,
    read_only_property
)
from lazy_slots import (
    LazySlotsBase,
    LazySlotValue,
    lazy_value,
    ThreadSafeLazyObject,
    lazy_object
)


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


def demo_slots_memory():
    logger.section("1. __slots__ 内存优化对比")
    
    class RegularClass:
        def __init__(self, x: int, y: int, z: int):
            self.x = x
            self.y = y
            self.z = z
    
    class SlotsClass:
        __slots__ = ('x', 'y', 'z')
        
        def __init__(self, x: int, y: int, z: int):
            self.x = x
            self.y = y
            self.z = z
    
    class SlotsClassWithDict:
        __slots__ = ('x', 'y', 'z', '__dict__')
        
        def __init__(self, x: int, y: int, z: int):
            self.x = x
            self.y = y
            self.z = z
    
    logger.sub_section("1.1 单个实例内存占用")
    
    regular = RegularClass(1, 2, 3)
    slots_obj = SlotsClass(1, 2, 3)
    slots_with_dict = SlotsClassWithDict(1, 2, 3)
    
    logger.log(f"RegularClass 实例大小: {sys.getsizeof(regular)} 字节")
    logger.log(f"RegularClass __dict__ 大小: {sys.getsizeof(regular.__dict__)} 字节")
    logger.log(f"SlotsClass 实例大小: {sys.getsizeof(slots_obj)} 字节")
    logger.log(f"SlotsClassWithDict 实例大小: {sys.getsizeof(slots_with_dict)} 字节")
    logger.log(f"SlotsClassWithDict __dict__ 大小: {sys.getsizeof(slots_with_dict.__dict__)} 字节")
    
    logger.sub_section("1.2 大量实例内存占用对比")
    
    instance_count = 10000
    
    start_time = time.time()
    regular_instances = [RegularClass(i, i*2, i*3) for i in range(instance_count)]
    regular_memory = sum(sys.getsizeof(obj) + sys.getsizeof(obj.__dict__) for obj in regular_instances)
    regular_time = time.time() - start_time
    
    start_time = time.time()
    slots_instances = [SlotsClass(i, i*2, i*3) for i in range(instance_count)]
    slots_memory = sum(sys.getsizeof(obj) for obj in slots_instances)
    slots_time = time.time() - start_time
    
    logger.log(f"{instance_count} 个 RegularClass 实例:")
    logger.log(f"  总内存: {regular_memory:,} 字节 ({regular_memory / 1024 / 1024:.2f} MB)")
    logger.log(f"  创建时间: {regular_time:.3f} 秒")
    
    logger.log(f"{instance_count} 个 SlotsClass 实例:")
    logger.log(f"  总内存: {slots_memory:,} 字节 ({slots_memory / 1024 / 1024:.2f} MB)")
    logger.log(f"  创建时间: {slots_time:.3f} 秒")
    
    memory_savings = (1 - slots_memory / regular_memory) * 100
    time_savings = (1 - slots_time / regular_time) * 100
    logger.log(f"  内存节省: {memory_savings:.1f}%")
    logger.log(f"  时间节省: {time_savings:.1f}%")
    
    logger.sub_section("1.3 __slots__ 限制动态属性")
    
    logger.log("尝试给 SlotsClass 实例添加动态属性...")
    try:
        slots_obj.new_attr = "test"
        logger.log("✗ 错误: 居然可以添加动态属性!", level="ERROR")
    except AttributeError as e:
        logger.log(f"✓ 正确: AttributeError: {e}")
    
    logger.log("尝试给 RegularClass 实例添加动态属性...")
    regular.new_attr = "test"
    logger.log(f"✓ 成功添加: regular.new_attr = '{regular.new_attr}'")
    
    logger.log("SlotsClassWithDict 可以添加动态属性...")
    slots_with_dict.new_attr = "test"
    logger.log(f"✓ 成功添加: slots_with_dict.new_attr = '{slots_with_dict.new_attr}'")
    logger.log(f"  因为定义了 '__dict__' 在 __slots__ 中")


def demo_descriptors():
    logger.section("2. 描述符属性演示")
    
    logger.sub_section("2.1 LazyProperty - 懒加载属性")
    
    class ExpensiveComputation:
        __slots__ = ('_base_value',)
        
        def __init__(self, base: int):
            self._base_value = base
        
        @lazy_property
        def computed(self) -> int:
            logger.log("  [LazyProperty] 执行昂贵计算...")
            time.sleep(0.1)
            return sum(i * i for i in range(self._base_value))
        
        @lazy_property
        def doubled(self) -> int:
            logger.log("  [LazyProperty] 计算 doubled...")
            return self._base_value * 2
    
    obj = ExpensiveComputation(1000)
    logger.log("ExpensiveComputation 实例创建完成")
    
    logger.log("首次访问 obj.computed...")
    start = time.time()
    result1 = obj.computed
    logger.log(f"  结果: {result1}, 耗时: {time.time() - start:.3f} 秒")
    
    logger.log("再次访问 obj.computed...")
    start = time.time()
    result2 = obj.computed
    logger.log(f"  结果: {result2}, 耗时: {time.time() - start:.6f} 秒 (使用缓存)")
    
    logger.log(f"两次结果相同: {result1 == result2}")
    
    logger.sub_section("2.2 CachedProperty - 缓存属性 (支持手动设置)")
    
    class DataLoader:
        __slots__ = ('_source',)
        
        def __init__(self, source: str):
            self._source = source
        
        @cached_property
        def data(self) -> dict:
            logger.log("  [CachedProperty] 从数据源加载数据...")
            time.sleep(0.1)
            return {"source": self._source, "loaded_at": time.time()}
    
    loader = DataLoader("database://test")
    logger.log("DataLoader 实例创建完成")
    
    logger.log("首次访问 loader.data...")
    data1 = loader.data
    logger.log(f"  数据: {data1}")
    
    logger.log("手动设置缓存值...")
    loader.data = {"custom": "value"}
    logger.log(f"  设置后的数据: {loader.data}")
    
    logger.log("删除缓存值...")
    del loader.data
    logger.log("  再次访问 (应重新加载)...")
    data2 = loader.data
    logger.log(f"  重新加载的数据: {data2}")
    
    logger.sub_section("2.3 ReadOnlyProperty - 只读属性")
    
    class ImmutableObject:
        __slots__ = ('_value',)
        
        def __init__(self, value: int):
            self._value = value
        
        @read_only_property
        def value(self) -> int:
            return self._value
        
        @read_only_property
        def squared(self) -> int:
            return self._value ** 2
    
    immutable = ImmutableObject(5)
    logger.log(f"ImmutableObject 实例: value = {immutable.value}")
    logger.log(f"immutable.squared = {immutable.squared}")
    
    logger.log("尝试设置只读属性...")
    try:
        immutable.value = 10
        logger.log("✗ 错误: 居然可以设置只读属性!", level="ERROR")
    except AttributeError as e:
        logger.log(f"✓ 正确: AttributeError: {e}")
    
    logger.log("尝试删除只读属性...")
    try:
        del immutable.squared
        logger.log("✗ 错误: 居然可以删除只读属性!", level="ERROR")
    except AttributeError as e:
        logger.log(f"✓ 正确: AttributeError: {e}")
    
    logger.sub_section("2.4 TypedProperty - 类型校验属性")
    
    class TypedObject:
        __slots__ = ()
        
        name = TypedProperty(str, allow_none=False)
        age = TypedProperty(int, default=0, allow_none=False)
        score = TypedProperty(float, allow_none=True)
        
        def __init__(self, name: str, age: int = 0):
            self.name = name
            self.age = age
    
    obj = TypedObject("Alice")
    logger.log(f"创建 TypedObject: name={obj.name}, age={obj.age}")
    
    logger.log("设置正确类型的值...")
    obj.age = 25
    obj.score = 95.5
    logger.log(f"  age={obj.age}, score={obj.score}")
    
    logger.log("设置 None 到 allow_none=True 的属性...")
    obj.score = None
    logger.log(f"  score={obj.score}")
    
    logger.log("尝试设置错误类型的值...")
    try:
        obj.age = "twenty"
        logger.log("✗ 错误: 居然可以设置字符串到 int 属性!", level="ERROR")
    except TypeError as e:
        logger.log(f"✓ 正确: TypeError: {e}")
    
    logger.log("尝试设置 None 到不允许的属性...")
    try:
        obj.age = None
        logger.log("✗ 错误: 居然可以设置 None!", level="ERROR")
    except TypeError as e:
        logger.log(f"✓ 正确: TypeError: {e}")
    
    logger.sub_section("2.5 ValidatedProperty - 带验证的属性")
    
    def validate_age(instance: Any, value: int) -> None:
        if value < 0 or value > 150:
            raise ValueError(f"Age must be between 0 and 150, got {value}")
    
    def validate_email(instance: Any, value: str) -> None:
        if '@' not in value:
            raise ValueError(f"Invalid email: {value}")
    
    class ValidatedPerson:
        __slots__ = ()
        
        age = ValidatedProperty(validator=validate_age, default=0)
        email = ValidatedProperty(validator=validate_email)
        
        def __init__(self, email: str):
            self.email = email
    
    person = ValidatedPerson("test@example.com")
    logger.log(f"创建 ValidatedPerson: email={person.email}, age={person.age}")
    
    logger.log("设置有效的年龄...")
    person.age = 30
    logger.log(f"  age={person.age}")
    
    logger.log("尝试设置无效年龄...")
    try:
        person.age = 200
        logger.log("✗ 错误: 居然可以设置无效年龄!", level="ERROR")
    except ValueError as e:
        logger.log(f"✓ 正确: ValueError: {e}")
    
    logger.log("尝试设置无效邮箱...")
    try:
        person.email = "invalid-email"
        logger.log("✗ 错误: 居然可以设置无效邮箱!", level="ERROR")
    except ValueError as e:
        logger.log(f"✓ 正确: ValueError: {e}")
    
    logger.sub_section("2.6 NotNullProperty - 非空属性")
    
    class NonNullObject:
        __slots__ = ()
        
        required_name = NotNullProperty(str)
        
        def __init__(self, name: str):
            self.required_name = name
    
    obj = NonNullObject("test")
    logger.log(f"创建 NonNullObject: required_name={obj.required_name}")
    
    logger.log("尝试设置 None...")
    try:
        obj.required_name = None
        logger.log("✗ 错误: 居然可以设置 None!", level="ERROR")
    except ValueError as e:
        logger.log(f"✓ 正确: ValueError: {e}")
    
    logger.log("尝试设置错误类型...")
    try:
        obj.required_name = 123
        logger.log("✗ 错误: 居然可以设置 int 到 str 属性!", level="ERROR")
    except TypeError as e:
        logger.log(f"✓ 正确: TypeError: {e}")


def demo_lazy_slots():
    logger.section("3. 结合 __slots__ 的懒加载演示")
    
    logger.sub_section("3.1 LazySlotsBase - 属性级懒加载")
    
    def create_heavy_resource(name: str) -> dict:
        logger.log(f"  [create_heavy_resource] 初始化资源 '{name}'...")
        time.sleep(0.1)
        return {"name": name, "created_at": time.time(), "data": [1, 2, 3]}
    
    class LazyService(LazySlotsBase):
        __slots__ = ('service_name',)
        
        config = lazy_value(lambda: {"timeout": 30, "retries": 3})
        database = lazy_value(create_heavy_resource, "main_database")
        api_client = lazy_value(create_heavy_resource, "api_client")
        
        def __init__(self, service_name: str):
            super().__init__()
            self.service_name = service_name
    
    service = LazyService("test_service")
    logger.log("LazyService 实例创建完成")
    logger.log(f"  service_name: {service.service_name}")
    logger.log(f"  _lazy_factory_cache (空): {service._lazy_factory_cache}")
    
    logger.log("首次访问 service.config...")
    config = service.config
    logger.log(f"  config: {config}")
    logger.log(f"  _lazy_factory_cache: {service._lazy_factory_cache}")
    
    logger.log("再次访问 service.config...")
    config2 = service.config
    logger.log(f"  config (使用缓存): {config2}")
    
    logger.log("访问 service.database (首次访问)...")
    db = service.database
    logger.log(f"  database: {db}")
    
    logger.log("访问 service.api_client (首次访问)...")
    api = service.api_client
    logger.log(f"  api_client: {api}")
    
    logger.log("手动设置懒加载属性...")
    service.config = {"custom": "value"}
    logger.log(f"  设置后的 config: {service.config}")
    
    logger.log("删除懒加载属性缓存...")
    del service.config
    logger.log("  重新访问 config (应重新初始化)...")
    config3 = service.config
    logger.log(f"  重新初始化的 config: {config3}")
    
    logger.sub_section("3.2 ThreadSafeLazyObject - 线程安全懒加载对象")
    
    class ExpensiveConnection:
        def __init__(self, name: str):
            logger.log(f"  [ExpensiveConnection] 初始化连接 '{name}'...")
            time.sleep(0.1)
            self.name = name
            self.connected = True
        
        def query(self, sql: str) -> str:
            return f"[{self.name}] 查询: {sql}"
    
    lazy_conn = ThreadSafeLazyObject(ExpensiveConnection, "prod_database")
    logger.log(f"ThreadSafeLazyObject 创建完成")
    logger.log(f"  is_initialized: {lazy_conn.is_initialized}")
    
    logger.log("首次访问 lazy_conn.query()...")
    result = lazy_conn.query("SELECT * FROM users")
    logger.log(f"  结果: {result}")
    logger.log(f"  is_initialized: {lazy_conn.is_initialized}")
    
    logger.log("再次访问 (使用已初始化的实例)...")
    result2 = lazy_conn.query("SELECT * FROM orders")
    logger.log(f"  结果: {result2}")
    
    logger.log("测试多线程并发初始化...")
    init_count = [0]
    init_lock = threading.Lock()
    
    class SharedResource:
        def __init__(self):
            with init_lock:
                init_count[0] += 1
                time.sleep(0.01)
    
    lazy_shared = ThreadSafeLazyObject(SharedResource)
    
    def access_resource():
        _ = lazy_shared.instance
    
    threads = [threading.Thread(target=access_resource) for _ in range(50)]
    
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    
    logger.log(f"  初始化次数: {init_count[0]} (应为 1)")
    logger.log(f"  是否为单例: {init_count[0] == 1}")


def demo_property_interception():
    logger.section("5. 属性拦截演示")
    
    logger.sub_section("5.1 描述符拦截属性访问")
    
    class LoggedProperty:
        __slots__ = ('_name', '_value')
        
        def __init__(self, default: Any = None):
            self._name = None
            self._value = default
        
        def __set_name__(self, owner: type, name: str) -> None:
            self._name = name
        
        def __get__(self, instance: Any, owner: type) -> Any:
            if instance is None:
                return self
            logger.log(f"  [LoggedProperty] 获取属性 '{self._name}' = {self._value}")
            return self._value
        
        def __set__(self, instance: Any, value: Any) -> None:
            logger.log(f"  [LoggedProperty] 设置属性 '{self._name}' = {value}")
            self._value = value
        
        def __delete__(self, instance: Any) -> None:
            logger.log(f"  [LoggedProperty] 删除属性 '{self._name}'")
            self._value = None
    
    class MonitoredObject:
        __slots__ = ()
        
        data = LoggedProperty("initial")
        count = LoggedProperty(0)
    
    obj = MonitoredObject()
    logger.log("MonitoredObject 实例创建完成")
    
    logger.log("访问 obj.data...")
    _ = obj.data
    
    logger.log("设置 obj.data...")
    obj.data = "new_value"
    
    logger.log("再次访问 obj.data...")
    _ = obj.data
    
    logger.log("设置 obj.count...")
    obj.count = 10
    
    logger.log("删除 obj.data...")
    del obj.data
    
    logger.log("访问删除后的 obj.data...")
    _ = obj.data


def main():
    logger.section("Python __slots__ 和描述符演示")
    logger.log(f"演示开始时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.log("=" * 60)
    
    demo_slots_memory()
    demo_descriptors()
    demo_lazy_slots()
    demo_property_interception()
    
    logger.section("演示完成")
    logger.log("所有功能演示已完成！")


if __name__ == "__main__":
    main()
