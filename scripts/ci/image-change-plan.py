#!/usr/bin/env python3
"""Calculate fail-closed Development image publication from changed paths."""

from __future__ import annotations

import argparse
import os
from pathlib import Path


def backend_input(path: str) -> bool:
    return (
        path in {".dockerignore", "Dockerfile", "pom.xml", "mvnw", "mvnw.cmd"}
        or path.startswith(".mvn/")
        or path.startswith("src/main/")
        or path.startswith("doc/contracts/agent/1.0/")
        or path.startswith("doc/contracts/discovery/1.0/")
    )


def plan(paths: list[str], *, force_all: bool = False) -> dict[str, bool]:
    if force_all:
        return {"backend": True, "postgres": True, "sftpgo": True}
    normalized = [path.strip() for path in paths if path.strip()]
    return {
        "backend": any(backend_input(path) for path in normalized),
        "postgres": any(
            path
            in {
                "docker/postgres-pgvector-runtime.Dockerfile",
                "docker/postgres-runtime-healthcheck.sh",
            }
            for path in normalized
        ),
        "sftpgo": any(
            path == "docker/sftpgo-runtime.Dockerfile" for path in normalized
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", type=Path, nargs="?")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    if not args.all and (args.paths is None or not args.paths.is_file()):
        parser.error("a changed-paths file is required unless --all is used")
    values = plan(
        [] if args.paths is None else args.paths.read_text(encoding="utf-8").splitlines(),
        force_all=args.all,
    )
    output = os.environ.get("GITHUB_OUTPUT")
    lines = [f"{name}={str(value).lower()}" for name, value in values.items()]
    if output:
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
