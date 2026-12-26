"""SQLite connection wrapper that finalizes tracked cursors before closing.

Python's ``sqlite3.Connection.close()`` delegates to ``sqlite3_close_v2()``,
which defers closing the underlying file descriptor and releasing ``SHARED``
locks while any unexhausted ``sqlite3.Cursor`` remains alive in a stack frame
or exception traceback. Explicitly closing every tracked cursor before commit,
rollback, and close guarantees rollback-journal stores never leak locks past
their context-manager boundary.
"""

from __future__ import annotations

import sqlite3
import weakref
from typing import Any

_UNSET = object()


class TrackedSQLiteConnection(sqlite3.Connection):
    """``sqlite3.Connection`` subclass that closes all live cursors on exit."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._tracked_cursors: weakref.WeakSet[sqlite3.Cursor] = weakref.WeakSet()

    def _track(self, cursor: sqlite3.Cursor) -> sqlite3.Cursor:
        self._tracked_cursors.add(cursor)
        return cursor

    def cursor(self, factory: Any = _UNSET) -> Any:
        created = super().cursor() if factory is _UNSET else super().cursor(factory)
        return self._track(created)

    def execute(self, sql: str, parameters: Any = _UNSET) -> sqlite3.Cursor:
        created = super().execute(sql) if parameters is _UNSET else super().execute(sql, parameters)
        return self._track(created)

    def executemany(self, sql: str, seq_of_parameters: Any) -> sqlite3.Cursor:
        return self._track(super().executemany(sql, seq_of_parameters))

    def executescript(self, sql_script: str) -> sqlite3.Cursor:
        return self._track(super().executescript(sql_script))

    def close_cursors(self) -> None:
        cursors = list(self._tracked_cursors)
        self._tracked_cursors.clear()
        for cursor in cursors:
            try:
                cursor.close()
            except sqlite3.Error:
                pass

    def close(self) -> None:
        try:
            self.close_cursors()
        finally:
            super().close()
