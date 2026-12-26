"""Polymorphic registry mapping `source_type` identifiers to DataSourceAdapter instances."""

from app.domain.errors import ValidationFailedError
from app.domain.ports import DataSourceAdapter


class DataSourceRegistry:
    """Registry allowing new platform adapters to be plugged in with zero service edits."""

    def __init__(self) -> None:
        self._adapters: dict[str, DataSourceAdapter] = {}

    def register(self, adapter: DataSourceAdapter) -> None:
        key = adapter.source_type.strip().lower()
        self._adapters[key] = adapter

    def get(self, source_type: str) -> DataSourceAdapter:
        key = source_type.strip().lower()
        adapter = self._adapters.get(key)
        if adapter is None:
            supported = ", ".join(sorted(self._adapters)) or "none"
            raise ValidationFailedError(
                f"Unsupported source_type '{source_type}'. Supported types: {supported}"
            )
        return adapter

    def list_types(self) -> list[str]:
        return sorted(self._adapters.keys())
