import threading
from typing import Any, Callable, Optional, Type, Generic, TypeVar, Dict
from functools import wraps
import inspect
import asyncio


T = TypeVar('T')


class LazyObject(Generic[T]):
    def __init__(
        self,
        factory: Callable[..., T],
        *args,
        thread_safe: bool = True,
        **kwargs
    ):
        self._factory = factory
        self._args = args
        self._kwargs = kwargs
        self._thread_safe = thread_safe
        self._instance: Optional[T] = None
        self._lock = threading.Lock() if thread_safe else None
        self._initialized = False
        self._init_callbacks: list = []

    def _initialize(self) -> T:
        if self._initialized:
            return self._instance  # type: ignore

        if self._thread_safe and self._lock:
            with self._lock:
                if not self._initialized:
                    self._instance = self._factory(*self._args, **self._kwargs)
                    self._initialized = True
                    self._run_callbacks()
        else:
            if not self._initialized:
                self._instance = self._factory(*self._args, **self._kwargs)
                self._initialized = True
                self._run_callbacks()

        return self._instance  # type: ignore

    def _run_callbacks(self):
        for callback in self._init_callbacks:
            try:
                callback(self._instance)
            except Exception:
                pass

    def on_initialized(self, callback: Callable[[T], None]):
        if self._initialized:
            callback(self._instance)  # type: ignore
        else:
            self._init_callbacks.append(callback)

    @property
    def instance(self) -> T:
        return self._initialize()

    @property
    def is_initialized(self) -> bool:
        return self._initialized

    def __getattr__(self, name: str) -> Any:
        if name.startswith('_'):
            raise AttributeError(name)
        instance = self._initialize()
        return getattr(instance, name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name.startswith('_') or name in ('instance', 'is_initialized'):
            super().__setattr__(name, value)
        else:
            instance = self._initialize()
            setattr(instance, name, value)

    def __delattr__(self, name: str) -> None:
        if name.startswith('_'):
            super().__delattr__(name)
        else:
            instance = self._initialize()
            delattr(instance, name)

    def __call__(self, *args, **kwargs) -> Any:
        instance = self._initialize()
        return instance(*args, **kwargs)

    def __repr__(self) -> str:
        if self._initialized:
            return f"<LazyObject initialized: {repr(self._instance)}>"
        return f"<LazyObject pending: {self._factory.__name__}>"


class LazyProperty:
    def __init__(
        self,
        fget: Optional[Callable] = None,
        thread_safe: bool = True,
        cache: bool = True
    ):
        self.fget = fget
        self.thread_safe = thread_safe
        self.cache = cache
        self._locks: Dict[int, threading.Lock] = {}
        self._name: Optional[str] = None

    def __set_name__(self, owner: Type, name: str) -> None:
        self._name = name

    def _get_lock(self, instance_id: int) -> threading.Lock:
        if instance_id not in self._locks:
            self._locks[instance_id] = threading.Lock()
        return self._locks[instance_id]

    def __get__(self, instance: Any, owner: Type) -> Any:
        if instance is None:
            return self

        if self.fget is None:
            raise AttributeError("unreadable attribute")

        if not self.cache:
            return self.fget(instance)

        cache_key = f"_lazy_{self._name}"

        if self.thread_safe:
            with self._get_lock(id(instance)):
                if not hasattr(instance, cache_key):
                    value = self.fget(instance)
                    object.__setattr__(instance, cache_key, value)
                return getattr(instance, cache_key)
        else:
            if not hasattr(instance, cache_key):
                value = self.fget(instance)
                object.__setattr__(instance, cache_key, value)
            return getattr(instance, cache_key)

    def __delete__(self, instance: Any) -> None:
        cache_key = f"_lazy_{self._name}"
        if hasattr(instance, cache_key):
            delattr(instance, cache_key)

    def __set__(self, instance: Any, value: Any) -> None:
        raise AttributeError("can't set attribute")


def lazy_property(fget: Optional[Callable] = None, *, thread_safe: bool = True, cache: bool = True):
    if fget is None:
        return lambda f: LazyProperty(f, thread_safe=thread_safe, cache=cache)
    return LazyProperty(fget, thread_safe=thread_safe, cache=cache)


class LazyMeta(type):
    def __call__(cls, *args, **kwargs):
        return LazyObject(super().__call__, *args, **kwargs)


def lazy_class(cls: Type[T]) -> Type[T]:
    class LazyWrapper:
        def __init__(self, *args, **kwargs):
            self._lazy_object = LazyObject(
                lambda: cls(*args, **kwargs)
            )

        def _lazy_initialize(self):
            return self._lazy_object.instance

        def __getattr__(self, name):
            if name.startswith('_lazy_'):
                raise AttributeError(name)
            return getattr(self._lazy_object, name)

        def __setattr__(self, name, value):
            if name.startswith('_lazy_'):
                object.__setattr__(self, name, value)
            else:
                setattr(self._lazy_object, name, value)

        def __delattr__(self, name):
            if name.startswith('_lazy_'):
                object.__delattr__(self, name)
            else:
                delattr(self._lazy_object, name)

        def __call__(self, *args, **kwargs):
            return self._lazy_object(*args, **kwargs)

        def __repr__(self):
            if self._lazy_object.is_initialized:
                return repr(self._lazy_object.instance)
            return f"<Lazy{cls.__name__} pending>"

        @property
        def is_initialized(self):
            return self._lazy_object.is_initialized

    LazyWrapper.__name__ = f"Lazy{cls.__name__}"
    LazyWrapper.__doc__ = cls.__doc__
    return LazyWrapper


class DeferredCallable:
    def __init__(
        self,
        func: Callable,
        *args,
        thread_safe: bool = True,
        **kwargs
    ):
        self.func = func
        self.args = args
        self.kwargs = kwargs
        self.thread_safe = thread_safe
        self._result = None
        self._executed = False
        self._lock = threading.Lock() if thread_safe else None

    def execute(self) -> Any:
        if self._executed:
            return self._result

        if self.thread_safe and self._lock:
            with self._lock:
                if not self._executed:
                    self._result = self.func(*self.args, **self.kwargs)
                    self._executed = True
        else:
            if not self._executed:
                self._result = self.func(*self.args, **self.kwargs)
                self._executed = True

        return self._result

    @property
    def is_executed(self) -> bool:
        return self._executed

    @property
    def result(self) -> Any:
        return self.execute()

    def __call__(self) -> Any:
        return self.execute()


def defer(func: Callable, *args, thread_safe: bool = True, **kwargs) -> DeferredCallable:
    return DeferredCallable(func, *args, thread_safe=thread_safe, **kwargs)


class DependencyInjector:
    def __init__(self):
        self._services: Dict[str, Any] = {}
        self._lazy_services: Dict[str, LazyObject] = {}
        self._lock = threading.Lock()

    def register(self, name: str, service: Any, lazy: bool = False):
        with self._lock:
            if lazy:
                self._lazy_services[name] = LazyObject(lambda: service)
            else:
                self._services[name] = service

    def register_factory(
        self,
        name: str,
        factory: Callable[..., Any],
        *args,
        lazy: bool = True,
        **kwargs
    ):
        with self._lock:
            if lazy:
                self._lazy_services[name] = LazyObject(factory, *args, **kwargs)
            else:
                self._services[name] = factory(*args, **kwargs)

    def get(self, name: str) -> Any:
        with self._lock:
            if name in self._services:
                return self._services[name]
            if name in self._lazy_services:
                return self._lazy_services[name].instance
        raise KeyError(f"Service '{name}' not registered")

    def __getitem__(self, name: str) -> Any:
        return self.get(name)

    def is_initialized(self, name: str) -> bool:
        with self._lock:
            if name in self._services:
                return True
            if name in self._lazy_services:
                return self._lazy_services[name].is_initialized
        return False

    def get_all_initialized(self) -> Dict[str, Any]:
        result = {}
        with self._lock:
            result.update(self._services)
            for name, lazy in self._lazy_services.items():
                if lazy.is_initialized:
                    result[name] = lazy.instance
        return result
