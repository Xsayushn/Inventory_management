"""Initialize Alembic migration (if missing), apply migrations, seed DB, and run live HTTP probe."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import psycopg

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.seed import seed_database  # noqa: E402


def _reset_public_schema(sync_dsn: str) -> None:
    with psycopg.connect(sync_dsn, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")


def _run_live_http_probe(python_exe: Path) -> None:
    env = os.environ.copy()
    proc = subprocess.Popen(
        [
            str(python_exe),
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(BACKEND_DIR),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=env,
    )
    try:
        deadline = time.monotonic() + 15.0
        ready = False
        last_err = ""
        with httpx.Client(trust_env=False) as http_client:
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    out = proc.stdout.read() if proc.stdout else ""
                    raise RuntimeError(f"Uvicorn exited early ({proc.returncode}): {out}")
                try:
                    r = http_client.get("http://127.0.0.1:8000/api/health", timeout=1.0)
                    if r.status_code == 200:
                        ready = True
                        break
                    last_err = f"HTTP {r.status_code}: {r.text}"
                except httpx.HTTPError as exc:
                    last_err = repr(exc)
                    time.sleep(0.25)
            if not ready:
                proc.terminate()
                out = proc.stdout.read() if proc.stdout else ""
                raise RuntimeError(
                    f"Live Uvicorn probe timed out on 127.0.0.1:8000 (last_err={last_err}): {out}"
                )

            login_resp = http_client.post(
                "http://127.0.0.1:8000/api/auth/login",
                json={"email": "admin@indus-inventory.com", "password": "Admin@1234"},
                timeout=5.0,
            )
            login_resp.raise_for_status()
            headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

            comps = http_client.get(
                "http://127.0.0.1:8000/api/components", headers=headers, timeout=5.0
            )
            comps.raise_for_status()
            dash = http_client.get(
                "http://127.0.0.1:8000/api/analytics/dashboard", headers=headers, timeout=5.0
            )
            dash.raise_for_status()
            print(
                f"Live HTTP smoke probe OK: components={len(comps.json())}, "
                f"low_stock={dash.json()['low_stock_count']}"
            )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--create-initial-revision", action="store_true")
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--smoke-http", action="store_true")
    args = parser.parse_args()

    settings = get_settings()
    sync_dsn = settings.database_url.replace("postgresql+psycopg://", "postgresql://")

    if args.reset:
        _reset_public_schema(sync_dsn)

    venv_python = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
    python_exe = venv_python if venv_python.exists() else Path(sys.executable)
    alembic_exe = BACKEND_DIR / ".venv" / "Scripts" / "alembic.exe"
    if not alembic_exe.exists():
        alembic_exe = Path("alembic")

    versions_dir = BACKEND_DIR / "alembic" / "versions"
    existing_revs = list(versions_dir.glob("*.py")) if versions_dir.exists() else []

    if args.create_initial_revision and not existing_revs:
        subprocess.run(
            [str(alembic_exe), "revision", "--autogenerate", "-m", "initial 13 table schema"],
            cwd=str(BACKEND_DIR),
            check=True,
        )

    subprocess.run([str(alembic_exe), "upgrade", "head"], cwd=str(BACKEND_DIR), check=True)

    with SessionLocal() as db:
        summary = seed_database(db)
        print("Seed summary:", summary)

    with psycopg.connect(sync_dsn) as conn:
        rows = conn.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
        ).fetchall()
        tables = [r[0] for r in rows]
        print(f"PostgreSQL public tables ({len(tables)}):", tables)

    if args.smoke_http:
        _run_live_http_probe(python_exe)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
