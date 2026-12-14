"""Simple file management helpers with per-path retention settings."""

import logging
import shutil
import time
import warnings
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Literal
from types import MethodType

import psutil
import pyarrow.parquet as pq

logger = logging.getLogger(__name__)


Folder = Literal["tmp", "home", "workspace"]
PATHS: dict[Folder, Path] = {
    "tmp": Path("/tmp"),
    "home": Path.home(),
    "workspace": Path.home() / "workspace",
}


class hybridmethod:
    """Passes the instance when called on one, otherwise the class."""
    def __init__(self, func):
        self.func = func

    def __get__(self, obj, cls):
        return MethodType(self.func, cls if obj is None else obj)


@dataclass
class ManagedPathConfig:
    name: Folder
    path: Path | str
    expire_hrs: int = 4


class ManagedPath:
    """A folder of datasets, stored as ./name.parquet or ./name/*.parquet."""

    max_days: int = 8
    subfolder: str = "data_files"

    def __init__(self, config: ManagedPathConfig):
        self.config = config
        self.name = config.name
        self.path = (Path(config.path).expanduser() / self.subfolder).resolve()
        self.path.mkdir(parents=True, exist_ok=True)
        self.retention = self._get_retention(config.expire_hrs)

    def _get_retention(self, expire_hrs: int | None) -> timedelta:
        max_hrs = self.max_days * 24
        if hrs <= 0:
            raise ValueError("`expire_hrs` must be greater than 0")
        if expire_hrs > max_hrs:
            warnings.warn(
                f"Data is stored locally for a maximum of {self.max_days} days. "
                "Store long term files in `~/workspace`.",
                UserWarning,
                stacklevel=3,
            )
        return timedelta(hours=min(expire_hrs, max_hrs))

    # --- contents ---
    @property
    def parquet(self) -> list[Path]:
        return sorted(self.path.glob("*.parquet"))

    @property
    def folders(self) -> list[Path]:
        return sorted(p for p in self.path.iterdir() if p.is_dir())

    @property
    def datasets(self) -> list[Path]:
        """Top-level parquet files and dataset folders."""
        return self.parquet + self.folders

    # --- expiry ---
    @staticmethod
    def created_at(path: Path) -> float:
        """Creation time if the OS reports it, otherwise last metadata change."""
        stat = path.stat()
        return getattr(stat, "st_birthtime", stat.st_ctime)

    def find_expired(self) -> list[Path]:
        cutoff = time.time() - self.retention.total_seconds()
        return [p for p in self.datasets if self.created_at(p) < cutoff]

    def delete_expired(self) -> list[Path]:
        expired = self.find_expired()
        for path in expired:
            self.delete_path(path)
            logger.info("Deleted expired dataset %s", path)
        return expired

    # --- create / delete ---
    @hybridmethod
    def create_dir(self_or_cls, path: Path | str) -> Path:
        if isinstance(self_or_cls, ManagedPath): # called on an instance
            path = self_or_cls.resolve(path)
        path = Path(path).expanduser().resolve()
        path.mkdir(parents=True, exist_ok=True)
        return path

    @hybridmethod
    def delete_path(self_or_cls, path: Path | str) -> None:
        if isinstance(self_or_cls, ManagedPath): # called on an instance
            path = self_or_cls.resolve(path)
        path = Path(path).expanduser().resolve()
        if path in (Path(path.anchor), Path.home()):
            raise ValueError(f"Refusing to delete {path}")
        if path.is_dir():
            shutil.rmtree(path)
        elif path.is_file():
            path.unlink()
        else:
            raise FileNotFoundError(path)

    def resolve(self, path: Path | str) -> Path:
        """Resolve `path` inside self.path"""
        path = str(path).strip(" /")
        if not path:
            raise ValueError("`path` must contain a value.")
        return (self.path / path).resolve()


class FileManager:
    """Routes file operations to the right ManagedPath and checks RAM use."""

    memory_warn_threshold: float = 0.6
    parquet_multiplier: float = 1.5

    def __init__(self, paths: list[ManagedPath] | None = None):
        if paths is None:
            paths = [ManagedPathConfig(k, v) for k, v in PATHS.items()]
        self.folders = {p.name: p for p in paths}
        self.cleanup()

    def cleanup(self) -> list[Path]:
        """Delete expired datasets in every managed folder."""
        return [f for p in self.folders.values() for f in p.delete_expired()]

    def create_dir(self, path: Path | str, folder: Folder = "tmp") -> Path:
        return ManagedPath.create_dir(self.folders[folder].resolve(path))

    def delete_path(self, path: Path | str, folder: Folder = "tmp") -> None:
        ManagedPath.delete_path(self.folders[folder].resolve(path))

    @staticmethod
    def parquet_size(path: Path | str) -> int:
        """Uncompressed size in bytes of a parquet file or a folder of parquet files."""
        path = Path(path)
        files = path.glob("*.parquet") if path.is_dir() else [path]
        return sum(
            meta.row_group(i).total_byte_size
            for f in files
            for meta in [pq.read_metadata(f)]
            for i in range(meta.num_row_groups)
        )

    def parquet_ram_warn(
        self, path: Path | str, folder: Folder = "tmp", threshold: float | None = None
    ) -> None:
        path = self.folders[folder].resolve(path)
        available = psutil.virtual_memory().available
        parquet = self.parquet_size(path) * self.parquet_multiplier
        threshold = threshold or self.memory_warn_threshold
        if (parquet / available) >= threshold:
            warnings.warn(
                f"This dataset is over {threshold:.0%} of available RAM. "
                "Apply Polars filters with `.filter(...)` and use "
                "`.collect(engine='streaming')` when collecting the data.",
                UserWarning,
                stacklevel=2,
            )
