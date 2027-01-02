"""Apply versioned Oracle DDL with the configured schema-owner credentials."""

import argparse

from database import OracleChatHistoryRepository


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", required=True)
    parser.parse_args()
    try:
        versions = OracleChatHistoryRepository().migrate_schema()
    except Exception as exc:
        parser.exit(1, f"Oracle migration failed ({type(exc).__name__}). Check the schema owner and migration state.\n")
    print(f"Applied {len(versions)} Oracle migrations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
