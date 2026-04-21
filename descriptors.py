import threading
from abc import ABC, abstractmethod
from typing import Any, Callable, Generic, Optional, Type, TypeVar, Union, Dict
from functools import wraps


T = TypeVar('T')
V = TypeVar('V')


class BaseDescriptor(Generic[T], ABC):
    __slots__ = ('_name', '_default', '_allow_none')

    def __init__(self, default: Optional[T] = None, allow_none: bool = True):
        self._name: Optional[str] = None
        self._default = default
        self._allow_none = allow_none

    def __set_name__(self, owner: Type, name: str) -> None:
        self._name = name

    @abstractmethod
    def __get__(self, instance: Any, owner: Type) -> Union[T, 'BaseDescriptor[T]']:
        pass

    def __set__(self, instance: Any, value: T) -> None:
        raise AttributeError(f"can't set attribute '{self._name}'")

    def __delete__(self, instance: Any) -> None:
        raise AttributeError(f"can't delete attribute '{self._name}'")

    def _get_value(self, instance: Any) -> T:
        if self._name is None:
            raise RuntimeError("Descriptor not initialized")
        
        slots = getattr(instance, '__slots__', [])
        if self._name in slots:
            try:
                return object.__getattribute__(instance, self._name)
            except AttributeError:
                pass
        
        cache_attr = f'_{self._name}_value'
        if hasattr(instance, cache_attr):
            return getattr(instance, cache_attr)
        
        if hasattr(instance, '__dict__'):
            if self._name in instance.__dict__:
                return instance.__dict__[self._name]
        
        if self._default is not None:
            return self._default
        
        raise AttributeError(
            f"'{type(instance).__name__}' object has no attribute '{self._name}'"
        )

    def _set_value(self, instance: Any, value: T) -> None:
        if self._name is None:
            raise RuntimeError("Descriptor not initialized")
        
        if not self._allow_none and value is None:
            raise ValueError(f"Attribute '{self._name}' cannot be None")
        
        slots = getattr(instance, '__slots__', [])
        if self._name in slots:
            object.__setattr__(instance, self._name, value)
            return
        
        cache_attr = f'_{self._name}_value'
        setattr(instance, cache_attr, value)


class LazyProperty(BaseDescriptor[T]):
    __slots__ = ('_fget', '_cache', '_thread_safe', '_locks', '_instance_cache')

    def __init__(
        self,
        fget: Optional[Callable[[Any], T]] = None,
        cache: bool = True,
        thread_safe: bool = True
    ):
        super().__init__()
        self._fget: Optional[Callable[[Any], T]] = fget
        self._cache = cache
        self._thread_safe = thread_safe
        self._locks: Dict[int, threading.Lock] = {}
        self._instance_cache: Dict[int, T] = {}

    def __call__(self, fget: Callable[[Any], T]) -> 'LazyProperty[T]':
        self._fget = fget
        return self

    def __get__(self, instance: Any, owner: Type) -> Union[T, 'LazyProperty[T]']:
        if instance is None:
            return self
        
        if self._fget is None:
            raise RuntimeError("LazyProperty not initialized with a getter")
        
        instance_id = id(instance)
        
        if self._cache:
            if self._thread_safe:
                if instance_id not in self._locks:
                    self._locks[instance_id] = threading.Lock()
                
                with self._locks[instance_id]:
                    if instance_id in self._instance_cache:
                        return self._instance_cache[instance_id]
                    
                    value = self._fget(instance)
                    self._instance_cache[instance_id] = value
                    return value
            else:
                if instance_id in self._instance_cache:
                    return self._instance_cache[instance_id]
                
                value = self._fget(instance)
                self._instance_cache[instance_id] = value
                return value
        
        return self._fget(instance)

    def __set__(self, instance: Any, value: T) -> None:
        if self._cache:
            instance_id = id(instance)
            self._instance_cache[instance_id] = value
        else:
            raise AttributeError(f"can't set read-only LazyProperty '{self._name}'")

    def __delete__(self, instance: Any) -> None:
        if self._cache:
            instance_id = id(instance)
            if instance_id in self._instance_cache:
                del self._instance_cache[instance_id]
            if instance_id in self._locks:
                del self._locks[instance_id]
        else:
            raise AttributeError(f"can't delete LazyProperty '{self._name}'")


class CachedProperty(BaseDescriptor[T]):
    __slots__ = ('_fget', '_locks', '_instance_cache')

    def __init__(self, fget: Optional[Callable[[Any], T]] = None):
        super().__init__()
        self._fget: Optional[Callable[[Any], T]] = fget
        self._locks: Dict[int, threading.Lock] = {}
        self._instance_cache: Dict[int, T] = {}

    def __call__(self, fget: Callable[[Any], T]) -> 'CachedProperty[T]':
        self._fget = fget
        return self

    def __get__(self, instance: Any, owner: Type) -> Union[T, 'CachedProperty[T]']:
        if instance is None:
            return self
        
        if self._fget is None:
            raise RuntimeError("CachedProperty not initialized with a getter")
        
        instance_id = id(instance)
        
        if instance_id not in self._locks:
            self._locks[instance_id] = threading.Lock()
        
        with self._locks[instance_id]:
            if instance_id in self._instance_cache:
                return self._instance_cache[instance_id]
            
            value = self._fget(instance)
            self._instance_cache[instance_id] = value
            return value

    def __set__(self, instance: Any, value: T) -> None:
        instance_id = id(instance)
        self._instance_cache[instance_id] = value

    def __delete__(self, instance: Any) -> None:
        instance_id = id(instance)
        if instance_id in self._instance_cache:
            del self._instance_cache[instance_id]
        if instance_id in self._locks:
            del self._locks[instance_id]


class ReadOnlyProperty(BaseDescriptor[T]):
    __slots__ = ('_fget',)

    def __init__(self, fget: Optional[Callable[[Any], T]] = None):
        super().__init__()
        self._fget: Optional[Callable[[Any], T]] = fget

    def __call__(self, fget: Callable[[Any], T]) -> 'ReadOnlyProperty[T]':
        self._fget = fget
        return self

    def __get__(self, instance: Any, owner: Type) -> Union[T, 'ReadOnlyProperty[T]']:
        if instance is None:
            return self
        
        if self._fget is None:
            raise RuntimeError("ReadOnlyProperty not initialized with a getter")
        
        return self._fget(instance)

    def __set__(self, instance: Any, value: T) -> None:
        raise AttributeError(
            f"can't set read-only property '{self._name}'"
        )

    def __delete__(self, instance: Any) -> None:
        raise AttributeError(
            f"can't delete read-only property '{self._name}'"
        )


class TypedProperty(BaseDescriptor[T]):
    __slots__ = ('_type', '_fset', '_fget', '_strict', '_instance_cache', '_default')

    def __init__(
        self,
        type_: Type[T],
        default: Optional[T] = None,
        allow_none: bool = True,
        strict: bool = True
    ):
        super().__init__(default=default, allow_none=allow_none)
        self._type: Type[T] = type_
        self._strict = strict
        self._fset: Optional[Callable[[Any, T], None]] = None
        self._fget: Optional[Callable[[Any], T]] = None
        self._instance_cache: Dict[int, T] = {}
        self._default = default

    def __get__(self, instance: Any, owner: Type) -> Union[T, 'TypedProperty[T]']:
        if instance is None:
            return self
        
        if self._fget is not None:
            return self._fget(instance)
        
        instance_id = id(instance)
        if instance_id in self._instance_cache:
            return self._instance_cache[instance_id]
        
        if self._default is not None:
            return self._default
        
        raise AttributeError(
            f"'{type(instance).__name__}' object has no attribute '{self._name}'"
        )

    def __set__(self, instance: Any, value: T) -> None:
        instance_id = id(instance)
        
        if value is None:
            if not self._allow_none:
                raise TypeError(
                    f"Attribute '{self._name}' cannot be None, "
                    f"expected type: {self._type.__name__}"
                )
            self._instance_cache[instance_id] = value
            if self._fset is not None:
                self._fset(instance, value)
            return
        
        if self._strict:
            if not isinstance(value, self._type):
                raise TypeError(
                    f"Attribute '{self._name}' expected type: {self._type.__name__}, "
                    f"got: {type(value).__name__}"
                )
        else:
            try:
                value = self._type(value)
            except (TypeError, ValueError) as e:
                raise TypeError(
                    f"Cannot convert value '{value}' to type {self._type.__name__}: {e}"
                )
        
        self._instance_cache[instance_id] = value
        if self._fset is not None:
            self._fset(instance, value)

    def __delete__(self, instance: Any) -> None:
        instance_id = id(instance)
        if instance_id in self._instance_cache:
            del self._instance_cache[instance_id]

    def setter(self, fset: Callable[[Any, T], None]) -> 'TypedProperty[T]':
        self._fset = fset
        return self

    def getter(self, fget: Callable[[Any], T]) -> 'TypedProperty[T]':
        self._fget = fget
        return self


class ValidatedProperty(BaseDescriptor[T]):
    __slots__ = ('_validator', '_fset', '_fget', '_instance_cache', '_default')

    def __init__(
        self,
        validator: Optional[Callable[[Any, T], None]] = None,
        default: Optional[T] = None
    ):
        super().__init__(default=default)
        self._validator: Optional[Callable[[Any, T], None]] = validator
        self._fset: Optional[Callable[[Any, T], None]] = None
        self._fget: Optional[Callable[[Any], T]] = None
        self._instance_cache: Dict[int, T] = {}
        self._default = default

    def __get__(self, instance: Any, owner: Type) -> Union[T, 'ValidatedProperty[T]']:
        if instance is None:
            return self
        
        if self._fget is not None:
            return self._fget(instance)
        
        instance_id = id(instance)
        if instance_id in self._instance_cache:
            return self._instance_cache[instance_id]
        
        if self._default is not None:
            return self._default
        
        raise AttributeError(
            f"'{type(instance).__name__}' object has no attribute '{self._name}'"
        )

    def __set__(self, instance: Any, value: T) -> None:
        instance_id = id(instance)
        
        if self._validator is not None:
            try:
                self._validator(instance, value)
            except (TypeError, ValueError) as e:
                raise ValueError(f"Validation failed for '{self._name}': {e}")
        
        self._instance_cache[instance_id] = value
        if self._fset is not None:
            self._fset(instance, value)

    def __delete__(self, instance: Any) -> None:
        instance_id = id(instance)
        if instance_id in self._instance_cache:
            del self._instance_cache[instance_id]

    def validator(self, func: Callable[[Any, T], None]) -> 'ValidatedProperty[T]':
        self._validator = func
        return self

    def setter(self, fset: Callable[[Any, T], None]) -> 'ValidatedProperty[T]':
        self._fset = fset
        return self

    def getter(self, fget: Callable[[Any], T]) -> 'ValidatedProperty[T]':
        self._fget = fget
        return self


class NotNullProperty(BaseDescriptor[T]):
    __slots__ = ('_type', '_instance_cache')

    def __init__(self, type_: Type[T]):
        super().__init__(allow_none=False)
        self._type: Type[T] = type_
        self._instance_cache: Dict[int, T] = {}

    def __get__(self, instance: Any, owner: Type) -> Union[T, 'NotNullProperty[T]']:
        if instance is None:
            return self
        
        instance_id = id(instance)
        if instance_id in self._instance_cache:
            return self._instance_cache[instance_id]
        
        raise AttributeError(
            f"'{type(instance).__name__}' object has no attribute '{self._name}'"
        )

    def __set__(self, instance: Any, value: T) -> None:
        instance_id = id(instance)
        
        if value is None:
            raise ValueError(f"Attribute '{self._name}' cannot be None")
        
        if not isinstance(value, self._type):
            raise TypeError(
                f"Attribute '{self._name}' expected type: {self._type.__name__}, "
                f"got: {type(value).__name__}"
            )
        
        self._instance_cache[instance_id] = value

    def __delete__(self, instance: Any) -> None:
        instance_id = id(instance)
        if instance_id in self._instance_cache:
            del self._instance_cache[instance_id]


def lazy_property(fget: Optional[Callable[[Any], T]] = None) -> LazyProperty[T]:
    if fget is None:
        return LazyProperty()
    return LazyProperty(fget)


def cached_property(fget: Optional[Callable[[Any], T]] = None) -> CachedProperty[T]:
    if fget is None:
        return CachedProperty()
    return CachedProperty(fget)


def read_only_property(fget: Optional[Callable[[Any], T]] = None) -> ReadOnlyProperty[T]:
    if fget is None:
        return ReadOnlyProperty()
    return ReadOnlyProperty(fget)
