#!/usr/bin/env python3

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("qa", HERE / "qa.py")
assert spec and spec.loader
qa = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qa)


class QaDeploymentTest(unittest.TestCase):
    def setUp(self) -> None:
        self.compose = (HERE / "compose.yaml").read_text(encoding="utf-8")
        self.nginx = (HERE / "nginx.conf").read_text(encoding="utf-8")
        self.manifest = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))

    def test_closed_installation_identity(self) -> None:
        self.assertEqual("qa", self.manifest["environment"])
        self.assertEqual("jaxon-qa-local-001", self.manifest["installationId"])
        self.assertEqual("linux/amd64", self.manifest["platform"])
        self.assertEqual(Path("/home/usuario/Documentos/J-AXON-QA"), qa.ROOT)

    def test_all_images_are_digest_pinned(self) -> None:
        for image in self.manifest["images"].values():
            self.assertRegex(image["reference"], r"^[^@\s]+@sha256:[0-9a-f]{64}$")
        self.assertNotIn(":latest", self.compose.lower())
        self.assertNotRegex(self.compose, r"(?m)^\s*build:")

    def test_only_authorized_ports_are_published(self) -> None:
        self.assertEqual(1, self.compose.count('published: "443"'))
        self.assertEqual(1, self.compose.count('published: "2022"'))
        self.assertEqual(2, self.compose.count("host_ip: 127.0.0.1"))
        for forbidden in ('published: "3000"', 'published: "5432"', 'published: "8080"'):
            self.assertNotIn(forbidden, self.compose)

    def test_internal_networks_and_no_docker_socket(self) -> None:
        self.assertRegex(self.compose, r"qa-data:\n(?:.*\n)*?\s+internal: true")
        self.assertRegex(self.compose, r"qa-sftp-control:\n(?:.*\n)*?\s+internal: true")
        self.assertNotIn("/var/run/docker.sock", self.compose)
        self.assertNotIn("privileged:", self.compose)
        self.assertNotIn("network_mode: host", self.compose)

    def test_proxy_is_closed_non_root_and_sse_safe(self) -> None:
        proxy = self.manifest["images"]["proxy"]
        self.assertEqual("1.30.8-alpine-slim", proxy["version"])
        self.assertEqual("Apache-2.0", proxy["license"])
        self.assertIn('user: "101:101"', self.compose)
        self.assertIn("read_only: true", self.compose)
        self.assertIn("ssl_protocols TLSv1.2 TLSv1.3;", self.nginx)
        self.assertIn("proxy_buffering off;", self.nginx)
        self.assertIn("proxy_cache off;", self.nginx)
        self.assertIn(
            "location ~ ^/api/v1/assets/[0-9a-fA-F-]+/technical-state/events$",
            self.nginx,
        )
        self.assertNotIn("location /api/v1/assets/ {", self.nginx)
        self.assertNotRegex(self.nginx, re.compile(r"X-Forwarded-", re.IGNORECASE))
        self.assertNotRegex(self.nginx, re.compile(r"stub_status|dashboard|admin", re.IGNORECASE))

    def test_secrets_are_external_files(self) -> None:
        self.assertNotRegex(self.compose, re.compile(r"(?i)(password|token):\s+[^/\n]"))
        self.assertIn("POSTGRES_PASSWORD_FILE:", self.compose)
        self.assertIn("SPRING_CONFIG_IMPORT: configtree:/run/secrets/backend/", self.compose)
        self.assertNotIn("env_file:", self.compose)

    def test_database_roles_and_flyway_are_separated(self) -> None:
        self.assertIn("JAXON_DB_USERNAME: jaxon_migrator", self.compose)
        self.assertIn("JAXON_DB_USERNAME: jaxon_runtime", self.compose)
        self.assertIn('SPRING_FLYWAY_ENABLED: "true"', self.compose)
        self.assertIn('SPRING_FLYWAY_ENABLED: "false"', self.compose)
        roles = (HERE / "sql/roles.sql").read_text(encoding="utf-8")
        self.assertIn("GRANT CONNECT, CREATE, TEMPORARY", roles)
        self.assertNotIn("CREATE ON DATABASE jaxon_qa TO jaxon_runtime", roles)

    def test_mailbox_roots_match_the_provisioned_layout(self) -> None:
        self.assertIn("JAXON_SFTPGO_ADMIN_API_URL: http://sftpgo:8080/api/v2", self.compose)
        self.assertIn("JAXON_COLLECTOR_MAILBOX_ROOT: /srv/sftpgo/data", self.compose)
        self.assertIn("JAXON_COLLECTOR_TASK_PUBLICATION_ROOT: /srv/sftpgo/tasks", self.compose)
        self.assertIn(
            "JAXON_DISCOVERY_JOB_PUBLICATION_ROOT: /srv/sftpgo/discovery-jobs",
            self.compose,
        )
        self.assertIn(
            "JAXON_DISCOVERY_RESULT_MAILBOX_ROOT: /srv/sftpgo/discovery-results",
            self.compose,
        )

    def test_reset_literals_and_scope_are_fail_closed(self) -> None:
        source = (HERE / "qa.py").read_text(encoding="utf-8")
        self.assertIn('confirm_environment != "qa"', source)
        self.assertIn("confirm_id != INSTALLATION_ID", source)
        self.assertIn("if ROOT not in target.resolve().parents", source)
        self.assertIn('"evidence"', source)
        self.assertNotIn("shutil.rmtree(ROOT)", source)

    def test_manifest_contains_exactly_eight_python_assets(self) -> None:
        assets = self.manifest["pythonRelease"]["assets"]
        self.assertEqual(8, len(assets))
        for digest in assets.values():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_sql_literal_is_safe(self) -> None:
        self.assertEqual("'a''b'", qa.sql_literal("a'b"))


if __name__ == "__main__":
    unittest.main()
