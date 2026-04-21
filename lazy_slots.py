import threading
from typing import Any, Callable, Generic, Optional, Type, TypeVar, Dict
from abc import ABCMeta


T = TypeVar('T')


class LazySlotsMeta(ABCMeta):
    def __new__(mcs, name: str, bases: tuple, namespace: dict) -> Type:
        lazy_attrs = set()
        
        for key, value in namespace.items():
            if isinstance(value, LazySlotValue):
                lazy_attrs.add(key)
        
        if '__slots__' in namespace:
            slots = set(namespace['__slots__'])
        else:
            slots = set()
        
        slots.update(['_lazy_initialized', '_lazy_lock', '_lazy_factory_cache'])
        
        namespace['_lazy_attributes'] = lazy_attrs
        namespace['__slots__'] = tuple(slots)
        
        return super().__new__(mcs, name, bases, namespace)


class LazySlotValue(Generic[T]):
    __slots__ = ('_factory', '_args', '_kwargs')

    def __init__(self, factory: Callable[..., T], *args, **kwargs):
        self._factory = factory
        self._args = args
        self._kwargs = kwargs

    @property
    def factory(self) -> Callable[..., T]:
        return self._factory

    @property
    def args(self) -> tuple:
        return self._args

    @property
    def kwargs(self) -> dict:
        return self._kwargs


def lazy_value(factory: Callable[..., T], *args, **kwargs) -> LazySlotValue[T]:
    return LazySlotValue(factory, *args, **kwargs)


class LazySlotsBase(metaclass=LazySlotsMeta):
    __slots__ = ()

    def __new__(cls, *args, **kwargs):
        instance = super().__new__(cls)
        instance._lazy_initialized = False
        instance._lazy_lock = threading.Lock()
        instance._lazy_factory_cache: Dict[str, Any] = {}
        return instance

    def __init__(self, *args, **kwargs):
        pass

    def _lazy_initialize(self) -> None:
        pass

    def __getattribute__(self, name: str) -> Any:
        if name.startswith('_lazy_'):
            return object.__getattribute__(self, name)
        
        if name == '_lazy_attributes':
            return object.__getattribute__(self, name)

        lazy_attrs = object.__getattribute__(self, '_lazy_attributes')
        if name in lazy_attrs:
            cache = object.__getattribute__(self, '_lazy_factory_cache')
            if name in cache:
                return cache[name]
            
            with object.__getattribute__(self, '_lazy_lock'):
                if name in cache:
                    return cache[name]
                
                try:
                    descriptor = object.__getattribute__(type(self), name)
                except AttributeError:
                    return object.__getattribute__(self, name)
                
                if isinstance(descriptor, LazySlotValue):
                    value = descriptor.factory(*descriptor.args, **descriptor.kwargs)
                    cache[name] = value
                    return value
        
        return object.__getattribute__(self, name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith('_lazy_'):
            object.__setattr__(self, name, value)
            return
        
        try:
            lazy_attrs = object.__getattribute__(self, '_lazy_attributes')
            if name in lazy_attrs:
                cache = object.__getattribute__(self, '_lazy_factory_cache')
                cache[name] = value
                return
        except AttributeError:
            pass
        
        object.__setattr__(self, name, value)

    def __delattr__(self, name: str) -> None:
        if name.startswith('_lazy_'):
            object.__delattr__(self, name)
            return
        
        try:
            lazy_attrs = object.__getattribute__(self, '_lazy_attributes')
            if name in lazy_attrs:
                cache = object.__getattribute__(self, '_lazy_factory_cache')
                if name in cache:
                    del cache[name]
                return
        except AttributeError:
            pass
        
        object.__delattr__(self, name)


class ThreadSafeLazyObject(Generic[T]):
    __slots__ = ('_factory', '_args', '_kwargs', '_instance', '_lock', '_initialized')

    def __init__(self, factory: Callable[..., T], *args, **kwargs):
        self._factory = factory
        self._args = args
        self._kwargs = kwargs
        self._instance: Optional[T] = None
        self._lock = threading.Lock()
        self._initialized = False

    def _get_instance(self) -> T:
        if self._initialized:
            return self._instance  # type: ignore

        with self._lock:
            if not self._initialized:
                self._instance = self._factory(*self._args, **self._kwargs)
                self._initialized = True

        return self._instance  # type: ignore

    @property
    def instance(self) -> T:
        return self._get_instance()

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    def __getattr__(self, name: str) -> Any:
        if name.startswith('_'):
            raise AttributeError(name)
        return getattr(self._get_instance(), name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith('_'):
            object.__setattr__(self, name, value)
        else:
            setattr(self._get_instance(), name, value)

    def __delattr__(self, name: str) -> None:
        if name.startswith('_'):
            object.__delattr__(self, name)
        else:
            delattr(self._get_instance(), name)

    def __call__(self, *args, **kwargs) -> Any:
        return self._get_instance()(*args, **kwargs)

    def __repr__(self) -> str:
        if self._initialized:
            return f"<ThreadSafeLazyObject initialized: {repr(self._instance)}>"
        return f"<ThreadSafeLazyObject pending: {self._factory.__name__}>"


def lazy_object(factory: Callable[..., T], *args, **kwargs) -> ThreadSafeLazyObject[T]:
    return ThreadSafeLazyObject(factory, *args, **kwargs)
