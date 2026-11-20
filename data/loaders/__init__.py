from .base import DatasetLoader, DocRecord, ProjectRecord


def get_loader(name: str, **kw) -> DatasetLoader:
    if name == "worldbank":
        from .worldbank import WorldBankLoader
        return WorldBankLoader(**kw)
    raise SystemExit(f"unknown loader {name!r}; available: worldbank")
