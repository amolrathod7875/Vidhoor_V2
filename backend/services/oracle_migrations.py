"""Explicit, resumable Oracle DDL. Run with a single authorized schema owner."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations" / "oracle"
_LEDGER = "vidhoor_schema_migrations"


class SchemaNotReady(RuntimeError):
    """The configured Oracle schema does not match this release."""


@dataclass(frozen=True)
class Migration:
    version: str
    checksum: str
    statements: tuple[str, ...]


def load_migrations(directory: Path = MIGRATIONS) -> tuple[Migration, ...]:
    migrations = []
    for file in sorted(directory.glob("*.sql")):
        if not re.fullmatch(r"\d{3}_[a-z0-9_]+\.sql", file.name):
            raise SchemaNotReady("Invalid migration filename")
        # Normalize Git checkout line endings before comparing hosts.
        text = file.read_text(encoding="utf-8")
        statements = tuple(statement.strip() for statement in text.split(";") if statement.strip())
        if not statements or any(_duplicate_code(statement) is None for statement in statements):
            raise SchemaNotReady("Expected standalone CREATE TABLE, CREATE INDEX, or ALTER TABLE ADD statements")
        migrations.append(Migration(file.stem, sha256(text.encode()).hexdigest(), statements))
    if not migrations or len({item.version[:3] for item in migrations}) != len(migrations):
        raise SchemaNotReady("Missing or duplicate Oracle migration versions")
    return tuple(migrations)


def _duplicate_code(statement: str) -> int | None:
    if re.match(r"CREATE (TABLE|INDEX) ", statement, re.I):
        return 955
    if re.match(r"ALTER TABLE \w+ ADD \(", statement, re.I):
        return 1430
    return None


def _execute_ddl(cursor, statement: str) -> None:
    try:
        cursor.execute(statement)
    except Exception as exc:
        code = getattr(exc.args[0], "code", None) if exc.args else None
        if code is None or code != _duplicate_code(statement):
            raise


def _applied(cursor, migrations: tuple[Migration, ...]) -> dict[str, str]:
    cursor.execute(f"SELECT version, checksum FROM {_LEDGER} ORDER BY version")
    rows = cursor.fetchall()
    expected_prefix = [(migration.version, migration.checksum) for migration in migrations[:len(rows)]]
    if list(rows) != expected_prefix:
        raise SchemaNotReady("Oracle schema migration history does not match this release")
    return dict(rows)


def _verify_baseline_columns(cursor, migrations: tuple[Migration, ...]) -> None:
    # The baseline DDL owns column names. Check existing schemas before adopting them.
    columns: dict[str, list[str]] = {}
    for migration in migrations:
        for statement in migration.statements:
            table = re.match(r"CREATE TABLE (\w+)\s*\(", statement, re.I)
            if table:
                columns[table[1]] = [
                    match[1] for line in statement.splitlines()[1:]
                    if (match := re.match(r"\s*(\w+)\s+(?:VARCHAR2|NUMBER|CLOB|TIMESTAMP)\b", line, re.I))
                ]
            else:
                addition = re.match(r"ALTER TABLE (\w+) ADD \((\w+)", statement, re.I)
                if addition and addition[2] not in columns.get(addition[1], []):
                    columns.setdefault(addition[1], []).append(addition[2])
    for table, fields in columns.items():
        cursor.execute(f"SELECT {', '.join(fields)} FROM {table} WHERE 1 = 0")


def verify_schema(cursor, migrations: tuple[Migration, ...] | None = None) -> None:
    migrations = load_migrations() if migrations is None else migrations
    try:
        applied = _applied(cursor, migrations)
    except SchemaNotReady:
        raise
    except Exception as exc:
        raise SchemaNotReady("Oracle migration ledger is unavailable") from exc
    if len(applied) != len(migrations):
        raise SchemaNotReady("Oracle schema has pending migrations")


def apply_migrations(connection, migrations: tuple[Migration, ...] | None = None) -> tuple[str, ...]:
    migrations = load_migrations() if migrations is None else migrations
    with connection.cursor() as cursor:
        _execute_ddl(cursor, f"""CREATE TABLE {_LEDGER} (
            version VARCHAR2(128) PRIMARY KEY,
            checksum VARCHAR2(64) NOT NULL,
            applied_at TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL
        )""")
        applied = _applied(cursor, migrations)
        pending = migrations[len(applied):]
        # Oracle commits DDL implicitly. Apply idempotent statements before recording
        # the pending batch, so an interrupted migration can be rerun safely.
        for migration in pending:
            for statement in migration.statements:
                _execute_ddl(cursor, statement)
        _verify_baseline_columns(cursor, migrations)
        try:
            for migration in pending:
                cursor.execute(
                    f"INSERT INTO {_LEDGER} (version, checksum) VALUES (:version, :checksum)",
                    {"version": migration.version, "checksum": migration.checksum},
                )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
    return tuple(migration.version for migration in pending)
