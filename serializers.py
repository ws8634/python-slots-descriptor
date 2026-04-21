import json
import pickle
import base64
from abc import ABC, abstractmethod
from typing import Any, Optional
from datetime import datetime


class CacheSerializer(ABC):
    @abstractmethod
    def serialize(self, data: Any) -> bytes:
        pass

    @abstractmethod
    def deserialize(self, data: bytes) -> Any:
        pass

    @property
    @abstractmethod
    def format_name(self) -> str:
        pass


class JSONSerializer(CacheSerializer):
    def __init__(self, ensure_ascii: bool = False, indent: Optional[int] = None):
        self.ensure_ascii = ensure_ascii
        self.indent = indent

    @property
    def format_name(self) -> str:
        return "json"

    def serialize(self, data: Any) -> bytes:
        serializable_data = self._make_serializable(data)
        return json.dumps(
            serializable_data,
            ensure_ascii=self.ensure_ascii,
            indent=self.indent
        ).encode("utf-8")

    def deserialize(self, data: bytes) -> Any:
        return json.loads(data.decode("utf-8"))

    def _make_serializable(self, obj: Any) -> Any:
        if isinstance(obj, (str, int, float, bool, type(None))):
            return obj
        elif isinstance(obj, datetime):
            return {"__type__": "datetime", "value": obj.isoformat()}
        elif isinstance(obj, dict):
            return {k: self._make_serializable(v) for k, v in obj.items()}
        elif isinstance(obj, (list, tuple)):
            return [self._make_serializable(item) for item in obj]
        elif isinstance(obj, set):
            return {"__type__": "set", "value": [self._make_serializable(item) for item in obj]}
        else:
            try:
                return str(obj)
            except Exception:
                return {"__type__": "unknown", "value": repr(obj)}


class PickleSerializer(CacheSerializer):
    def __init__(self, protocol: int = pickle.HIGHEST_PROTOCOL):
        self.protocol = protocol

    @property
    def format_name(self) -> str:
        return "pickle"

    def serialize(self, data: Any) -> bytes:
        return pickle.dumps(data, protocol=self.protocol)

    def deserialize(self, data: bytes) -> Any:
        return pickle.loads(data)


class Base64Serializer(CacheSerializer):
    def __init__(self, inner_serializer: Optional[CacheSerializer] = None):
        self.inner = inner_serializer or PickleSerializer()

    @property
    def format_name(self) -> str:
        return f"base64_{self.inner.format_name}"

    def serialize(self, data: Any) -> bytes:
        inner_data = self.inner.serialize(data)
        return base64.b64encode(inner_data)

    def deserialize(self, data: bytes) -> Any:
        inner_data = base64.b64decode(data)
        return self.inner.deserialize(inner_data)


def get_serializer(format_type: str = "json") -> CacheSerializer:
    format_type = format_type.lower()
    if format_type == "json":
        return JSONSerializer()
    elif format_type == "pickle":
        return PickleSerializer()
    elif format_type == "base64":
        return Base64Serializer()
    elif format_type == "base64_json":
        return Base64Serializer(JSONSerializer())
    else:
        raise ValueError(f"Unknown serializer format: {format_type}")
