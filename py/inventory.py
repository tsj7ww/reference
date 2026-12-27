import hashlib
import json
import logging
import pickle
from datetime import date, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import polars as pl
import pyarrow as pa
import pandas as pd
import pyarrow.dataset as pds
import sqlglot
import yaml
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers

logger = logging.getLogger(__name__)
Backend = Literal["snowflake", "duckdb", "datalake"]








def _hash_string(string: str, length: int = 64) -> str:
    return hashlib.sha256(string.encode("utf-8")).hexdigest()[:length]


def _normalize_sql(sql: str, dialect: str) -> str | None:
    try:
        statements = [s for s in sqlglot.parse(sql, read=dialect) if s is not None]
        return ";\n".join(
            normalize_identifiers(s, dialect=dialect).sql(
                dialect=dialect, comments=False, identify=True
            )
            for s in statements
        )
    except Exception:
        return None


def _filters_str(filters) -> str | None:
    if filters is None:
        return "<<no filters provided>>"
    if not isinstance(filters, (list, tuple)):
        filters = [filters]
    if not filters:
        return "<<no filters provided>>"
    methods = [
        lambda x: "|".join(i.meta.serialize().hex() for i in x),
        lambda x: "|".join(pickle.dumps(i).hex() for i in x),
        lambda x: "|".join(str(i) for i in x),
    ]
    for method in methods:
        try:
            return method(filters)
        except Exception:
            pass
    return None


def _table_id(table) -> str | None:
    if isinstance(table, (Path, str)):
        return str(table)
    if isinstance(table, pd.DataFrame):
        return f"Schema: {table.dtypes.to_dict()}, Rows: {table.shape[0]}"
    if isinstance(table, pl.DataFrame):
        return f"Schema: {table.collect_schema()}, Rows: {table.height}"
    if hasattr(table, "location"):
        return _get_dataset_id(table)
    if isinstance(table, (tuple, list)):
        if table and isinstance(table[0], (str, Path)):
            return "|".join(str(i) for i in table)
        return None
    try:
        return str(type(table).__name__)
    except Exception:
        return None

def hash_snowflake(query: str, connection_kwargs: dict | None) -> str:
    sql = _normalize_sql(query, "snowflake") or query.strip()
    keep = ("database", "schema")
    connection_kwargs = connection_kwargs or {}
    conn_str = str({k: connection_kwargs.get(k, "<<no value provided>>") for k in keep})
    return _hash_string(sql + conn_str)


def hash_onelake(dataset, filters) -> str:
    dataset_id = _get_dataset_id(dataset) or "<<unable to get dataset id>>"
    filter_str = _filters_str(filters) or "<<unable to stringify filters>>"
    return _hash_string(dataset_id + filter_str)


def hash_duckdb(query: str, tables: dict) -> str:
    string = _normalize_sql(query, "duckdb") or query.strip()
    for name, table in tables.items():
        string += f" Table name: {name}, Data: "
        string += _table_id(table) or "<<unable to hash this table>>"
    return _hash_string(string)









    


    


class Inventory:
    """Best-effort warning when cached data may not match the function inputs."""

    path = Path.home() / "package_name/inventory.yaml"

    def __init__(self, path: Path, backend: Backend, **inputs):
        self.path_file = path.expanduser().resolve()
        self.key = str(self.path_file)
        self.backend = backend
        self.inputs = inputs
        self._hash = None

    @classmethod
    def load(cls) -> dict[str, str]:
        if not cls.path.exists():
            return {}
        try:
            return yaml.safe_load(cls.path.read_text()) or {}
        except (OSError, yaml.YAMLError):
            logger.warning("Could not read %s.", cls.path, exc_info=True)
            return {}

    @classmethod
    def write(cls, entries: dict) -> None:
        try:
            cls.path.parent.mkdir(parents=True, exist_ok=True)
            cls.path.write_text(yaml.safe_dump(entries))
        except OSError:
            logger.warning("Could not write %s.", cls.path, exc_info=True)

    def delete(self) -> None:
        entries = self.load()
        entries.pop(self.key, None)
        self.write(entries)

    def put(self) -> None:
        if self.hash is None:
            self.delete()
            return
        self.write(self.load() | {self.key: self.hash})

    @property
    def exists(self) -> bool:
        return self.key in self.load()

    @property
    def hash(self) -> str:
        if self._hash is None:
            try:
                self._hash = self.hash_fn(**self.inputs)
            except Exception:
                logger.warning("Could not hash inputs for %s.", self.path_file.name, exc_info=True)
        return self._hash

    @property
    def hash_fn(self):
        match self.backend:
            case "snowflake":
                from .core.sf_utils import hash_snowflake
                return hash_snowflake
            case "duckdb":
                from .core.sql_utils import hash_duckdb
                return hash_duckdb
            case "datalake":
                from .core.ol_utils import hash_onelake
                return hash_onelake
            case _:
                raise ValueError(f"Unknown backend {self.backend}")

    def verify(self) -> bool:
        saved = self.load().get(self.key)
        if saved is None:
            logger.warning("No record of how %s was created.", self.path_file.name)
        elif saved != self.hash:
            logger.warning("%s may have been created from different inputs.", self.path_file.name)
        else:
            return True
        return False

    def log_creation_dttm(self) -> None:
        created_at = FileManager.created_at(self.path_file)
        et = ZoneInfo("America/New_York")
        dttm = datetime.fromtimestamp(created_at, tz=et)
        dttm_str = dttm.strftime("%Y-%m-%d %H:%M %Z")
        logger.info("File %s created at %s", self.path_file.name, dttm_str)

    def manage(self, overwrite: bool) -> bool:
        if self.path_file.exists():
            if overwrite:
                FileManager.delete(self.path_file)
                self.delete()
            else:
                self.log_creation_dttm()
                self.verify()
                return True # indicates to use file as cache data
        FileManager.mkdir(self.path_file)
        self.put()
        return False # indicates to not use file as cache data




    
### EITHER
# path required - data lake pyarrow + duckdb only
if not isinstance(path, Path):
    raise ValueError("Path is required for this function")
### OR
# path is not required, put this code under `if isinstance(path, Path): ...`
if isinstance(path, Path):
    ## put code under here




inv = Inventory(path, "duckdb", query=query, tables=tables)
if inv.manage(overwrite):
    return _lowercase_columns(pl.scan_parquet(path))
## actually create the data file
return _lowercase_columns(pl.scan_parquet(path))
