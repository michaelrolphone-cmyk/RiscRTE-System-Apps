"""Contract checks for source qualification without public package writes."""
import json
from pathlib import Path
import re
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]


class QualificationWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # BaseLoader preserves the Actions YAML 1.2 key `on` as a string.
        cls.workflow = yaml.load(
            (ROOT / ".github/workflows/tof-container.yml").read_text(),
            Loader=yaml.BaseLoader)
        cls.lock = json.loads((ROOT / "deploy/tof/source-lock.json").read_text())
        cls.job = cls.workflow["jobs"]["portable-image"]
        cls.steps = cls.job["steps"]

    def test_public_workflow_cannot_publish_packages(self):
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        for job in self.workflow["jobs"].values():
            self.assertNotIn("uses", job, "A reusable job could delegate package writes")
            self.assertNotIn("write", job.get("permissions", {}).values())
            for step in job["steps"]:
                self.assertNotRegex(step.get("run", ""),
                                    r"\bdocker\s+(?:login|push)\b|images\.py\s+publish\b|ghcr\.py\s+private\b")
                self.assertNotRegex(step.get("uses", ""), r"docker/(?:login|build-push)-action")
                self.assertNotIn("secrets.", json.dumps(step.get("env", {})))

    def test_main_pr_and_manual_runs_require_both_native_platforms(self):
        events = self.workflow["on"]
        self.assertEqual(events["push"]["branches"], ["main"])
        self.assertIn("pull_request", events)
        self.assertIn("workflow_dispatch", events)
        self.assertNotIn("if", self.job, "Main must not skip source qualification")
        self.assertEqual(self.job["runs-on"], "${{ matrix.runner }}")
        entries = self.job["strategy"]["matrix"]["include"]
        self.assertEqual(len(entries), 2)
        self.assertEqual({(x["arch"], x["platform"], x["runner"]) for x in entries}, {
            ("amd64", "linux/amd64", "ubuntu-latest"),
            ("arm64", "linux/arm64", "ubuntu-24.04-arm"),
        })
        self.assertEqual(self.job["strategy"]["fail-fast"], "false")

    def test_checkouts_bind_primary_and_secondary_sources(self):
        checkouts = [s for s in self.steps if s.get("uses", "").startswith("actions/checkout@")]
        primary = [s for s in checkouts if "repository" not in s.get("with", {})]
        secondary = [s for s in checkouts if "repository" in s.get("with", {})]
        self.assertEqual(len(primary), 1)
        self.assertEqual(primary[0]["with"]["ref"],
                         "${{ github.event.pull_request.head.sha || github.sha }}")
        self.assertEqual(len(secondary), 1)
        self.assertEqual(secondary[0]["with"]["repository"], self.lock["core"]["repository"])
        self.assertEqual(secondary[0]["with"]["ref"], self.lock["core"]["ci_revision"])
        self.assertRegex(secondary[0]["with"]["ref"], r"^[0-9a-f]{40}$")
        for checkout in checkouts:
            self.assertEqual(checkout["with"]["persist-credentials"], "false")

    def test_qualification_failure_cannot_be_ignored(self):
        self.assertNotIn("continue-on-error", self.job)
        commands = [s for s in self.steps if "deploy/tof/ci.py" in s.get("run", "")]
        self.assertEqual(len(commands), 1)
        step = commands[0]
        self.assertNotIn("continue-on-error", step)
        self.assertNotIn("if", step)
        self.assertEqual(step["env"]["EXPECTED_PLATFORM"], "${{ matrix.platform }}")
        command = step["run"]
        self.assertIn("docker version --format", command)
        self.assertIn('--platform "$EXPECTED_PLATFORM"', command)
        self.assertNotIn("--verify-only", command)
        self.assertNotRegex(command, r"\|\|\s*(?:true|:)\b|set\s+\+e")

    def test_public_artifacts_contain_only_source_and_test_metadata(self):
        uploads = [s for s in self.steps if s.get("uses", "").startswith("actions/upload-artifact@")]
        self.assertEqual(len(uploads), 1)
        upload = uploads[0]
        self.assertEqual(upload["if"], "always()")
        self.assertEqual(upload["with"]["if-no-files-found"], "error")
        self.assertEqual(upload["with"]["name"],
                         "tof-qualification-${{ github.event.pull_request.head.sha || github.sha }}-${{ matrix.arch }}")
        paths = upload["with"]["path"].splitlines()
        self.assertEqual({Path(p).name for p in paths}, {
            "image-receipt.json", "images.lock.json", "source-proof.json",
            "build.log", "help.log", "tests.log",
        })
        self.assertTrue(all(p.startswith("${{ runner.temp }}/tof-artifacts/") for p in paths))
        self.assertTrue(all(not re.search(r"[*!?]|\.tar", p) for p in paths))


if __name__ == "__main__":
    unittest.main()
