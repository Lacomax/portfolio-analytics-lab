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
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Optional, Union

logger = logging.getLogger(__name__)

# Try to import filelock, fall back gracefully if unavailable
try:
    import filelock
    FILE_LOCK_AVAILABLE = True
except ImportError:
    FILE_LOCK_AVAILABLE = False
    logger.warning("filelock not available - file operations will not be locked")


@contextmanager
def safe_file_lock(path: Union[str, Path], timeout: float = 10.0):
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
    path: Union[str, Path],
    timeout: float = 10.0,
    default: Optional[Any] = None,
    encoding: str = 'utf-8'
) -> Optional[Any]:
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
        logger.error(f"Invalid JSON in {path}: {e}")
        return default
    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.error(f"Timeout acquiring lock for {path}")
        else:
            logger.error(f"Error reading {path}: {type(e).__name__}: {e}")
        return default


def safe_write_json(
    path: Union[str, Path],
    data: Any,
    timeout: float = 10.0,
    indent: int = 2,
    encoding: str = 'utf-8',
    default: Any = str
) -> bool:
    """
    Write JSON file with file locking and atomic operation.

    Uses temp file + atomic rename pattern for data safety.

    Args:
        path: Path to the JSON file
        data: Data to serialize as JSON
        timeout: Lock timeout in seconds
        indent: JSON indentation
        encoding: File encoding
        default: JSON serializer default function

    Returns:
        True if write succeeded, False otherwise
    """
    path = Path(path)

    try:
        with safe_file_lock(path, timeout):
            # Write to temp file first
            temp_file = path.with_suffix('.json.tmp')
            temp_file.write_text(
                json.dumps(data, indent=indent, default=default),
                encoding=encoding
            )
            # Atomic rename
            temp_file.replace(path)
            return True
    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.error(f"Timeout acquiring lock for {path}")
        else:
            logger.error(f"Error writing {path}: {type(e).__name__}: {e}")
        return False


def atomic_write_json(
    path: Union[str, Path],
    data: Any,
    indent: int = 2,
    encoding: str = 'utf-8',
    default: Any = str
) -> bool:
    """
    Atomic JSON write without external locking.

    Writes to temp file and atomically renames to target.
    Does NOT use file locking - use safe_write_json if locking needed.

    Args:
        path: Path to the JSON file
        data: Data to serialize as JSON
        indent: JSON indentation
        encoding: File encoding
        default: JSON serializer default function

    Returns:
        True if write succeeded, False otherwise
    """
    path = Path(path)

    try:
        # Write to temp file in same directory (for atomic rename)
        temp_file = path.with_suffix('.json.tmp')
        temp_file.write_text(
            json.dumps(data, indent=indent, default=default),
            encoding=encoding
        )
        # Atomic rename
        temp_file.replace(path)
        return True
    except Exception as e:
        logger.error(f"Error atomically writing {path}: {type(e).__name__}: {e}")
        return False


def append_jsonl(
    path: Union[str, Path],
    record: Dict[str, Any],
    timeout: float = 5.0,
    encoding: str = 'utf-8',
    default: Any = str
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
            with open(path, 'a', encoding=encoding) as f:
                f.write(json.dumps(record, default=default) + '\n')
            return True
    except Exception as e:
        if FILE_LOCK_AVAILABLE and isinstance(e, filelock.Timeout):
            logger.error(f"Timeout acquiring lock for {path}")
        else:
            logger.error(f"Error appending to {path}: {type(e).__name__}: {e}")
        return False


def read_jsonl(
    path: Union[str, Path],
    timeout: float = 10.0,
    encoding: str = 'utf-8'
) -> list:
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
        with safe_file_lock(path, timeout):
            with open(path, encoding=encoding) as f:
                for line_num, line in enumerate(f, 1):
                    line = line.strip()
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
