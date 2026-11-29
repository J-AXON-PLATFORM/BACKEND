#!/usr/bin/env python3
"""Regression tests for component-specific image publication gating."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("image-change-plan.py")
SPEC = importlib.util.spec_from_file_location("image_change_plan", SCRIPT)
assert SPEC and SPEC.loader
image_change_plan = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(image_change_plan)


class ImageChangePlanTest(unittest.TestCase):
    def test_deployment_and_docs_publish_nothing(self) -> None:
        self.assertEqual(
            image_change_plan.plan(
                ["deploy/qa/compose.yaml", "doc/docs/10-devops/CONTENEDORES.md"]
            ),
            {"backend": False, "postgres": False, "sftpgo": False},
        )

    def test_each_recipe_only_publishes_its_component(self) -> None:
        self.assertEqual(
            image_change_plan.plan(["docker/postgres-pgvector-runtime.Dockerfile"]),
            {"backend": False, "postgres": True, "sftpgo": False},
        )
        self.assertEqual(
            image_change_plan.plan(["docker/sftpgo-runtime.Dockerfile"]),
            {"backend": False, "postgres": False, "sftpgo": True},
        )

    def test_backend_inputs_do_not_publish_infrastructure(self) -> None:
        self.assertEqual(
            image_change_plan.plan(["src/main/java/com/jaxon/Application.java"]),
            {"backend": True, "postgres": False, "sftpgo": False},
        )

    def test_unknown_paths_publish_nothing_not_all_images(self) -> None:
        self.assertEqual(
            image_change_plan.plan(["new/non-image-file"]),
            {"backend": False, "postgres": False, "sftpgo": False},
        )

    def test_ambiguous_push_fails_closed_to_all(self) -> None:
        self.assertEqual(
            image_change_plan.plan([], force_all=True),
            {"backend": True, "postgres": True, "sftpgo": True},
        )


if __name__ == "__main__":
    unittest.main()
