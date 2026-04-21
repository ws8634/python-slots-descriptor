import unittest
import threading
import time
import sys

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


class TestSlotsMemory(unittest.TestCase):
    def test_slots_vs_regular_memory(self):
        class RegularClass:
            def __init__(self, x, y, z):
                self.x = x
                self.y = y
                self.z = z
        
        class SlotsClass:
            __slots__ = ('x', 'y', 'z')
            def __init__(self, x, y, z):
                self.x = x
                self.y = y
                self.z = z
        
        regular = RegularClass(1, 2, 3)
        slots_obj = SlotsClass(1, 2, 3)
        
        regular_total = sys.getsizeof(regular) + sys.getsizeof(regular.__dict__)
        slots_total = sys.getsizeof(slots_obj)
        
        self.assertLess(slots_total, regular_total)
        self.assertGreater(regular_total, slots_total * 2)
    
    def test_slots_prevent_dynamic_attributes(self):
        class SlotsClass:
            __slots__ = ('x', 'y')
        
        obj = SlotsClass()
        obj.x = 1
        obj.y = 2
        
        with self.assertRaises(AttributeError):
            obj.z = 3
    
    def test_slots_with_dict_allows_dynamic_attributes(self):
        class SlotsWithDict:
            __slots__ = ('x', 'y', '__dict__')
        
        obj = SlotsWithDict()
        obj.x = 1
        obj.y = 2
        obj.z = 3
        
        self.assertEqual(obj.z, 3)


class TestLazyProperty(unittest.TestCase):
    def test_lazy_property_caches_result(self):
        call_count = [0]
        
        class TestClass:
            __slots__ = ('_base',)
            
            def __init__(self, base):
                self._base = base
            
            @lazy_property
            def computed(self):
                call_count[0] += 1
                return self._base * 2
        
        obj = TestClass(5)
        
        self.assertEqual(call_count[0], 0)
        
        result1 = obj.computed
        self.assertEqual(result1, 10)
        self.assertEqual(call_count[0], 1)
        
        result2 = obj.computed
        self.assertEqual(result2, 10)
        self.assertEqual(call_count[0], 1)
    
    def test_lazy_property_can_be_set(self):
        class TestClass:
            __slots__ = ()
            
            @lazy_property
            def value(self):
                return "original"
        
        obj = TestClass()
        
        obj.value = "custom"
        self.assertEqual(obj.value, "custom")
    
    def test_lazy_property_can_be_deleted(self):
        call_count = [0]
        
        class TestClass:
            __slots__ = ()
            
            @lazy_property
            def value(self):
                call_count[0] += 1
                return call_count[0]
        
        obj = TestClass()
        
        result1 = obj.value
        self.assertEqual(result1, 1)
        
        del obj.value
        
        result2 = obj.value
        self.assertEqual(result2, 2)


class TestCachedProperty(unittest.TestCase):
    def test_cached_property_thread_safe(self):
        class TestClass:
            __slots__ = ()
            
            @cached_property
            def computed(self):
                time.sleep(0.01)
                return time.time()
        
        obj = TestClass()
        results = []
        
        def access():
            results.append(obj.computed)
        
        threads = [threading.Thread(target=access) for _ in range(10)]
        
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        self.assertEqual(len(set(results)), 1)
    
    def test_cached_property_manual_set(self):
        class TestClass:
            __slots__ = ()
            
            @cached_property
            def value(self):
                return "original"
        
        obj = TestClass()
        
        obj.value = "custom"
        self.assertEqual(obj.value, "custom")


class TestReadOnlyProperty(unittest.TestCase):
    def test_read_only_property_prevents_set(self):
        class TestClass:
            __slots__ = ('_value',)
            
            def __init__(self, value):
                self._value = value
            
            @read_only_property
            def value(self):
                return self._value
        
        obj = TestClass(42)
        
        self.assertEqual(obj.value, 42)
        
        with self.assertRaises(AttributeError):
            obj.value = 100
    
    def test_read_only_property_prevents_delete(self):
        class TestClass:
            __slots__ = ('_value',)
            
            def __init__(self, value):
                self._value = value
            
            @read_only_property
            def value(self):
                return self._value
        
        obj = TestClass(42)
        
        with self.assertRaises(AttributeError):
            del obj.value


class TestTypedProperty(unittest.TestCase):
    def test_typed_property_valid_type(self):
        class TestClass:
            __slots__ = ()
            name = TypedProperty(str)
            age = TypedProperty(int)
        
        obj = TestClass()
        obj.name = "Alice"
        obj.age = 25
        
        self.assertEqual(obj.name, "Alice")
        self.assertEqual(obj.age, 25)
    
    def test_typed_property_invalid_type(self):
        class TestClass:
            __slots__ = ()
            age = TypedProperty(int)
        
        obj = TestClass()
        
        with self.assertRaises(TypeError):
            obj.age = "twenty"
    
    def test_typed_property_none_allowed(self):
        class TestClass:
            __slots__ = ()
            score = TypedProperty(float, allow_none=True)
        
        obj = TestClass()
        obj.score = None
        
        self.assertIsNone(obj.score)
    
    def test_typed_property_none_not_allowed(self):
        class TestClass:
            __slots__ = ()
            name = TypedProperty(str, allow_none=False)
        
        obj = TestClass()
        
        with self.assertRaises(TypeError):
            obj.name = None
    
    def test_typed_property_non_strict_conversion(self):
        class TestClass:
            __slots__ = ()
            value = TypedProperty(int, strict=False)
        
        obj = TestClass()
        obj.value = "42"
        
        self.assertEqual(obj.value, 42)


class TestValidatedProperty(unittest.TestCase):
    def test_validated_property_valid_value(self):
        def validate_positive(instance, value):
            if value <= 0:
                raise ValueError("Must be positive")
        
        class TestClass:
            __slots__ = ()
            value = ValidatedProperty(validator=validate_positive)
        
        obj = TestClass()
        obj.value = 42
        
        self.assertEqual(obj.value, 42)
    
    def test_validated_property_invalid_value(self):
        def validate_positive(instance, value):
            if value <= 0:
                raise ValueError("Must be positive")
        
        class TestClass:
            __slots__ = ()
            value = ValidatedProperty(validator=validate_positive)
        
        obj = TestClass()
        
        with self.assertRaises(ValueError):
            obj.value = -1


class TestNotNullProperty(unittest.TestCase):
    def test_not_null_property_valid(self):
        class TestClass:
            __slots__ = ()
            name = NotNullProperty(str)
        
        obj = TestClass()
        obj.name = "test"
        
        self.assertEqual(obj.name, "test")
    
    def test_not_null_property_none_rejected(self):
        class TestClass:
            __slots__ = ()
            name = NotNullProperty(str)
        
        obj = TestClass()
        
        with self.assertRaises(ValueError):
            obj.name = None
    
    def test_not_null_property_wrong_type(self):
        class TestClass:
            __slots__ = ()
            name = NotNullProperty(str)
        
        obj = TestClass()
        
        with self.assertRaises(TypeError):
            obj.name = 123


class TestLazySlotsBase(unittest.TestCase):
    def test_lazy_slots_base_lazy_initialization(self):
        init_count = [0]
        
        def create_resource():
            init_count[0] += 1
            return {"initialized": True}
        
        class TestService(LazySlotsBase):
            __slots__ = ()
            resource = lazy_value(create_resource)
        
        service = TestService()
        
        self.assertEqual(init_count[0], 0)
        self.assertFalse('resource' in service._lazy_factory_cache)
        
        resource = service.resource
        self.assertEqual(init_count[0], 1)
        self.assertTrue('resource' in service._lazy_factory_cache)
        
        resource2 = service.resource
        self.assertEqual(init_count[0], 1)
        self.assertIs(resource, resource2)
    
    def test_lazy_slots_base_can_set_value(self):
        class TestService(LazySlotsBase):
            __slots__ = ()
            config = lazy_value(lambda: {"default": True})
        
        service = TestService()
        
        service.config = {"custom": True}
        self.assertEqual(service.config, {"custom": True})
    
    def test_lazy_slots_base_can_delete_cache(self):
        init_count = [0]
        
        def create_config():
            init_count[0] += 1
            return {"count": init_count[0]}
        
        class TestService(LazySlotsBase):
            __slots__ = ()
            config = lazy_value(create_config)
        
        service = TestService()
        
        config1 = service.config
        self.assertEqual(config1["count"], 1)
        
        del service.config
        
        config2 = service.config
        self.assertEqual(config2["count"], 2)


class TestThreadSafeLazyObject(unittest.TestCase):
    def test_thread_safe_lazy_object_initialization(self):
        class ExpensiveResource:
            def __init__(self):
                time.sleep(0.01)
                self.value = "initialized"
        
        lazy = ThreadSafeLazyObject(ExpensiveResource)
        
        self.assertFalse(lazy.is_initialized)
        
        instance = lazy.instance
        self.assertTrue(lazy.is_initialized)
        self.assertEqual(instance.value, "initialized")
    
    def test_thread_safe_lazy_object_thread_safe(self):
        init_count = [0]
        init_lock = threading.Lock()
        
        class SharedResource:
            def __init__(self):
                with init_lock:
                    init_count[0] += 1
                    time.sleep(0.01)
        
        lazy = ThreadSafeLazyObject(SharedResource)
        
        def access():
            _ = lazy.instance
        
        threads = [threading.Thread(target=access) for _ in range(50)]
        
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        
        self.assertEqual(init_count[0], 1)
    
    def test_thread_safe_lazy_object_proxy_attributes(self):
        class TestResource:
            def __init__(self, name):
                self.name = name
            
            def greet(self):
                return f"Hello, {self.name}!"
        
        lazy = ThreadSafeLazyObject(TestResource, "World")
        
        self.assertEqual(lazy.name, "World")
        self.assertEqual(lazy.greet(), "Hello, World!")


class TestDescriptorProtocol(unittest.TestCase):
    def test_descriptor_get_on_class(self):
        class TestClass:
            __slots__ = ()
            
            @lazy_property
            def value(self):
                return 42
        
        self.assertIsInstance(TestClass.value, LazyProperty)
    
    def test_custom_descriptor(self):
        class LoggedDescriptor:
            __slots__ = ('_name', '_value')
            
            def __init__(self, default=None):
                self._name = None
                self._value = default
            
            def __set_name__(self, owner, name):
                self._name = name
            
            def __get__(self, instance, owner):
                if instance is None:
                    return self
                return self._value
            
            def __set__(self, instance, value):
                self._value = value
        
        class TestClass:
            __slots__ = ()
            data = LoggedDescriptor("initial")
        
        obj = TestClass()
        self.assertEqual(obj.data, "initial")
        
        obj.data = "new"
        self.assertEqual(obj.data, "new")


def run_tests():
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(sys.modules[__name__])
    
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    return result


if __name__ == "__main__":
    result = run_tests()
    
    print("\n" + "=" * 60)
    print("测试结果汇总:")
    print(f"  运行测试: {result.testsRun}")
    print(f"  成功: {result.testsRun - len(result.failures) - len(result.errors)}")
    print(f"  失败: {len(result.failures)}")
    print(f"  错误: {len(result.errors)}")
    print("=" * 60)
    
    if result.wasSuccessful():
        print("✓ 所有测试通过!")
    else:
        print("✗ 部分测试失败")
