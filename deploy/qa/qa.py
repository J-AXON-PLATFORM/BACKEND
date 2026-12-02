#!/usr/bin/env python3
"""Fail-closed operator for the single authorized J-AXON QA installation."""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import http.cookiejar
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import tarfile
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

HERE = Path(__file__).resolve().parent
ROOT = Path("/home/usuario/Documentos/J-AXON-QA")
INSTALLATION_ID = "jaxon-qa-local-001"
COMPOSE = HERE / "compose.yaml"
MANIFEST = HERE / "manifest.json"
EXPECTED_SCHEMAS = (
    "inventory",
    "discovery",
    "collector",
    "support",
    "ai",
    "identity",
    "automation",
    "audit_reporting",
)
SECRET_FILES = {
    "postgres-owner-password": ROOT / "secrets/postgres-owner-password",
    "migrator-password": ROOT / "secrets/migrator/JAXON_DB_PASSWORD",
    "runtime-password": ROOT / "secrets/runtime/JAXON_DB_PASSWORD",
    "sftpgo-password": ROOT / "secrets/runtime/JAXON_SFTPGO_ADMIN_PASSWORD",
    "bootstrap-password": ROOT / "secrets/runtime/JAXON_IDENTITY_BOOTSTRAP_PASSWORD",
}


class QaError(RuntimeError):
    pass


def run(
    args: list[str],
    *,
    input_text: str | None = None,
    capture: bool = False,
    check: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        args,
        input=input_text,
        text=True,
        capture_output=capture,
        check=False,
        env=env,
    )
    if check and result.returncode:
        detail = (result.stderr or result.stdout or "").strip()
        raise QaError(f"Command failed ({result.returncode}): {' '.join(args)}\n{detail}")
    return result


def load_manifest() -> dict:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if data.get("installationId") != INSTALLATION_ID or data.get("environment") != "qa":
        raise QaError("Closed manifest does not identify the authorized QA installation")
    return data


def config_path() -> Path:
    return ROOT / "config/installation.json"


def load_config(*, require_host_key: bool = False) -> dict:
    path = config_path()
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if require_host_key and not data.get("sftpHostKey"):
        raise QaError("SFTP host key is absent; run prepare-sftp first")
    return data


def compose_env(*, require_host_key: bool = False) -> dict[str, str]:
    result = os.environ.copy()
    result["JAXON_QA_SFTP_HOST_KEY"] = load_config(
        require_host_key=require_host_key
    ).get("sftpHostKey", "ssh-ed25519 PREPARE_SFTP_REQUIRED")
    return result


def compose(*args: str, capture: bool = False, require_host_key: bool = False):
    return run(
        ["docker", "compose", "--file", str(COMPOSE), *args],
        capture=capture,
        env=compose_env(require_host_key=require_host_key),
    )


def assert_installation_root(*, may_be_absent: bool = False) -> None:
    marker = ROOT / ".jaxon-qa-installation.json"
    if not ROOT.exists() and may_be_absent:
        return
    try:
        resolved = ROOT.resolve(strict=ROOT.exists())
    except OSError as exc:
        raise QaError(f"Cannot resolve QA root: {exc}") from exc
    if resolved != ROOT or not ROOT.is_absolute():
        raise QaError("QA root is not the exact authorized absolute path")
    if marker.exists():
        data = json.loads(marker.read_text(encoding="utf-8"))
        if data != {"environment": "qa", "installationId": INSTALLATION_ID}:
            raise QaError("QA root marker does not match environment and installation ID")
    elif not may_be_absent:
        raise QaError("QA root exists without its closed installation marker")


def port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) != 0


def preflight(*, allow_running: bool = False) -> None:
    if os.uname().machine != "x86_64":
        raise QaError("Only the authorized Linux x86_64 host is supported")
    for command in ("docker", "openssl", "ssh-keyscan", "setfacl"):
        if shutil.which(command) is None:
            raise QaError(f"Required command is absent: {command}")
    run(["docker", "info"], capture=True)
    version = run(["docker", "compose", "version", "--short"], capture=True).stdout.strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:[-+].*)?", version):
        raise QaError(f"Unrecognized Docker Compose version: {version}")
    assert_installation_root(may_be_absent=True)
    load_manifest()
    compose("config", "--quiet")
    rendered = compose("config", capture=True).stdout
    forbidden = (
        re.compile(r"(?m)^\s*build:"),
        re.compile(r"(?i)(?:^|[/:])latest(?:$|[\s\"'])"),
        re.compile(r"(?m)^\s*(?:3000|5432|8080):"),
    )
    if any(pattern.search(rendered) for pattern in forbidden):
        raise QaError("Rendered QA Compose contains a forbidden build, tag, or port")
    if not allow_running:
        for port in (443, 2022):
            if not port_available(port):
                raise QaError(f"Required loopback port is unavailable: {port}")
    print(f"preflight: PASS (Docker Compose {version})")


def random_secret() -> str:
    return secrets.token_urlsafe(48)


def write_private(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(value)
            stream.write("\n")
    os.chmod(path, 0o400)


def generate_tls() -> None:
    tls = ROOT / "secrets/tls"
    tls.mkdir(parents=True, exist_ok=True, mode=0o700)
    ca_key, ca_cert = tls / "ca.key", tls / "ca.crt"
    key, csr, cert, ext = tls / "tls.key", tls / "tls.csr", tls / "tls.crt", tls / "tls.ext"
    if not ca_key.exists():
        run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072", "-out", str(ca_key)])
        run(
            [
                "openssl",
                "req",
                "-x509",
                "-new",
                "-sha256",
                "-key",
                str(ca_key),
                "-days",
                "825",
                "-subj",
                "/CN=J-AXON QA Local CA",
                "-out",
                str(ca_cert),
            ]
        )
    if not key.exists():
        run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:3072", "-out", str(key)])
        run(
            [
                "openssl",
                "req",
                "-new",
                "-key",
                str(key),
                "-subj",
                "/CN=localhost",
                "-out",
                str(csr),
            ]
        )
        ext.write_text(
            "subjectAltName=DNS:localhost,IP:127.0.0.1\n"
            "keyUsage=digitalSignature,keyEncipherment\n"
            "extendedKeyUsage=serverAuth\n",
            encoding="utf-8",
        )
        run(
            [
                "openssl",
                "x509",
                "-req",
                "-in",
                str(csr),
                "-CA",
                str(ca_cert),
                "-CAkey",
                str(ca_key),
                "-CAcreateserial",
                "-days",
                "397",
                "-sha256",
                "-extfile",
                str(ext),
                "-out",
                str(cert),
            ]
        )
        csr.unlink()
        ext.unlink()
    os.chmod(tls, 0o700)
    os.chmod(ca_key, 0o400)
    os.chmod(key, 0o400)
    os.chmod(ca_cert, 0o444)
    os.chmod(cert, 0o444)
    run(["setfacl", "-m", "u:101:--x", str(tls)])
    run(["setfacl", "-m", "u:101:r--", str(key), str(cert)])


def prepare() -> None:
    preflight(allow_running=ROOT.exists())
    ROOT.mkdir(mode=0o700, exist_ok=True)
    (ROOT / ".jaxon-qa-installation.json").write_text(
        json.dumps({"environment": "qa", "installationId": INSTALLATION_ID}, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    os.chmod(ROOT / ".jaxon-qa-installation.json", 0o600)
    for relative in (
        "config",
        "data/postgres",
        "data/sftpgo/state",
        "data/sftpgo/mailboxes",
        "data/documents",
        "artifacts/python",
        "evidence",
        "inventory",
        "state/agent",
        "state/discovery",
        "checkpoints",
    ):
        (ROOT / relative).mkdir(parents=True, exist_ok=True)
    for path in SECRET_FILES.values():
        write_private(path, random_secret())
    run(["setfacl", "-m", "u:10001:--x", str(ROOT / "secrets")])
    for secret_dir in (ROOT / "secrets/migrator", ROOT / "secrets/runtime"):
        run(["setfacl", "-m", "u:10001:r-x", str(secret_dir)])
        for path in secret_dir.iterdir():
            if path.is_file():
                run(["setfacl", "-m", "u:10001:r--", str(path)])
    generate_tls()
    for path, uid in (
        (ROOT / "data/sftpgo/state", 65532),
        (ROOT / "data/sftpgo/mailboxes", 65532),
    ):
        os.chmod(path, 0o700)
        run(["setfacl", "-m", f"u:{uid}:rwx,d:u:{uid}:rwx", str(path)])
    run(
        [
            "setfacl",
            "-m",
            "u:10001:rwx,d:u:10001:rwx",
            str(ROOT / "data/sftpgo/mailboxes"),
        ]
    )
    postgres_image = load_manifest()["images"]["postgres"]["reference"]
    run(
        [
            "docker",
            "run",
            "--rm",
            "--user",
            "0:0",
            "--entrypoint",
            "/bin/sh",
            "--volume",
            f"{ROOT / 'data/documents'}:/documents",
            postgres_image,
            "-c",
            "chown 10001:10001 /documents && chmod 0700 /documents",
        ]
    )
    existing_config = load_config()
    config_path().write_text(
        json.dumps(
            {
                **existing_config,
                "environment": "qa",
                "fqdn": "localhost",
                "installationId": INSTALLATION_ID,
                "root": str(ROOT),
                "sftpPort": 2022,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    os.chmod(config_path(), 0o600)
    print("prepare: PASS")


def pull_images() -> None:
    for image in load_manifest()["images"].values():
        run(["docker", "pull", "--platform", "linux/amd64", image["reference"]])
    print("pull-images: PASS")


def github_cli() -> str:
    candidate = os.environ.get("JAXON_GH", "gh")
    result = run([candidate, "attestation", "--help"], capture=True, check=False)
    if result.returncode:
        raise QaError("A GitHub CLI with attestation support is required via JAXON_GH")
    return candidate


def verify_artifacts() -> None:
    manifest = load_manifest()
    release = manifest["pythonRelease"]
    target = ROOT / "artifacts/python"
    target.mkdir(parents=True, exist_ok=True)
    gh = github_cli()
    run(
        [
            gh,
            "release",
            "download",
            release["release"],
            "--repo",
            release["repository"],
            "--dir",
            str(target),
            "--clobber",
        ]
    )
    actual_names = {path.name for path in target.iterdir() if path.is_file()}
    expected_names = set(release["assets"])
    if actual_names != expected_names:
        raise QaError(
            f"Python release asset set is not closed: {sorted(actual_names)} != {sorted(expected_names)}"
        )
    for name, expected in release["assets"].items():
        path = target / name
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise QaError(f"Checksum mismatch for {name}: {actual} != {expected}")
        run(
            [
                gh,
                "attestation",
                "verify",
                str(path),
                "--repo",
                release["repository"],
                "--source-digest",
                release["sourceCommit"],
            ]
        )
    for name, image in manifest["images"].items():
        reference = image["reference"]
        if reference.startswith("ghcr.io/"):
            repository = (
                "J-AXON-PLATFORM/FRONTEND"
                if name == "frontend"
                else "J-AXON-PLATFORM/BACKEND"
            )
            run(
                [
                    gh,
                    "attestation",
                    "verify",
                    f"oci://{reference}",
                    "--repo",
                    repository,
                    "--bundle-from-oci",
                    "--source-digest",
                    image["sourceCommit"],
                ]
            )
    proxy = manifest["images"]["proxy"]
    scanner = proxy["securityScan"]["scanner"]
    scan_root = ROOT / "evidence/trivy"
    cache = scan_root / "cache"
    scan_root.mkdir(parents=True, exist_ok=True)
    cache.mkdir(exist_ok=True)
    report = scan_root / "proxy.json"
    run(["docker", "pull", scanner])
    run(
        [
            "docker",
            "run",
            "--rm",
            "--volume",
            "/var/run/docker.sock:/var/run/docker.sock",
            "--volume",
            f"{cache}:/root/.cache/trivy",
            "--volume",
            f"{scan_root}:/reports",
            scanner,
            "image",
            "--db-repository",
            "ghcr.io/aquasecurity/trivy-db:2",
            "--db-repository",
            "public.ecr.aws/aquasecurity/trivy-db:2",
            "--scanners",
            "vuln,secret,misconfig,license",
            "--license-full",
            "--format",
            "json",
            "--output",
            "/reports/proxy.json",
            proxy["reference"],
        ]
    )
    scan = json.loads(report.read_text(encoding="utf-8"))
    blocking = [
        finding
        for result in scan.get("Results", [])
        for finding in result.get("Vulnerabilities", []) or []
        if finding.get("Severity") in {"HIGH", "CRITICAL"}
    ]
    if blocking:
        raise QaError(
            "Proxy has blocking vulnerabilities: "
            + ", ".join(
                f"{item.get('VulnerabilityID')}:{item.get('PkgName')}"
                for item in blocking
            )
        )
    for archive in (
        "jaxon-agent-linux-x86_64.tar.gz",
        "jaxon-discovery-executor-linux-x86_64.tar.gz",
    ):
        destination = target / archive.removesuffix(".tar.gz")
        if destination.exists():
            shutil.rmtree(destination)
        destination.mkdir(mode=0o700)
        with tarfile.open(target / archive, "r:gz") as bundle:
            for member in bundle.getmembers():
                member_path = Path(member.name)
                if member_path.is_absolute() or ".." in member_path.parts:
                    raise QaError(f"Unsafe archive entry in {archive}: {member.name}")
                if member.issym() or member.islnk():
                    raise QaError(f"Links are not accepted in {archive}: {member.name}")
            bundle.extractall(destination, filter="data")
    print("verify-artifacts: PASS")


def wait_healthy(service: str, timeout: int = 120) -> str:
    container = compose("ps", "--quiet", service, capture=True).stdout.strip()
    if not container:
        raise QaError(f"No container exists for service {service}")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = run(
            ["docker", "inspect", "--format", "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}", container],
            capture=True,
        ).stdout.strip()
        if state in ("running healthy", "running "):
            return container
        if state.startswith("exited") or state.startswith("dead"):
            logs = run(["docker", "logs", container], capture=True, check=False)
            raise QaError(f"{service} stopped before healthy:\n{logs.stdout}\n{logs.stderr}")
        time.sleep(2)
    raise QaError(f"Timed out waiting for {service}")


def read_secret(name: str) -> str:
    path = SECRET_FILES[name]
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode not in (0o400, 0o440):
        raise QaError(f"Secret has unexpected mode {mode:o}: {path}")
    value = path.read_text(encoding="utf-8").strip()
    if len(value) < 32:
        raise QaError(f"Secret is absent or too short: {path}")
    return value


def sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def owner_psql(sql: str, *, capture: bool = False):
    container = compose("ps", "--quiet", "database", capture=True).stdout.strip()
    if not container:
        raise QaError("Database container is absent")
    return run(
        [
            "docker",
            "exec",
            "--interactive",
            "--user",
            "postgres",
            container,
            "psql",
            "--no-psqlrc",
            "--set",
            "ON_ERROR_STOP=1",
            "--tuples-only",
            "--no-align",
            "--username",
            "jaxon_owner",
            "--dbname",
            "jaxon_qa",
        ],
        input_text=sql,
        capture=capture,
    )


def setup_roles() -> None:
    template = (HERE / "sql/roles.sql").read_text(encoding="utf-8")
    sql = template.replace(
        "__MIGRATOR_PASSWORD__", sql_literal(read_secret("migrator-password"))
    ).replace("__RUNTIME_PASSWORD__", sql_literal(read_secret("runtime-password")))
    owner_psql(sql)
    print("setup-roles: PASS")


def table_counts() -> dict[str, int]:
    tables = owner_psql(
        """
SELECT quote_ident(schemaname) || '.' || quote_ident(tablename)
FROM pg_tables
WHERE schemaname = ANY (ARRAY[
  'inventory','discovery','collector','support',
  'ai','identity','automation','audit_reporting'
])
ORDER BY 1;
""",
        capture=True,
    ).stdout.splitlines()
    result: dict[str, int] = {}
    for table in (item.strip() for item in tables if item.strip()):
        value = owner_psql(f"SELECT count(*) FROM {table};\n", capture=True).stdout.strip()
        result[table] = int(value)
    return result


def migrate() -> None:
    compose("up", "--detach", "database")
    wait_healthy("database")
    setup_roles()
    run(
        [
            "docker",
            "compose",
            "--file",
            str(COMPOSE),
            "--profile",
            "migration",
            "run",
            "--detach",
            "--name",
            "jaxon-qa-local-001-migrate",
            "--no-deps",
            "migrate",
        ],
        env=compose_env(),
    )
    try:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            query = owner_psql(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema='public' AND table_name='flyway_schema_history';\n",
                capture=True,
            ).stdout.strip()
            if query == "1":
                count = owner_psql(
                    "SELECT count(*) FROM public.flyway_schema_history WHERE success;\n",
                    capture=True,
                ).stdout.strip()
                if count == "49":
                    break
            state = run(
                ["docker", "inspect", "--format", "{{.State.Status}}", "jaxon-qa-local-001-migrate"],
                capture=True,
            ).stdout.strip()
            if state == "exited":
                logs = run(["docker", "logs", "jaxon-qa-local-001-migrate"], capture=True)
                raise QaError(f"Migration phase exited early:\n{logs.stdout}\n{logs.stderr}")
            time.sleep(2)
        else:
            raise QaError("Flyway did not apply exactly 49 migrations")
        after_flyway = table_counts()
        time.sleep(5)
        after_quiet_period = table_counts()
        if after_flyway != after_quiet_period:
            raise QaError(
                "Isolated migration phase produced business effects after Flyway: "
                f"{after_flyway} -> {after_quiet_period}"
            )
    finally:
        run(["docker", "stop", "--time", "20", "jaxon-qa-local-001-migrate"], check=False)
        run(["docker", "rm", "jaxon-qa-local-001-migrate"], check=False)
    owner_psql((HERE / "sql/runtime-grants.sql").read_text(encoding="utf-8"))
    schemas = owner_psql(
        "SELECT string_agg(schema_name, ',' ORDER BY schema_name) "
        "FROM information_schema.schemata WHERE schema_name = ANY (ARRAY["
        + ",".join(sql_literal(name) for name in EXPECTED_SCHEMAS)
        + "]);\n",
        capture=True,
    ).stdout.strip().split(",")
    if sorted(schemas) != sorted(EXPECTED_SCHEMAS):
        raise QaError(f"Unexpected schema set after Flyway: {schemas}")
    vector = owner_psql("SELECT extversion FROM pg_extension WHERE extname='vector';\n", capture=True).stdout.strip()
    if vector != "0.8.6":
        raise QaError(f"Unexpected pgvector version: {vector}")
    print("migrate: PASS")


class HiddenInputs(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.values: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "input" and values.get("type") == "hidden" and values.get("name"):
            self.values[values["name"]] = values.get("value") or ""


def sftpgo_ip() -> str:
    container = compose("ps", "--quiet", "sftpgo", capture=True).stdout.strip()
    data = json.loads(run(["docker", "inspect", container], capture=True).stdout)[0]
    for network in data["NetworkSettings"]["Networks"].values():
        if network["IPAddress"]:
            return network["IPAddress"]
    raise QaError("SFTPGo has no container IP")


def sftp_token(ip: str, username: str, password: str) -> bool:
    request = Request(f"http://{ip}:8080/api/v2/token")
    request.add_header(
        "Authorization",
        "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode(),
    )
    try:
        with urlopen(request, timeout=5) as response:
            return response.status == 200 and "access_token" in json.load(response)
    except HTTPError:
        return False


def bootstrap_sftpgo() -> None:
    username = "qa-sftp-admin"
    password = read_secret("sftpgo-password")
    ip = sftpgo_ip()
    if sftp_token(ip, username, password):
        return
    jar = http.cookiejar.CookieJar()
    opener = build_opener(HTTPCookieProcessor(jar))
    with opener.open(f"http://{ip}:8080/web/admin/setup", timeout=10) as response:
        html = response.read().decode("utf-8")
    parser = HiddenInputs()
    parser.feed(html)
    form = {
        **parser.values,
        "username": username,
        "password": password,
        "confirm_password": password,
        "install_code": "",
    }
    request = Request(
        f"http://{ip}:8080/web/admin/setup",
        data=urlencode(form).encode(),
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with opener.open(request, timeout=10):
        pass
    if not sftp_token(ip, username, password):
        raise QaError("SFTPGo bootstrap did not create the expected administrator")


def prepare_sftp() -> None:
    assert_installation_root()
    compose("up", "--detach", "sftpgo")
    wait_healthy("sftpgo")
    bootstrap_sftpgo()
    scan = run(
        ["ssh-keyscan", "-T", "5", "-p", "2022", "-t", "ed25519", "127.0.0.1"],
        capture=True,
    ).stdout
    host_key = next(
        (
            " ".join(line.split()[1:3])
            for line in scan.splitlines()
            if line and not line.startswith("#") and "ssh-ed25519" in line
        ),
        "",
    )
    if not host_key.startswith("ssh-ed25519 "):
        raise QaError("Could not resolve the persistent SFTP Ed25519 host key")
    config = load_config()
    config["sftpHostKey"] = host_key
    config_path().write_text(json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(config_path(), 0o600)
    print("prepare-sftp: PASS")


def bootstrap_identity() -> None:
    existing = owner_psql("SELECT count(*) FROM identity.human_users;\n", capture=True).stdout.strip()
    if existing == "1":
        return
    if existing != "0":
        raise QaError("Identity bootstrap requires an empty human user store")
    run(
        [
            "docker",
            "compose",
            "--file",
            str(COMPOSE),
            "run",
            "--detach",
            "--name",
            "jaxon-qa-local-001-bootstrap",
            "--no-deps",
            "--env",
            "JAXON_IDENTITY_BOOTSTRAP_ENABLED=true",
            "backend",
        ],
        env=compose_env(require_host_key=True),
    )
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            count = owner_psql("SELECT count(*) FROM identity.human_users;\n", capture=True).stdout.strip()
            if count == "1":
                return
            state = run(
                ["docker", "inspect", "--format", "{{.State.Status}}", "jaxon-qa-local-001-bootstrap"],
                capture=True,
            ).stdout.strip()
            if state == "exited":
                logs = run(["docker", "logs", "jaxon-qa-local-001-bootstrap"], capture=True)
                raise QaError(f"Identity bootstrap exited early:\n{logs.stdout}\n{logs.stderr}")
            time.sleep(2)
        raise QaError("Identity bootstrap did not create the administrator")
    finally:
        run(["docker", "stop", "--time", "20", "jaxon-qa-local-001-bootstrap"], check=False)
        run(["docker", "rm", "jaxon-qa-local-001-bootstrap"], check=False)


def runtime_ddl_negative() -> None:
    password = read_secret("runtime-password")
    statements = (
        "CREATE TABLE public.qa_runtime_must_fail(id integer);",
        "ALTER TABLE inventory.assets ADD COLUMN qa_runtime_must_fail integer;",
        "DROP TABLE inventory.assets;",
    )
    for sql in statements:
        result = run(
            [
                "docker",
                "exec",
                "--interactive",
                "-e",
                f"PGPASSWORD={password}",
                compose("ps", "--quiet", "database", capture=True).stdout.strip(),
                "psql",
                "--no-psqlrc",
                "--username",
                "jaxon_runtime",
                "--dbname",
                "jaxon_qa",
                "--command",
                sql,
            ],
            capture=True,
            check=False,
        )
        denial = result.stderr.lower()
        if result.returncode == 0 or not (
            "permission denied" in denial or "must be owner" in denial
        ):
            raise QaError(f"Runtime role unexpectedly obtained DDL authority: {sql}")


def smoke() -> None:
    ca = ROOT / "secrets/tls/ca.crt"
    for path in ("/", "/api/v1/auth/me"):
        result = run(
            [
                "curl",
                "--silent",
                "--show-error",
                "--output",
                "/dev/null",
                "--write-out",
                "%{http_code}",
                "--cacert",
                str(ca),
                f"https://localhost{path}",
            ],
            capture=True,
        ).stdout.strip()
        allowed = {"200"} if path == "/" else {"401"}
        if result not in allowed:
            raise QaError(f"Unexpected HTTPS smoke status for {path}: {result}")
    for version in ("-tls1_2", "-tls1_3"):
        result = run(
            [
                "openssl",
                "s_client",
                "-connect",
                "127.0.0.1:443",
                "-servername",
                "localhost",
                "-CAfile",
                str(ca),
                version,
            ],
            input_text="",
            capture=True,
        )
        if "Verification: OK" not in result.stdout:
            raise QaError(f"TLS validation failed for {version}")
    for private_path in ("/actuator/health", "/swagger-ui/index.html"):
        status = run(
            [
                "curl",
                "--silent",
                "--show-error",
                "--output",
                "/dev/null",
                "--write-out",
                "%{http_code}",
                "--cacert",
                str(ca),
                f"https://localhost{private_path}",
            ],
            capture=True,
        ).stdout.strip()
        if status == "200":
            raise QaError(f"Private backend surface is exposed through proxy: {private_path}")
    runtime_ddl_negative()
    published = run(
        ["docker", "compose", "--file", str(COMPOSE), "ps", "--format", "json"],
        capture=True,
        env=compose_env(require_host_key=True),
    ).stdout
    if "0.0.0.0" in published or "[::]" in published:
        raise QaError("A QA service is published beyond loopback")
    print("smoke: PASS")


def image_digest(reference: str) -> str:
    return run(
        ["docker", "image", "inspect", reference, "--format", "{{index .RepoDigests 0}}"],
        capture=True,
    ).stdout.strip()


def write_inventory(result: str) -> Path:
    manifest = load_manifest()
    history = owner_psql(
        "SELECT version || ':' || checksum FROM public.flyway_schema_history "
        "WHERE success ORDER BY installed_rank;\n",
        capture=True,
    ).stdout
    inventory = {
        "schemaVersion": "1.0",
        "environment": "qa",
        "installationId": INSTALLATION_ID,
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "fqdn": "localhost",
        "httpsPort": 443,
        "sftpPort": 2022,
        "dockerVersion": run(["docker", "version", "--format", "{{.Server.Version}}"], capture=True).stdout.strip(),
        "composeVersion": run(["docker", "compose", "version", "--short"], capture=True).stdout.strip(),
        "images": {
            name: {"expected": item["reference"], "local": image_digest(item["reference"])}
            for name, item in manifest["images"].items()
        },
        "pythonRelease": manifest["pythonRelease"],
        "contracts": manifest["contracts"],
        "flyway": {
            "count": len(history.splitlines()),
            "historySha256": hashlib.sha256(history.encode()).hexdigest(),
            "last": history.splitlines()[-1].split(":", 1)[0],
        },
        "nonSecretConfigurationSha256": hashlib.sha256(
            (COMPOSE.read_bytes() + (HERE / "nginx.conf").read_bytes() + MANIFEST.read_bytes())
        ).hexdigest(),
        "previousInventory": None,
        "result": result,
    }
    inventory_dir = ROOT / "inventory"
    existing = sorted(inventory_dir.glob("deployment-*.json"))
    if existing:
        inventory["previousInventory"] = existing[-1].name
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    target = inventory_dir / f"deployment-{stamp}.json"
    with tempfile.NamedTemporaryFile("w", dir=inventory_dir, delete=False, encoding="utf-8") as stream:
        json.dump(inventory, stream, indent=2, sort_keys=True)
        stream.write("\n")
        temporary = Path(stream.name)
    temporary.replace(target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (target.with_suffix(".json.sha256")).write_text(f"{digest}  {target.name}\n", encoding="ascii")
    return target


def install() -> None:
    preflight(allow_running=ROOT.exists())
    pull_images()
    prepare()
    verify_artifacts()
    compose("up", "--detach", "database", "sftpgo")
    wait_healthy("database")
    wait_healthy("sftpgo")
    prepare_sftp()
    migrate()
    bootstrap_identity()
    compose("up", "--detach", "backend", "frontend", "proxy", require_host_key=True)
    wait_healthy("database")
    wait_healthy("sftpgo")
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            smoke()
            break
        except QaError:
            time.sleep(3)
    else:
        raise QaError("Steady-state smoke did not become healthy")
    target = write_inventory("installed")
    print(f"install: PASS ({target})")


def stop() -> None:
    assert_installation_root()
    compose("down", "--remove-orphans")


def run_qa_helper(command: str) -> None:
    run([sys.executable, str(HERE / "qa_e2e.py"), command])


def redeploy(result: str) -> None:
    assert_installation_root()
    preflight(allow_running=True)
    migrate()
    compose("up", "--detach", "--force-recreate", require_host_key=True)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        try:
            smoke()
            break
        except QaError:
            time.sleep(3)
    else:
        raise QaError("Redeployed steady state did not become healthy")
    target = write_inventory(result)
    print(f"{result}: PASS ({target})")


def upgrade() -> None:
    verify_artifacts()
    redeploy("upgraded")


def roll_forward() -> None:
    verify_artifacts()
    redeploy("rolled-forward")


def rollback(inventory_name: str) -> None:
    target = ROOT / "inventory" / inventory_name
    if target.parent != (ROOT / "inventory") or not target.is_file():
        raise QaError("Rollback inventory must be an existing basename under QA inventory")
    prior = json.loads(target.read_text(encoding="utf-8"))
    expected = {
        name: item["reference"] for name, item in load_manifest()["images"].items()
    }
    actual = {name: item["expected"] for name, item in prior["images"].items()}
    if actual != expected or prior["flyway"]["count"] != 49:
        raise QaError(
            "Binary rollback is not demonstrably compatible with the current schema; roll forward"
        )
    redeploy("rolled-back-compatible")


def reset(dry_run: bool, confirm_environment: str | None, confirm_id: str | None) -> None:
    assert_installation_root()
    targets = [
        ROOT / name
        for name in (
            "data",
            "secrets",
            "artifacts",
            "state",
            "config",
            "inventory",
            "checkpoints",
            "evidence",
        )
    ]
    for target in targets:
        if ROOT not in target.resolve().parents:
            raise QaError(f"Reset target escapes QA root: {target}")
    if dry_run:
        print("\n".join(str(path) for path in targets))
        return
    if confirm_environment != "qa" or confirm_id != INSTALLATION_ID:
        raise QaError("Reset requires --confirm-environment qa and the exact installation ID")
    stop()
    existing = [target for target in targets if target.exists()]
    if existing:
        run(
            [
                "docker",
                "run",
                "--rm",
                "--user",
                "0:0",
                "--entrypoint",
                "/bin/rm",
                "--volume",
                f"{ROOT}:/qa",
                load_manifest()["images"]["postgres"]["reference"],
                "-rf",
                "--",
                *[f"/qa/{target.name}" for target in existing],
            ]
        )
    marker = ROOT / ".jaxon-qa-installation.json"
    if marker.exists():
        marker.unlink()
    ROOT.rmdir()
    print("reset: PASS")


OBSERVABILITY_COMPOSE = HERE / "observability/compose.yaml"
OBSERVABILITY_DATA = {
    "grafana": 472,
    "prometheus": 65534,
    "loki": 10001,
    "tempo": 10001,
}


def prepare_observability() -> None:
    """Idempotently prepare only the separated QA observability state.

    It never touches PostgreSQL, SFTPGo, documents, inventories or other
    business data, and it is safe to run while QA is active.
    """
    assert_installation_root()
    data = ROOT / "data/observability"
    data.mkdir(mode=0o700, exist_ok=True)
    os.chmod(data, 0o700)
    for name, uid in OBSERVABILITY_DATA.items():
        path = data / name
        path.mkdir(mode=0o700, exist_ok=True)
        os.chmod(path, 0o700)
        run(["setfacl", "-m", f"u:{uid}:rwx,d:u:{uid}:rwx", str(path)])
    logs = data / "backend-logs"
    logs.mkdir(mode=0o700, exist_ok=True)
    os.chmod(logs, 0o700)
    run(
        [
            "setfacl",
            "-m",
            "u:10001:rwx,d:u:10001:rwx,u:473:r-x,d:u:473:r-x",
            str(logs),
        ]
    )
    secret = ROOT / "secrets/observability/grafana-admin-password"
    write_private(secret, random_secret())
    os.chmod(secret.parent, 0o700)
    run(["setfacl", "-m", "u:472:r--", str(secret)])
    tls = ROOT / "secrets/tls"
    run(["setfacl", "-m", "u:472:--x", str(tls)])
    run(
        [
            "setfacl",
            "-m",
            "u:472:r--",
            str(tls / "tls.key"),
            str(tls / "tls.crt"),
            str(tls / "ca.crt"),
        ]
    )
    print("prepare-observability: PASS")


def observability_compose(*args: str, capture: bool = False):
    env = os.environ.copy()
    env["JAXON_QA_ROOT"] = str(ROOT)
    for name in (
        "JAXON_GRAFANA_PORT",
        "JAXON_OBS_NETWORK_NAME",
        "JAXON_OBS_EDGE_NETWORK_NAME",
    ):
        env.pop(name, None)
    return run(
        ["docker", "compose", "--file", str(OBSERVABILITY_COMPOSE), *args],
        capture=capture,
        env=env,
    )


def observability_up() -> None:
    assert_installation_root()
    if not port_available(3001):
        running = observability_compose("ps", "--quiet", "grafana", capture=True)
        if not running.stdout.strip():
            raise QaError("Loopback port 3001 is already used by another process")
    run(["docker", "network", "inspect", "jaxon-qa-local-001-observability"], capture=True)
    observability_compose("up", "--detach", "--wait", "--wait-timeout", "180")
    print("observability-up: PASS")


def observability_down() -> None:
    assert_installation_root()
    observability_compose("down", "--remove-orphans")
    print("observability-down: PASS")


def observability_status() -> None:
    assert_installation_root()
    observability_compose("ps")


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("preflight")
    sub.add_parser("prepare")
    sub.add_parser("pull-images")
    sub.add_parser("prepare-sftp")
    sub.add_parser("verify-artifacts")
    sub.add_parser("migrate")
    sub.add_parser("install")
    sub.add_parser("seed")
    sub.add_parser("e2e")
    sub.add_parser("smoke")
    sub.add_parser("inventory")
    sub.add_parser("redeploy")
    sub.add_parser("upgrade")
    sub.add_parser("roll-forward")
    rollback_parser = sub.add_parser("rollback")
    rollback_parser.add_argument("--inventory", required=True)
    sub.add_parser("stop")
    sub.add_parser("prepare-observability")
    sub.add_parser("observability-up")
    sub.add_parser("observability-down")
    sub.add_parser("observability-status")
    reset_parser = sub.add_parser("reset")
    reset_parser.add_argument("--dry-run", action="store_true")
    reset_parser.add_argument("--confirm-environment")
    reset_parser.add_argument("--confirm-installation-id")
    args = parser.parse_args()
    actions = {
        "preflight": preflight,
        "prepare": prepare,
        "pull-images": pull_images,
        "prepare-sftp": prepare_sftp,
        "verify-artifacts": verify_artifacts,
        "migrate": migrate,
        "install": install,
        "seed": lambda: run_qa_helper("seed"),
        "e2e": lambda: run_qa_helper("e2e"),
        "smoke": smoke,
        "inventory": lambda: print(write_inventory("verified")),
        "redeploy": lambda: redeploy("redeployed"),
        "upgrade": upgrade,
        "roll-forward": roll_forward,
        "stop": stop,
        "prepare-observability": prepare_observability,
        "observability-up": observability_up,
        "observability-down": observability_down,
        "observability-status": observability_status,
    }
    try:
        if args.command == "reset":
            reset(args.dry_run, args.confirm_environment, args.confirm_installation_id)
        elif args.command == "rollback":
            rollback(args.inventory)
        else:
            actions[args.command]()
    except (QaError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
