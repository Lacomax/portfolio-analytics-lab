"""
File I/O Utilities with Safe Locking Pattern

Code Duplication FIX (2026-01-20): Consolidates file locking pattern from multiple files.

Usage:
    from src.utils.file_io import safe_read_json, safe_write_json, atomic_write_json

    # Read with file lock
    data = safe_read_json(path, timeout=10)

    # Write with file lock and atomic operation
    success = safe_write_json(path, data, timeout=10)

    # Atomic write without external lock
    success = atomic_write_json(path, data)
"""

import json
import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Try to import filelock, fall back gracefully if unavailable
try:
    import filelock

    FILE_LOCK_AVAILABLE = True
except ImportError:
    import types as _types

    filelock = _types.ModuleType("filelock")  # stub for type checker
    FILE_LOCK_AVAILABLE = False
    logger.critical(
        "filelock not available - concurrent file access UNPROTECTED. "
        "Install with: pip install filelock"
    )


@contextmanager
def safe_file_lock(path: str | Path, timeout: float = 10.0) -> Iterator[Any]:
    """
    Context manager for safe file locking with timeout.

    If filelock is not available, yields without locking.

    Args:
        path: Path to the file to lock (adds .lock suffix)
        timeout: Lock acquisition timeout in seconds

    Yields:
        Lock context (or None if filelock unavailable)

    Raises:
        filelock.Timeout: If lock cannot be acquired within timeout
    """
    if FILE_LOCK_AVAILABLE:
        lock_path = str(path) + ".lock"
        lock = filelock.FileLock(lock_path, timeout=timeout)
        try:
            with lock:
                yield lock
        except filelock.Timeout:
            logger.error(f"Could not acquire file lock for {path} within {timeout}s")
            raise
    else:
        # No locking available, proceed without
        yield None


def safe_read_json(
    path: str | Path,
    timeout: float = 10.0,
    default: Any | None = None,
    encoding: str = "utf-8",
) -> Any | None:
    """
    Read JSON file with optional file locking.

    Args:
        path: Path to the JSON file
        timeout: Lock timeout in seconds
        default: Default value if file doesn't exist or read fails
        encoding: File encoding

    Returns:
        Parsed JSON data or default value
    """
    path = Path(path)

    if not path.exists():
        return default

    try:
        with safe_file_lock(path, timeout):
            content = path.read_text(encoding=encoding)
            return json.loads(content)
    except json.JSONDecodeError as e:
        logger.warning(f"Invalid JSON in {path}: {e}")
        return default
    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.error(f"Timeout acquiring lock for {path}")
        else:
            logger.error(f"Error reading {path}: {type(e).__name__}: {e}")
        return default


def safe_write_json(
    path: str | Path,
    data: Any,
    timeout: float = 10.0,
    indent: int = 2,
    encoding: str = "utf-8",
    default: Any = str,
    max_retries: int = 3,
) -> bool:
    """
    Write JSON file with file locking and atomic operation.

    Uses temp file + atomic rename pattern for data safety.
    Includes retry logic for cloud sync conflicts (OneDrive/Dropbox).

    Args:
        path: Path to the JSON file
        data: Data to serialize as JSON
        timeout: Lock timeout in seconds
        indent: JSON indentation
        encoding: File encoding
        default: JSON serializer default function
        max_retries: Max retry attempts for PermissionError (cloud sync conflicts)

    Returns:
        True if write succeeded, False otherwise
    """
    path = Path(path)

    try:
        # Ensure parent directory exists before any file operations
        path.parent.mkdir(parents=True, exist_ok=True)

        with safe_file_lock(path, timeout):
            # Write to temp file first
            temp_file = path.with_suffix(".json.tmp")
            try:
                temp_file.write_text(
                    json.dumps(data, indent=indent, default=default), encoding=encoding
                )

                # Atomic rename with retry for cloud sync conflicts (OneDrive/Dropbox)
                # FIX (2026-02-02): OneDrive locks files during sync, causing PermissionError
                last_error = None
                for attempt in range(max_retries):
                    try:
                        temp_file.replace(path)
                        return True
                    except PermissionError as e:
                        last_error = e
                        if attempt < max_retries - 1:
                            # Exponential backoff: 0.1s, 0.2s, 0.4s
                            wait_time = 0.1 * (2**attempt)
                            logger.debug(
                                f"Retry {attempt + 1}/{max_retries} for {path} "
                                f"(PermissionError, waiting {wait_time}s)"
                            )
                            time.sleep(wait_time)

                # All retries failed, try direct write as fallback
                logger.critical(
                    f"Atomic rename failed for {path} after retries, "
                    f"using NON-ATOMIC direct write (data integrity risk)"
                )
                try:
                    path.write_text(
                        json.dumps(data, indent=indent, default=default), encoding=encoding
                    )
                    # Clean up temp file
                    if temp_file.exists():
                        temp_file.unlink()
                    return True
                except Exception as fallback_error:
                    logger.error(f"Fallback write also failed: {fallback_error}")
                    raise last_error from fallback_error  # type: ignore[misc]
            except Exception:
                # M10 fix: Clean temp file on any failure
                if temp_file.exists():
                    try:
                        temp_file.unlink()
                    except OSError:
                        pass
                raise

    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.error(f"Timeout acquiring lock for {path}")
        else:
            logger.error(f"Error writing {path}: {type(e).__name__}: {e}")
        return False


def atomic_write_json(
    path: str | Path,
    data: Any,
    indent: int = 2,
    encoding: str = "utf-8",
    default: Any = str,
    max_retries: int = 3,
) -> bool:
    """
    Atomic JSON write without external locking.

    Writes to temp file and atomically renames to target.
    Does NOT use file locking - use safe_write_json if locking needed.
    Includes retry logic for cloud sync conflicts (OneDrive/Dropbox).

    Args:
        path: Path to the JSON file
        data: Data to serialize as JSON
        indent: JSON indentation
        encoding: File encoding
        default: JSON serializer default function
        max_retries: Max retry attempts for PermissionError (cloud sync conflicts)

    Returns:
        True if write succeeded, False otherwise
    """
    path = Path(path)

    try:
        # Ensure parent directory exists before any file operations
        path.parent.mkdir(parents=True, exist_ok=True)

        # Write to temp file in same directory (for atomic rename)
        temp_file = path.with_suffix(".json.tmp")
        try:
            temp_file.write_text(
                json.dumps(data, indent=indent, default=default), encoding=encoding
            )

            # Atomic rename with retry for cloud sync conflicts
            # FIX (2026-02-02): OneDrive locks files during sync
            for attempt in range(max_retries):
                try:
                    temp_file.replace(path)
                    return True
                except PermissionError:
                    if attempt < max_retries - 1:
                        wait_time = 0.1 * (2**attempt)
                        time.sleep(wait_time)

            # Fallback to direct write
            logger.critical(
                f"Atomic rename failed for {path} after retries, "
                f"using NON-ATOMIC direct write (data integrity risk)"
            )
            path.write_text(
                json.dumps(data, indent=indent, default=default), encoding=encoding
            )
            if temp_file.exists():
                temp_file.unlink()
            return True
        except Exception:
            # M10 fix: Clean temp file on any failure
            if temp_file.exists():
                try:
                    temp_file.unlink()
                except OSError:
                    pass
            raise

    except Exception as e:
        logger.error(f"Error atomically writing {path}: {type(e).__name__}: {e}")
        return False


def append_jsonl(
    path: str | Path,
    record: dict[str, Any],
    timeout: float = 5.0,
    encoding: str = "utf-8",
    default: Any = str,
) -> bool:
    """
    Append a record to a JSONL (JSON Lines) file with optional locking.

    Args:
        path: Path to the JSONL file
        record: Dictionary to append as JSON line
        timeout: Lock timeout in seconds
        encoding: File encoding
        default: JSON serializer default function

    Returns:
        True if append succeeded, False otherwise
    """
    path = Path(path)

    try:
        with safe_file_lock(path, timeout):
            with path.open("a", encoding=encoding) as f:
                f.write(json.dumps(record, default=default) + "\n")
            return True
    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.error(f"Timeout acquiring lock for {path}")
        else:
            logger.error(f"Error appending to {path}: {type(e).__name__}: {e}")
        return False


def read_jsonl(path: str | Path, timeout: float = 10.0, encoding: str = "utf-8") -> list[Any]:
    """
    Read all records from a JSONL (JSON Lines) file.

    Args:
        path: Path to the JSONL file
        timeout: Lock timeout in seconds
        encoding: File encoding

    Returns:
        List of parsed records (empty list if file doesn't exist)
    """
    path = Path(path)

    if not path.exists():
        return []

    records = []
    try:
        with safe_file_lock(path, timeout), path.open(encoding=encoding) as f:
            for line_num, raw_line in enumerate(f, 1):
                line = raw_line.strip()
                if line:
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError as e:
                        logger.warning(f"Invalid JSON on line {line_num} of {path}: {e}")
    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.error(f"Timeout acquiring lock for {path}")
        else:
            logger.error(f"Error reading {path}: {type(e).__name__}: {e}")

    return records
