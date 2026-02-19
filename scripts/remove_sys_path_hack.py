#!/usr/bin/env python3
"""
Remove sys.path.insert hacks from all Python files.

This script removes the anti-pattern of manually inserting paths into sys.path,
which should be replaced by proper package installation via `pip install -e .`

Usage:
    python scripts/remove_sys_path_hack.py           # Dry run (shows changes)
    python scripts/remove_sys_path_hack.py --apply   # Apply changes
"""

import argparse
import re
from pathlib import Path


def find_python_files(root: Path) -> list[Path]:
    """Find all Python files, excluding archive and __pycache__ directories."""
    python_files = []
    exclude_dirs = {
        "__pycache__",
        ".git",
        ".venv",
        "venv",
        "node_modules",
        ".mypy_cache",
        ".pytest_cache",
    }

    for path in root.rglob("*.py"):
        # Skip excluded directories
        if any(excluded in path.parts for excluded in exclude_dirs):
            continue
        python_files.append(path)

    return python_files


def remove_sys_path_hack(content: str) -> tuple[str, int]:
    """
    Remove sys.path.insert lines and related comments.

    Returns:
        Tuple of (modified_content, number_of_removals)
    """
    lines = content.split("\n")
    new_lines = []
    removals = 0
    i = 0

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        # Check if this is a sys.path.insert line
        if re.match(r"^sys\.path\.insert\s*\(\s*0\s*,.*\)", stripped):
            removals += 1

            # Also remove preceding comment if it's about adding to path
            if new_lines and re.match(
                r"^#\s*(Add|Insert|Append).*path", new_lines[-1].strip(), re.IGNORECASE
            ):
                new_lines.pop()

            # Skip blank line after if exists
            if i + 1 < len(lines) and lines[i + 1].strip() == "":
                i += 1

            i += 1
            continue

        new_lines.append(line)
        i += 1

    # Clean up multiple consecutive blank lines that might result
    cleaned_lines = []
    prev_blank = False
    for line in new_lines:
        is_blank = line.strip() == ""
        if is_blank and prev_blank:
            continue  # Skip consecutive blank lines
        cleaned_lines.append(line)
        prev_blank = is_blank

    return "\n".join(cleaned_lines), removals


def process_file(filepath: Path, apply: bool = False) -> tuple[bool, int]:
    """
    Process a single file to remove sys.path.insert hacks.

    Returns:
        Tuple of (was_modified, number_of_removals)
    """
    try:
        content = filepath.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        content = filepath.read_text(encoding="latin-1")

    # Check if file contains sys.path.insert
    if "sys.path.insert" not in content:
        return False, 0

    new_content, removals = remove_sys_path_hack(content)

    if removals > 0 and content != new_content:
        if apply:
            filepath.write_text(new_content, encoding="utf-8")
        return True, removals

    return False, 0


def main():
    parser = argparse.ArgumentParser(
        description="Remove sys.path.insert hacks from Python files"
    )
    parser.add_argument(
        "--apply", action="store_true", help="Apply changes (default is dry run)"
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", help="Show each file being processed"
    )
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    python_files = find_python_files(root)

    print(f"Scanning {len(python_files)} Python files...")
    print(f"Mode: {'APPLY' if args.apply else 'DRY RUN'}")
    print("-" * 60)

    total_modified = 0
    total_removals = 0
    modified_files = []

    for filepath in sorted(python_files):
        was_modified, removals = process_file(filepath, apply=args.apply)

        if was_modified:
            total_modified += 1
            total_removals += removals
            relative_path = filepath.relative_to(root)
            modified_files.append((relative_path, removals))

            if args.verbose:
                print(
                    f"  {'Modified' if args.apply else 'Would modify'}: {relative_path} ({removals} removal(s))"
                )

    print("-" * 60)
    print("\nSummary:")
    print(f"  Files {'modified' if args.apply else 'to modify'}: {total_modified}")
    print(f"  Total sys.path.insert removals: {total_removals}")

    if modified_files and not args.verbose:
        print(f"\nFiles {'modified' if args.apply else 'to modify'}:")
        for path, _removals in modified_files:
            print(f"  - {path}")

    if not args.apply and total_modified > 0:
        print("\n[!] DRY RUN - No files were modified.")
        print("    Run with --apply to make changes:")
        print("    python scripts/remove_sys_path_hack.py --apply")

    if args.apply and total_modified > 0:
        print(f"\n[OK] Done! {total_modified} files modified.")
        print("   Next steps:")
        print("   1. Run: pip install -e .")
        print("   2. Run: pytest tests/ -x")


if __name__ == "__main__":
    main()
