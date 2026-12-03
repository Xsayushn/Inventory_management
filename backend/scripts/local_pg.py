"""Local PostgreSQL helper powered by bundled pgserver binaries for dev/testing without Docker."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import psycopg
from pgserver._commands import POSTGRES_BIN_PATH, initdb, pg_ctl
from psycopg import sql

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PGDATA = PROJECT_ROOT / ".postgres-data"
DEFAULT_LOG = PROJECT_ROOT / ".postgres-server.log"


def ensure_initialized(pgdata: Path) -> None:
    """Initialize PostgreSQL data directory if not already present."""
    if (pgdata / "PG_VERSION").exists():
        return
    pgdata.mkdir(parents=True, exist_ok=True)
    initdb(
        ["--auth=trust", "--auth-local=trust", "--encoding=utf8", "-U", "postgres"],
        pgdata=pgdata,
    )


def is_postgres_accepting(host: str, port: int) -> bool:
    """Return True if PostgreSQL accepts TCP connections on host:port."""
    try:
        with psycopg.connect(
            f"host={host} port={port} user=postgres dbname=postgres connect_timeout=1"
        ):
            return True
    except psycopg.Error:
        return False


def ensure_running(pgdata: Path, host: str = "127.0.0.1", port: int = 5432) -> bool:
    """Start PostgreSQL if not already accepting connections; return True if started by us."""
    if is_postgres_accepting(host, port):
        return False

    ensure_initialized(pgdata)

    # Clear stale pid if server is not actually running
    pid_file = pgdata / "postmaster.pid"
    if pid_file.exists():
        try:
            pg_ctl(["status"], pgdata=pgdata)
        except subprocess.CalledProcessError:
            try:
                pid_file.unlink()
            except OSError:
                pass

    postgres_exe = POSTGRES_BIN_PATH / ("postgres.exe" if os.name == "nt" else "postgres")
    cmd = [
        str(postgres_exe),
        "-D",
        str(pgdata),
        "-h",
        host,
        "-p",
        str(port),
    ]
    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS

    log_handle = DEFAULT_LOG.open("a", encoding="utf-8")
    subprocess.Popen(
        cmd,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=creationflags,
    )

    deadline = time.monotonic() + 25.0
    while time.monotonic() < deadline:
        if is_postgres_accepting(host, port):
            return True
        time.sleep(0.25)

    raise TimeoutError(f"PostgreSQL failed to accept connections on {host}:{port} within 25s")


def ensure_databases(
    *,
    host: str = "127.0.0.1",
    port: int = 5432,
    app_user: str = "inventory_user",
    app_password: str = "inventory_pass",
    databases: tuple[str, ...] = ("inventory_db", "inventory_test_db"),
) -> None:
    """Ensure the application role and databases exist on the running PostgreSQL instance."""
    conninfo = f"host={host} port={port} user=postgres dbname=postgres"
    with psycopg.connect(conninfo, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (app_user,))
            if cur.fetchone() is None:
                cur.execute(
                    sql.SQL("CREATE ROLE {} WITH LOGIN PASSWORD {} SUPERUSER CREATEDB").format(
                        sql.Identifier(app_user),
                        sql.Literal(app_password),
                    )
                )
            for db_name in databases:
                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (db_name,))
                if cur.fetchone() is None:
                    cur.execute(
                        sql.SQL("CREATE DATABASE {} OWNER {}").format(
                            sql.Identifier(db_name),
                            sql.Identifier(app_user),
                        )
                    )


def stop_server(pgdata: Path) -> None:
    """Stop PostgreSQL gracefully if running."""
    if not (pgdata / "PG_VERSION").exists():
        return
    try:
        pg_ctl(["stop", "-m", "fast"], pgdata=pgdata, timeout=15)
    except subprocess.CalledProcessError:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage local PostgreSQL instance.")
    parser.add_argument("action", choices=["start", "stop", "status", "run"])
    parser.add_argument("--pgdata", type=Path, default=DEFAULT_PGDATA)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("cmd", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    if args.action == "start":
        ensure_running(args.pgdata, host=args.host, port=args.port)
        ensure_databases(host=args.host, port=args.port)
        print(f"PostgreSQL ready on {args.host}:{args.port} (data: {args.pgdata})")
        return 0
    if args.action == "stop":
        stop_server(args.pgdata)
        print("PostgreSQL stopped.")
        return 0
    if args.action == "status":
        running = is_postgres_accepting(args.host, args.port)
        print(f"PostgreSQL running={running} on {args.host}:{args.port}")
        return 0 if running else 1
    if args.action == "run":
        cmd = args.cmd
        if cmd and cmd[0] == "--":
            cmd = cmd[1:]
        if not cmd:
            print("No command supplied after 'run --'", file=sys.stderr)
            return 2
        started_here = ensure_running(args.pgdata, host=args.host, port=args.port)
        ensure_databases(host=args.host, port=args.port)
        env = os.environ.copy()
        try:
            proc = subprocess.run(cmd, env=env)
            return proc.returncode
        finally:
            if started_here:
                stop_server(args.pgdata)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
