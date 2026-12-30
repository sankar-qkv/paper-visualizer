"""Tests the online version:  ..\\venv\\Scripts\\python.exe -m tests.run_online

Starts a PostgreSQL with pgvector and a file storage only for this, and removes them again.
Your own data and your .env are never used.
"""

import os
import secrets
import subprocess
import sys
import time

NAMES = ("papermotion-online-db", "papermotion-online-storage")


def docker(*command: str) -> str:
    return subprocess.run(["docker", *command], check=True, capture_output=True, text=True).stdout.strip()


def port(name: str, inside: int) -> str:
    return docker("port", name, str(inside)).splitlines()[0].rsplit(":", 1)[1]


def main() -> int:
    subprocess.run(["docker", "rm", "-f", "-v", *NAMES], capture_output=True)
    key, (db, storage) = secrets.token_hex(16), NAMES
    try:
        docker("run", "-d", "--name", db, "-p", "127.0.0.1:0:5432", "-e", f"POSTGRES_PASSWORD={key}", "pgvector/pgvector:pg17")
        docker(
            "run", "-d", "--name", storage, "-p", "127.0.0.1:0:8333", "-e", "AWS_ACCESS_KEY_ID=online",
            "-e", f"AWS_SECRET_ACCESS_KEY={key}", "-e", "S3_BUCKET=online", "chrislusf/seaweedfs:4.59",
            "mini", "-dir=/data", "-webdav=false", "-admin.ui=false",
        )  # fmt: skip
        ready = [
            ["exec", db, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
            ["exec", storage, "wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8333/healthz"],
        ]
        for command in ready:
            for _ in range(60):
                if subprocess.run(["docker", *command], capture_output=True).returncode == 0:
                    break
                time.sleep(1)
        env = {
            **os.environ,
            "PAPERMOTION_ENV": ".env.does-not-exist",
            "ONLINE": "true",
            # Written like Supabase shows it.
            "DATABASE_URL": f"postgresql://postgres:{key}@127.0.0.1:{port(db, 5432)}/postgres",
            "S3_ENDPOINT_URL": f"http://127.0.0.1:{port(storage, 8333)}",
            "S3_ACCESS_KEY": "online",
            "S3_SECRET_KEY": key,
            "S3_BUCKET": "online",
        }
        return subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_online.py", *sys.argv[1:]], env=env).returncode
    finally:
        subprocess.run(["docker", "rm", "-f", "-v", *NAMES], capture_output=True)


if __name__ == "__main__":
    sys.exit(main())
