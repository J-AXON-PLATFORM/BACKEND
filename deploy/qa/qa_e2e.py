#!/usr/bin/env python3
"""Synthetic seed and end-to-end verification for the closed QA installation."""

from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import time
import uuid
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, HTTPSHandler, Request, build_opener

ROOT = Path("/home/usuario/Documentos/J-AXON-QA")
BASE = "https://127.0.0.1/api/v1"
CA = ROOT / "secrets/tls/ca.crt"
SEED = ROOT / "secrets/synthetic-users.json"
AGENT = (
    ROOT
    / "artifacts/python/jaxon-agent-linux-x86_64/jaxon-agent/jaxon-agent"
)
DISCOVERY = (
    ROOT
    / "artifacts/python/jaxon-discovery-executor-linux-x86_64"
    / "jaxon-discovery-executor/jaxon-discovery-executor"
)


class E2EError(RuntimeError):
    pass


def execute(args: list[str], timeout: int = 360) -> dict:
    result = subprocess.run(args, text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        raise E2EError(
            f"Command failed ({result.returncode}): {' '.join(args)}\n{result.stderr}"
        )
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise E2EError(f"Command did not return JSON: {' '.join(args)}") from exc


class Api:
    def __init__(self) -> None:
        context = ssl.create_default_context(cafile=str(CA))
        self.cookies = http.cookiejar.CookieJar()
        self.opener = build_opener(
            HTTPSHandler(context=context),
            HTTPCookieProcessor(self.cookies),
        )
        self.csrf = ""

    def request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        *,
        expected: tuple[int, ...] = (200,),
        raw_body: bytes | None = None,
        content_type: str = "application/json",
    ) -> tuple[int, dict]:
        data = raw_body
        headers: dict[str, str] = {}
        if body is not None:
            data = json.dumps(body).encode()
        if data is not None:
            headers["Content-Type"] = content_type
        if method not in {"GET", "HEAD"} and self.csrf:
            headers["X-CSRF-Token"] = self.csrf
        request = Request(BASE + path, data=data, headers=headers, method=method)
        try:
            response = self.opener.open(request, timeout=80)
            status = response.status
            payload = response.read()
        except HTTPError as exc:
            status = exc.code
            payload = exc.read()
        parsed = json.loads(payload) if payload else {}
        if status not in expected:
            raise E2EError(f"{method} {path}: expected {expected}, got {status}: {parsed}")
        return status, parsed

    def login(self, username: str, password: str) -> dict:
        _, session = self.request(
            "POST",
            "/auth/login",
            {"username": username, "password": password},
            expected=(200,),
        )
        self.csrf = session["csrfToken"]
        return session

    def session_cookie(self) -> str:
        for cookie in self.cookies:
            if cookie.name == "__Host-JAXON_SESSION":
                return f"{cookie.name}={cookie.value}"
        raise E2EError("Authenticated session cookie is absent")


def read_admin_password() -> str:
    return (
        ROOT
        / "secrets/runtime/JAXON_IDENTITY_BOOTSTRAP_PASSWORD"
    ).read_text(encoding="utf-8").strip()


def seed() -> dict:
    if SEED.exists():
        os.chmod(SEED, 0o400)
        data = json.loads(SEED.read_text(encoding="utf-8"))
        for user in data["users"].values():
            Api().login(user["username"], user["password"])
        print("seed: PASS (existing synthetic identities verified)")
        return data

    admin = Api()
    admin.login("qa-system-admin", read_admin_password())
    stamp = int(time.time())
    definitions = {
        "technician": ["SUPPORT_TECHNICIAN"],
        "auditor": ["AUDITOR"],
        "operator": ["IT_OPERATOR", "END_USER"],
    }
    users = {}
    for name, roles in definitions.items():
        password = f"QA-{name}-{secrets.token_urlsafe(30)}-Aa9!"
        username = f"qa-{name}-{stamp}"
        _, created = admin.request(
            "POST",
            "/users",
            {"username": username, "password": password, "roles": roles},
            expected=(201,),
        )
        users[name] = {
            "userId": created["userId"],
            "username": username,
            "password": password,
            "roles": roles,
        }
    data = {"schemaVersion": "1.0", "synthetic": True, "users": users}
    fd = os.open(SEED, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print("seed: PASS")
    return data


def wait_for(api: Api, path: str, field: str, value: str, timeout: int = 60) -> dict:
    deadline = time.monotonic() + timeout
    last: dict = {}
    while time.monotonic() < deadline:
        _, last = api.request("GET", path)
        if last.get(field) == value:
            return last
        time.sleep(2)
    raise E2EError(f"Timed out waiting for {path} {field}={value}; last={last}")


def multipart_source(api: Api) -> dict:
    boundary = "----jaxon-qa-" + uuid.uuid4().hex
    content = b"J-AXON synthetic QA evidence only.\n"
    body = (
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="name"\r\n\r\n'
        "QA unavailable model probe\r\n"
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="file"; filename="qa.txt"\r\n'
        "Content-Type: text/plain\r\n\r\n"
    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    _, source = api.request(
        "POST",
        "/ai/sources",
        expected=(201,),
        raw_body=body,
        content_type=f"multipart/form-data; boundary={boundary}",
    )
    status, result = api.request(
        "POST",
        f"/ai/sources/{source['sourceId']}/index",
        {"expectedVersion": 0},
        expected=(202, 503),
    )
    if status == 202:
        terminal = wait_for(api, f"/ai/sources/{source['sourceId']}", "status", "FAILED")
        if terminal["status"] != "FAILED":
            raise E2EError("AI without approved weights did not fail closed")
    elif result.get("status") != 503 and result.get("code") not in {
        "SERVICE_UNAVAILABLE",
        "AI_EMBEDDING_UNAVAILABLE",
    }:
        raise E2EError(f"Unexpected AI 503 response: {result}")
    return {"sourceId": source["sourceId"], "degradationStatus": status}


def run_e2e() -> dict:
    identities = seed()
    admin = Api()
    admin.login("qa-system-admin", read_admin_password())
    suffix = uuid.uuid4().hex[:10]

    _, asset = admin.request(
        "POST",
        "/assets",
        {"name": f"QA synthetic asset {suffix}", "assetType": "SERVER", "status": "ACTIVE"},
        expected=(201,),
    )
    _, agent = admin.request(
        "POST", "/agents", {"assetId": asset["assetId"]}, expected=(201,)
    )
    agent_state = ROOT / f"state/agent/e2e-{suffix}"
    identity = execute(
        [str(AGENT), "initialize", "--agent-id", agent["agentId"], "--state-dir", str(agent_state)]
    )
    admin.request(
        "PUT",
        f"/agents/{agent['agentId']}/ssh-key",
        {"publicKey": identity["publicKey"]},
    )
    _, connection = admin.request("POST", f"/agents/{agent['agentId']}/activate")
    execute(
        [
            str(AGENT),
            "configure-sftp",
            "--state-dir",
            str(agent_state),
            "--host",
            connection["host"],
            "--port",
            str(connection["port"]),
            "--username",
            connection["username"],
            "--host-key",
            connection["publicHostKey"],
        ]
    )
    if execute([str(AGENT), "verify-sftp", "--state-dir", str(agent_state)])["status"] != "verified":
        raise E2EError("Agent SFTP verification failed")
    sse = subprocess.Popen(
        [
            "curl",
            "--silent",
            "--show-error",
            "--no-buffer",
            "--max-time",
            "40",
            "--cacert",
            str(CA),
            "--header",
            "Accept: text/event-stream",
            "--cookie",
            admin.session_cookie(),
            f"https://127.0.0.1/api/v1/assets/{asset['assetId']}/technical-state/events",
        ],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    time.sleep(1)
    snapshot = execute([str(AGENT), "send-snapshot", "--state-dir", str(agent_state)])
    deadline = time.monotonic() + 60
    technical = {}
    while time.monotonic() < deadline:
        _, technical = admin.request(
            "GET", f"/assets/{asset['assetId']}/technical-state"
        )
        if (technical.get("latestObservation") or {}).get("snapshotId") == snapshot["snapshotId"]:
            break
        time.sleep(2)
    else:
        raise E2EError(f"Collector did not ingest Agent snapshot: {technical}")
    try:
        sse.terminate()
        sse_output, sse_error = sse.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        sse.kill()
        sse_output, sse_error = sse.communicate()
    if "ASSET_TECHNICAL_STATE_UPDATED" not in sse_output:
        raise E2EError(f"SSE notification was not observed: {sse_output} {sse_error}")
    _, task = admin.request(
        "POST",
        f"/agents/{agent['agentId']}/tasks",
        {"taskType": "COLLECT_SNAPSHOT"},
        expected=(201,),
    )
    execute([str(AGENT), "run", "--state-dir", str(agent_state), "--once"])
    wait_for(
        admin,
        f"/agents/{agent['agentId']}/tasks/{task['taskId']}",
        "status",
        "SUCCEEDED",
    )

    _, scopes = admin.request("GET", "/discovery/scopes?page=0&size=50")
    scope = next(
        (item for item in scopes["items"] if item["cidr"] == "127.0.0.1/32"),
        None,
    )
    if scope is None:
        _, scope = admin.request(
            "POST",
            "/discovery/scopes",
            {"name": "QA synthetic loopback", "cidr": "127.0.0.1/32"},
            expected=(201,),
        )
    _, executor = admin.request(
        "POST",
        "/discovery/executors",
        {"name": f"QA executor {suffix}", "scopeIds": [scope["scopeId"]]},
        expected=(201,),
    )
    discovery_state = ROOT / f"state/discovery/e2e-{suffix}"
    discovery_identity = execute(
        [
            str(DISCOVERY),
            "initialize",
            "--executor-id",
            executor["executorId"],
            "--state-dir",
            str(discovery_state),
        ]
    )
    admin.request(
        "PUT",
        f"/discovery/executors/{executor['executorId']}/ssh-key",
        {"publicKey": discovery_identity["publicKey"]},
    )
    _, discovery_connection = admin.request(
        "POST", f"/discovery/executors/{executor['executorId']}/activate"
    )
    execute(
        [
            str(DISCOVERY),
            "configure-sftp",
            "--state-dir",
            str(discovery_state),
            "--host",
            discovery_connection["host"],
            "--port",
            str(discovery_connection["port"]),
            "--username",
            discovery_connection["username"],
            "--host-key",
            discovery_connection["hostKey"],
        ]
    )
    if execute(
        [str(DISCOVERY), "verify-sftp", "--state-dir", str(discovery_state)]
    )["status"] != "verified":
        raise E2EError("Discovery SFTP verification failed")
    _, job = admin.request(
        "POST",
        "/discovery/jobs",
        {"executorId": executor["executorId"], "scopeId": scope["scopeId"]},
        expected=(201,),
    )
    execute([str(DISCOVERY), "run-once", "--state-dir", str(discovery_state)], timeout=180)
    wait_for(admin, f"/discovery/jobs/{job['jobId']}", "status", "SUCCEEDED")
    _, devices = admin.request(
        "GET", f"/discovery-jobs/{job['jobId']}/discovered-devices?page=0&size=50"
    )

    operator = Api()
    operator.login(
        identities["users"]["operator"]["username"],
        identities["users"]["operator"]["password"],
    )
    _, ticket = operator.request(
        "POST",
        "/tickets",
        {
            "type": "INCIDENT",
            "summary": f"QA synthetic incident {suffix}",
            "description": "Synthetic QA lifecycle verification.",
            "assetId": asset["assetId"],
        },
        expected=(201,),
    )
    technician = Api()
    technician.login(
        identities["users"]["technician"]["username"],
        identities["users"]["technician"]["password"],
    )
    _, claimed = technician.request(
        "POST",
        f"/tickets/{ticket['ticketId']}/claim",
        {"expectedVersion": ticket["version"]},
    )
    technician.request(
        "PUT",
        f"/tickets/{ticket['ticketId']}/status",
        {"status": "IN_PROGRESS", "expectedVersion": claimed["version"]},
    )
    technician.request("GET", "/notifications?page=0&size=20")
    technician.request("GET", "/reports/tickets?page=0&size=50")
    admin.request("GET", "/reports/assets?page=0&size=50")
    admin.request("GET", "/reports/agents?page=0&size=50")
    ai = multipart_source(admin)

    auditor = Api()
    auditor.login(
        identities["users"]["auditor"]["username"],
        identities["users"]["auditor"]["password"],
    )
    deadline = time.monotonic() + 60
    audit = {}
    while time.monotonic() < deadline:
        _, audit = auditor.request("GET", "/audit/events?page=0&size=200")
        if audit.get("totalElements", 0) > 0:
            break
        time.sleep(2)
    else:
        raise E2EError("Audit projection remained empty")

    evidence = {
        "schemaVersion": "1.0",
        "result": "PASS",
        "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "assetId": asset["assetId"],
        "agentId": agent["agentId"],
        "snapshotId": snapshot["snapshotId"],
        "sseObserved": True,
        "taskId": task["taskId"],
        "scopeId": scope["scopeId"],
        "executorId": executor["executorId"],
        "jobId": job["jobId"],
        "discoveredDevices": devices.get("totalElements", 0),
        "ticketId": ticket["ticketId"],
        "auditEventsObserved": audit["totalElements"],
        "ai": ai,
    }
    target = ROOT / "evidence" / f"e2e-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.json"
    target.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"e2e: PASS ({target})")
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("seed", "e2e"))
    args = parser.parse_args()
    try:
        seed() if args.command == "seed" else run_e2e()
    except (E2EError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
