import threading
import asyncio
import hashlib
import json
import os
import time
import uuid
from abc import ABC, abstractmethod
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from functools import wraps
from typing import Any, Callable, Dict, Generic, List, Optional, OrderedDict, TypeVar, Union
from pathlib import Path
import pickle
import sys

from serializers import CacheSerializer, get_serializer


KT = TypeVar('KT')
VT = TypeVar('VT')


@dataclass
class CacheEntry(Generic[VT]):
    key: str
    value: VT
    created_at: float = field(default_factory=time.time)
    expires_at: Optional[float] = None
    access_count: int = 0
    last_accessed: float = field(default_factory=time.time)

    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return time.time() > self.expires_at

    def remaining_ttl(self) -> Optional[float]:
        if self.expires_at is None:
            return None
        remaining = self.expires_at - time.time()
        return max(0.0, remaining)


@dataclass
class CacheStats:
    hits: int = 0
    misses: int = 0
    evictions: int = 0
    expirations: int = 0
    sets: int = 0
    deletes: int = 0

    @property
    def hit_rate(self) -> float:
        total = self.hits + self.misses
        if total == 0:
            return 0.0
        return self.hits / total

    @property
    def total_accesses(self) -> int:
        return self.hits + self.misses

    def to_dict(self) -> Dict[str, Any]:
        return {
            'hits': self.hits,
            'misses': self.misses,
            'evictions': self.evictions,
            'expirations': self.expirations,
            'sets': self.sets,
            'deletes': self.deletes
        }


class BaseCache(ABC, Generic[KT, VT]):
    def __init__(
        self,
        maxsize: int = 1000,
        default_ttl: Optional[float] = None,
        thread_safe: bool = True
    ):
        self.maxsize = maxsize
        self.default_ttl = default_ttl
        self.thread_safe = thread_safe
        self._lock = threading.Lock() if thread_safe else None
        self._stats = CacheStats()
        self._closed = False

    @abstractmethod
    def get(self, key: KT, default: Any = None) -> Optional[VT]:
        pass

    @abstractmethod
    def set(self, key: KT, value: VT, ttl: Optional[float] = None) -> bool:
        pass

    @abstractmethod
    def delete(self, key: KT) -> bool:
        pass

    @abstractmethod
    def exists(self, key: KT) -> bool:
        pass

    @abstractmethod
    def clear(self) -> int:
        pass

    @abstractmethod
    def keys(self) -> List[KT]:
        pass

    @abstractmethod
    def get_many(self, keys: List[KT]) -> Dict[KT, VT]:
        pass

    @abstractmethod
    def set_many(self, mapping: Dict[KT, VT], ttl: Optional[float] = None) -> int:
        pass

    @abstractmethod
    def delete_many(self, keys: List[KT]) -> int:
        pass

    @abstractmethod
    def expire(self, key: KT, ttl: float) -> bool:
        pass

    @abstractmethod
    def ttl(self, key: KT) -> Optional[float]:
        pass

    @abstractmethod
    def cleanup_expired(self) -> int:
        pass

    @abstractmethod
    def size(self) -> int:
        pass

    def stats(self) -> CacheStats:
        if self._lock:
            with self._lock:
                return CacheStats(**self._stats.to_dict())
        return CacheStats(**self._stats.to_dict())

    def reset_stats(self) -> None:
        if self._lock:
            with self._lock:
                self._stats = CacheStats()
        else:
            self._stats = CacheStats()

    def close(self) -> None:
        self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
        return False

    def _get_ttl(self, ttl: Optional[float]) -> Optional[float]:
        if ttl is not None:
            return ttl
        return self.default_ttl

    def _get_expires_at(self, ttl: Optional[float]) -> Optional[float]:
        actual_ttl = self._get_ttl(ttl)
        if actual_ttl is None:
            return None
        return time.time() + actual_ttl


class LRUCache(BaseCache[str, VT]):
    def __init__(
        self,
        maxsize: int = 1000,
        default_ttl: Optional[float] = None,
        thread_safe: bool = True
    ):
        super().__init__(maxsize, default_ttl, thread_safe)
        self._cache: OrderedDict[str, CacheEntry[VT]] = OrderedDict()

    def _lock_context(self):
        if self._lock:
            return self._lock
        return _NullContext()

    def get(self, key: str, default: Any = None) -> Optional[VT]:
        with self._lock_context():
            if key not in self._cache:
                self._stats.misses += 1
                return default

            entry = self._cache[key]

            if entry.is_expired():
                del self._cache[key]
                self._stats.expirations += 1
                self._stats.misses += 1
                return default

            entry.access_count += 1
            entry.last_accessed = time.time()
            self._cache.move_to_end(key)
            self._stats.hits += 1

            return entry.value

    def set(self, key: str, value: VT, ttl: Optional[float] = None) -> bool:
        with self._lock_context():
            expires_at = self._get_expires_at(ttl)

            if key in self._cache:
                self._cache.move_to_end(key)
            else:
                if len(self._cache) >= self.maxsize:
                    oldest_key, _ = self._cache.popitem(last=False)
                    self._stats.evictions += 1

            self._cache[key] = CacheEntry(
                key=key,
                value=value,
                expires_at=expires_at
            )
            self._stats.sets += 1

            return True

    def delete(self, key: str) -> bool:
        with self._lock_context():
            if key in self._cache:
                del self._cache[key]
                self._stats.deletes += 1
                return True
            return False

    def exists(self, key: str) -> bool:
        with self._lock_context():
            if key not in self._cache:
                return False

            entry = self._cache[key]
            if entry.is_expired():
                del self._cache[key]
                self._stats.expirations += 1
                return False

            return True

    def clear(self) -> int:
        with self._lock_context():
            count = len(self._cache)
            self._cache.clear()
            return count

    def keys(self) -> List[str]:
        with self._lock_context():
            return list(self._cache.keys())

    def get_many(self, keys: List[str]) -> Dict[str, VT]:
        result = {}
        for key in keys:
            value = self.get(key)
            if value is not None:
                result[key] = value
        return result

    def set_many(self, mapping: Dict[str, VT], ttl: Optional[float] = None) -> int:
        count = 0
        for key, value in mapping.items():
            if self.set(key, value, ttl):
                count += 1
        return count

    def delete_many(self, keys: List[str]) -> int:
        count = 0
        for key in keys:
            if self.delete(key):
                count += 1
        return count

    def expire(self, key: str, ttl: float) -> bool:
        with self._lock_context():
            if key not in self._cache:
                return False

            entry = self._cache[key]
            if entry.is_expired():
                del self._cache[key]
                self._stats.expirations += 1
                return False

            entry.expires_at = time.time() + ttl
            return True

    def ttl(self, key: str) -> Optional[float]:
        with self._lock_context():
            if key not in self._cache:
                return None

            entry = self._cache[key]
            if entry.is_expired():
                del self._cache[key]
                self._stats.expirations += 1
                return None

            return entry.remaining_ttl()

    def cleanup_expired(self) -> int:
        with self._lock_context():
            expired_keys = [
                key for key, entry in self._cache.items()
                if entry.is_expired()
            ]

            for key in expired_keys:
                del self._cache[key]

            count = len(expired_keys)
            self._stats.expirations += count
            return count

    def size(self) -> int:
        with self._lock_context():
            return len(self._cache)


class _NullContext:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


class DiskCache(BaseCache[str, VT]):
    def __init__(
        self,
        cache_dir: Union[str, Path],
        maxsize: int = 10000,
        default_ttl: Optional[float] = None,
        serializer: Union[str, CacheSerializer] = "pickle",
        thread_safe: bool = True
    ):
        super().__init__(maxsize, default_ttl, thread_safe)
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        if isinstance(serializer, str):
            self.serializer = get_serializer(serializer)
        else:
            self.serializer = serializer

        self._index_file = self.cache_dir / "_cache_index.json"
        self._index: Dict[str, Dict[str, Any]] = {}
        self._load_index()

    def _lock_context(self):
        if self._lock:
            return self._lock
        return _NullContext()

    def _load_index(self):
        if self._index_file.exists():
            try:
                with open(self._index_file, 'r', encoding='utf-8') as f:
                    self._index = json.load(f)
            except Exception:
                self._index = {}

    def _save_index(self):
        try:
            with open(self._index_file, 'w', encoding='utf-8') as f:
                json.dump(self._index, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _key_to_filename(self, key: str) -> str:
        key_hash = hashlib.sha256(key.encode('utf-8')).hexdigest()
        return f"{key_hash}.cache"

    def _get_cache_path(self, key: str) -> Path:
        filename = self._key_to_filename(key)
        return self.cache_dir / filename

    def get(self, key: str, default: Any = None) -> Optional[VT]:
        with self._lock_context():
            if key not in self._index:
                self._stats.misses += 1
                return default

            index_entry = self._index[key]
            expires_at = index_entry.get('expires_at')

            if expires_at is not None and time.time() > expires_at:
                self._delete_internal(key)
                self._stats.expirations += 1
                self._stats.misses += 1
                return default

            cache_path = self._get_cache_path(key)
            if not cache_path.exists():
                del self._index[key]
                self._save_index()
                self._stats.misses += 1
                return default

            try:
                with open(cache_path, 'rb') as f:
                    data = f.read()
                value = self.serializer.deserialize(data)

                index_entry['access_count'] = index_entry.get('access_count', 0) + 1
                index_entry['last_accessed'] = time.time()
                self._save_index()

                self._stats.hits += 1
                return value
            except Exception:
                self._delete_internal(key)
                self._stats.misses += 1
                return default

    def set(self, key: str, value: VT, ttl: Optional[float] = None) -> bool:
        with self._lock_context():
            if len(self._index) >= self.maxsize:
                self._evict_lru()

            expires_at = self._get_expires_at(ttl)
            cache_path = self._get_cache_path(key)

            try:
                data = self.serializer.serialize(value)
                with open(cache_path, 'wb') as f:
                    f.write(data)

                self._index[key] = {
                    'filename': self._key_to_filename(key),
                    'created_at': time.time(),
                    'expires_at': expires_at,
                    'access_count': 0,
                    'last_accessed': time.time()
                }
                self._save_index()
                self._stats.sets += 1
                return True
            except Exception:
                return False

    def _evict_lru(self) -> int:
        if not self._index:
            return 0

        sorted_keys = sorted(
            self._index.keys(),
            key=lambda k: self._index[k].get('last_accessed', 0)
        )

        evict_count = max(1, len(self._index) - self.maxsize // 2)
        evicted = 0

        for key in sorted_keys[:evict_count]:
            self._delete_internal(key)
            self._stats.evictions += 1
            evicted += 1

        return evicted

    def _delete_internal(self, key: str) -> bool:
        if key not in self._index:
            return False

        index_entry = self._index.pop(key)
        cache_path = self.cache_dir / index_entry['filename']

        try:
            if cache_path.exists():
                cache_path.unlink()
        except Exception:
            pass

        self._save_index()
        return True

    def delete(self, key: str) -> bool:
        with self._lock_context():
            if self._delete_internal(key):
                self._stats.deletes += 1
                return True
            return False

    def exists(self, key: str) -> bool:
        with self._lock_context():
            if key not in self._index:
                return False

            index_entry = self._index[key]
            expires_at = index_entry.get('expires_at')

            if expires_at is not None and time.time() > expires_at:
                self._delete_internal(key)
                self._stats.expirations += 1
                return False

            cache_path = self._get_cache_path(key)
            return cache_path.exists()

    def clear(self) -> int:
        with self._lock_context():
            count = len(self._index)

            for index_entry in self._index.values():
                try:
                    cache_path = self.cache_dir / index_entry['filename']
                    if cache_path.exists():
                        cache_path.unlink()
                except Exception:
                    pass

            self._index.clear()
            self._save_index()

            return count

    def keys(self) -> List[str]:
        with self._lock_context():
            return list(self._index.keys())

    def get_many(self, keys: List[str]) -> Dict[str, VT]:
        result = {}
        for key in keys:
            value = self.get(key)
            if value is not None:
                result[key] = value
        return result

    def set_many(self, mapping: Dict[str, VT], ttl: Optional[float] = None) -> int:
        count = 0
        for key, value in mapping.items():
            if self.set(key, value, ttl):
                count += 1
        return count

    def delete_many(self, keys: List[str]) -> int:
        count = 0
        for key in keys:
            if self.delete(key):
                count += 1
        return count

    def expire(self, key: str, ttl: float) -> bool:
        with self._lock_context():
            if key not in self._index:
                return False

            index_entry = self._index[key]
            expires_at = index_entry.get('expires_at')

            if expires_at is not None and time.time() > expires_at:
                self._delete_internal(key)
                self._stats.expirations += 1
                return False

            index_entry['expires_at'] = time.time() + ttl
            self._save_index()
            return True

    def ttl(self, key: str) -> Optional[float]:
        with self._lock_context():
            if key not in self._index:
                return None

            index_entry = self._index[key]
            expires_at = index_entry.get('expires_at')

            if expires_at is None:
                return None

            if time.time() > expires_at:
                self._delete_internal(key)
                self._stats.expirations += 1
                return None

            return expires_at - time.time()

    def cleanup_expired(self) -> int:
        with self._lock_context():
            expired_keys = [
                key for key, entry in self._index.items()
                if entry.get('expires_at') is not None and time.time() > entry['expires_at']
            ]

            for key in expired_keys:
                self._delete_internal(key)

            count = len(expired_keys)
            self._stats.expirations += count
            return count

    def size(self) -> int:
        with self._lock_context():
            return len(self._index)

    def close(self) -> None:
        super().close()
        self._save_index()


class MultiLevelCache(BaseCache[str, VT]):
    def __init__(
        self,
        levels: Optional[List[BaseCache[str, VT]]] = None,
        maxsize: int = 1000,
        default_ttl: Optional[float] = None,
        thread_safe: bool = True
    ):
        super().__init__(maxsize, default_ttl, thread_safe)
        self._levels: List[BaseCache[str, VT]] = levels or []

    def add_level(self, cache: BaseCache[str, VT], position: Optional[int] = None) -> None:
        if self._lock:
            with self._lock:
                if position is not None:
                    self._levels.insert(position, cache)
                else:
                    self._levels.append(cache)
        else:
            if position is not None:
                self._levels.insert(position, cache)
            else:
                self._levels.append(cache)

    def get(self, key: str, default: Any = None) -> Optional[VT]:
        for i, level in enumerate(self._levels):
            value = level.get(key, _SENTINEL)
            if value is not _SENTINEL:
                if i > 0:
                    for upper_level in self._levels[:i]:
                        upper_level.set(key, value, self.default_ttl)
                self._stats.hits += 1
                return value

        self._stats.misses += 1
        return default

    def set(self, key: str, value: VT, ttl: Optional[float] = None) -> bool:
        success = True
        for level in self._levels:
            if not level.set(key, value, ttl):
                success = False
        self._stats.sets += 1
        return success

    def delete(self, key: str) -> bool:
        success = False
        for level in self._levels:
            if level.delete(key):
                success = True
        if success:
            self._stats.deletes += 1
        return success

    def exists(self, key: str) -> bool:
        for level in self._levels:
            if level.exists(key):
                return True
        return False

    def clear(self) -> int:
        count = 0
        for level in self._levels:
            count += level.clear()
        return count

    def keys(self) -> List[str]:
        all_keys = set()
        for level in self._levels:
            all_keys.update(level.keys())
        return list(all_keys)

    def get_many(self, keys: List[str]) -> Dict[str, VT]:
        result = {}
        for key in keys:
            value = self.get(key)
            if value is not None:
                result[key] = value
        return result

    def set_many(self, mapping: Dict[str, VT], ttl: Optional[float] = None) -> int:
        count = 0
        for key, value in mapping.items():
            if self.set(key, value, ttl):
                count += 1
        return count

    def delete_many(self, keys: List[str]) -> int:
        count = 0
        for key in keys:
            if self.delete(key):
                count += 1
        return count

    def expire(self, key: str, ttl: float) -> bool:
        success = False
        for level in self._levels:
            if level.expire(key, ttl):
                success = True
        return success

    def ttl(self, key: str) -> Optional[float]:
        for level in self._levels:
            ttl_value = level.ttl(key)
            if ttl_value is not None:
                return ttl_value
        return None

    def cleanup_expired(self) -> int:
        count = 0
        for level in self._levels:
            count += level.cleanup_expired()
        self._stats.expirations += count
        return count

    def size(self) -> int:
        return sum(level.size() for level in self._levels)

    def stats(self) -> CacheStats:
        combined = CacheStats()
        for level in self._levels:
            level_stats = level.stats()
            combined.hits += level_stats.hits
            combined.misses += level_stats.misses
            combined.evictions += level_stats.evictions
            combined.expirations += level_stats.expirations
            combined.sets += level_stats.sets
            combined.deletes += level_stats.deletes
        return combined

    def reset_stats(self) -> None:
        for level in self._levels:
            level.reset_stats()

    def close(self) -> None:
        super().close()
        for level in self._levels:
            level.close()


_SENTINEL = object()


def default_key_generator(func: Callable, *args, **kwargs) -> str:
    key_parts = [func.__module__, func.__name__]

    for arg in args:
        try:
            key_parts.append(str(arg))
        except Exception:
            key_parts.append(repr(arg))

    for k, v in sorted(kwargs.items()):
        try:
            key_parts.append(f"{k}={v}")
        except Exception:
            key_parts.append(f"{k}={repr(v)}")

    key_string = "|".join(key_parts)
    return hashlib.md5(key_string.encode('utf-8')).hexdigest()


def cached(
    cache: Optional[BaseCache] = None,
    ttl: Optional[float] = None,
    key_generator: Optional[Callable[..., str]] = None,
    maxsize: int = 1000
):
    if cache is None:
        cache = LRUCache(maxsize=maxsize)

    key_gen = key_generator or default_key_generator

    def decorator(func: Callable) -> Callable:
        if asyncio.iscoroutinefunction(func):
            @wraps(func)
            async def async_wrapper(*args, **kwargs):
                cache_key = key_gen(func, *args, **kwargs)

                result = cache.get(cache_key, _SENTINEL)
                if result is not _SENTINEL:
                    return result

                result = await func(*args, **kwargs)
                cache.set(cache_key, result, ttl)
                return result

            return async_wrapper
        else:
            @wraps(func)
            def sync_wrapper(*args, **kwargs):
                cache_key = key_gen(func, *args, **kwargs)

                result = cache.get(cache_key, _SENTINEL)
                if result is not _SENTINEL:
                    return result

                result = func(*args, **kwargs)
                cache.set(cache_key, result, ttl)
                return result

            return sync_wrapper

    return decorator


class CacheDecorator:
    def __init__(
        self,
        cache: Optional[BaseCache] = None,
        ttl: Optional[float] = None,
        key_generator: Optional[Callable[..., str]] = None,
        maxsize: int = 1000
    ):
        if cache is None:
            cache = LRUCache(maxsize=maxsize)
        self.cache = cache
        self.ttl = ttl
        self.key_generator = key_generator or default_key_generator

    def __call__(self, func: Callable) -> Callable:
        return cached(
            cache=self.cache,
            ttl=self.ttl,
            key_generator=self.key_generator
        )(func)

    def invalidate(self, func: Callable, *args, **kwargs) -> bool:
        cache_key = self.key_generator(func, *args, **kwargs)
        return self.cache.delete(cache_key)

    def invalidate_all(self) -> int:
        return self.cache.clear()

    def stats(self) -> CacheStats:
        return self.cache.stats()


class AsyncCache:
    def __init__(
        self,
        sync_cache: Optional[BaseCache] = None,
        maxsize: int = 1000,
        default_ttl: Optional[float] = None
    ):
        self._sync_cache = sync_cache or LRUCache(maxsize=maxsize, default_ttl=default_ttl)
        self._async_lock = asyncio.Lock()

    async def get(self, key: str, default: Any = None) -> Any:
        async with self._async_lock:
            return self._sync_cache.get(key, default)

    async def set(self, key: str, value: Any, ttl: Optional[float] = None) -> bool:
        async with self._async_lock:
            return self._sync_cache.set(key, value, ttl)

    async def delete(self, key: str) -> bool:
        async with self._async_lock:
            return self._sync_cache.delete(key)

    async def exists(self, key: str) -> bool:
        async with self._async_lock:
            return self._sync_cache.exists(key)

    async def clear(self) -> int:
        async with self._async_lock:
            return self._sync_cache.clear()

    async def keys(self) -> List[str]:
        async with self._async_lock:
            return self._sync_cache.keys()

    async def get_many(self, keys: List[str]) -> Dict[str, Any]:
        async with self._async_lock:
            return self._sync_cache.get_many(keys)

    async def set_many(self, mapping: Dict[str, Any], ttl: Optional[float] = None) -> int:
        async with self._async_lock:
            return self._sync_cache.set_many(mapping, ttl)

    async def delete_many(self, keys: List[str]) -> int:
        async with self._async_lock:
            return self._sync_cache.delete_many(keys)

    async def expire(self, key: str, ttl: float) -> bool:
        async with self._async_lock:
            return self._sync_cache.expire(key, ttl)

    async def ttl(self, key: str) -> Optional[float]:
        async with self._async_lock:
            return self._sync_cache.ttl(key)

    async def cleanup_expired(self) -> int:
        async with self._async_lock:
            return self._sync_cache.cleanup_expired()

    async def size(self) -> int:
        async with self._async_lock:
            return self._sync_cache.size()

    def stats(self) -> CacheStats:
        return self._sync_cache.stats()

    def reset_stats(self) -> None:
        self._sync_cache.reset_stats()


def create_memory_cache(maxsize: int = 1000, default_ttl: Optional[float] = None) -> LRUCache:
    return LRUCache(maxsize=maxsize, default_ttl=default_ttl)


def create_disk_cache(
    cache_dir: Union[str, Path],
    maxsize: int = 10000,
    default_ttl: Optional[float] = None,
    serializer: str = "pickle"
) -> DiskCache:
    return DiskCache(
        cache_dir=cache_dir,
        maxsize=maxsize,
        default_ttl=default_ttl,
        serializer=serializer
    )


def create_multi_level_cache(
    memory_maxsize: int = 1000,
    disk_dir: Optional[Union[str, Path]] = None,
    disk_maxsize: int = 10000,
    default_ttl: Optional[float] = None
) -> MultiLevelCache:
    multi_cache = MultiLevelCache(default_ttl=default_ttl)

    memory_cache = LRUCache(maxsize=memory_maxsize, default_ttl=default_ttl)
    multi_cache.add_level(memory_cache)

    if disk_dir:
        disk_cache = DiskCache(
            cache_dir=disk_dir,
            maxsize=disk_maxsize,
            default_ttl=default_ttl
        )
        multi_cache.add_level(disk_cache)

    return multi_cache
