"""Offline tests for the bundled CADPlan runtime, private installation and host fallback."""
from argparse import Namespace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import agent
import companion
from order_cadplan import compile_order, validate_plan
from run_native_dwg import run, HostUnavailable


class BundledPlan(unittest.TestCase):
    def test_no_site_packages_or_pythonpath_required(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "src"
            src.mkdir()
            (src / "__init__.py").write_text("raise RuntimeError('wrong src package')")
            result = subprocess.run([sys.executable, "-S", str(ROOT/"scripts/agent.py"), "--offline",
                                     "--cache", str(src/"cache"), "check"],
                                    cwd=folder, env=dict(os.environ, PYTHONPATH=folder),
                                    capture_output=True, check=True, timeout=20)
            check = json.loads(result.stdout)
            self.assertEqual(check["self_test"], "PASS")
            self.assertEqual(check["version"], "v1.8.0-rc.1")
            self.assertFalse((src/"cache").exists())

    def test_integrity_check_before_import(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "技能 自检"
            (root/"scripts").mkdir(parents=True)
            (root/"assets/companion").mkdir(parents=True)
            runner = root/"scripts/companion.py"
            shutil.copy(companion.__file__, runner)
            archive = root/"assets/companion/cadplan-runtime.zip"
            for payload, text in ((None, "Missing CADPlan"), (b"bad zip", "SHA-256"),
                                  (companion.ARCHIVE.read_bytes(), "PASS")):
                if payload:
                    archive.write_bytes(payload)
                result = subprocess.run([sys.executable, "-I", "-S", str(runner)],
                                        capture_output=True, timeout=15)
                self.assertIn(text, (result.stderr + result.stdout).decode())
                self.assertEqual(result.returncode, 0 if text == "PASS" else 2)

    def test_all_eight_dry_runs(self):
        assets = ROOT / "assets"
        samples = sorted(assets.glob("*/order.json")) + sorted((assets/"public-drawings").glob("*.json"))
        self.assertEqual(len(samples), 8)
        for path in samples:
            with self.subTest(path=path):
                plan = compile_order(path.read_bytes())
                report = validate_plan(plan)
                self.assertEqual(report["dry_run_steps"], len(plan["steps"]))
                self.assertEqual(report["sha256"], companion.SHA256)
                self.assertEqual(report["autocad"], "NOT_TESTED")

    def test_self_test_does_not_replace_order_validation(self):
        for plan in (None, {}, {"steps": []}, {"steps": [{"op": "unknown"}]}):
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                validate_plan(plan)

    def test_current_runtime_does_not_load_local_src(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"src").mkdir()
            (root/"src/__init__.py").write_text("raise RuntimeError('wrong src package')")
            subprocess.run([sys.executable, str(ROOT/"scripts/draw_from_order.py"),
                            "--source", str(ROOT/"assets/rounded-mount/order.json"),
                            "--output", str(root/"plan.json"), "--backend", "cadplan"],
                           capture_output=True, check=True, timeout=30, cwd=root,
                           env=dict(os.environ, PYTHONPATH=folder))
            self.assertTrue((root/"plan.json").is_file())


class PrivateRuntime(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cache = Path(tmp.name) / "private"
        self.args = Namespace(cache=self.cache, managed=True, offline=True, wheelhouse=None)

    def test_offline_missing_means_no_pip_or_cache_creation(self):
        with patch("agent.setup") as start, self.assertRaisesRegex(ValueError, "Offline"):
            agent.choose_python(self.args, False)
        start.assert_not_called()
        self.assertFalse(self.cache.exists())

    def test_use_suitable_current_environment(self):
        self.args.managed = False
        with patch("agent.compatible", return_value=True):
            self.assertEqual(agent.choose_python(self.args, False), Path(sys.executable))
        self.assertFalse(self.cache.exists())

    def test_failed_setup_not_published(self):
        self.args.offline = False
        self.cache.mkdir()
        other = self.cache / "unrelated"
        other.write_text("keep")
        with patch("agent.setup", side_effect=OSError("pip failed")), self.assertRaises(OSError):
            agent.choose_python(self.args, False)
        self.assertFalse(list(self.cache.rglob("env-*")))
        self.assertEqual(other.read_text(), "keep")

    def test_reuse_only_after_probe_and_distinguish_windows(self):
        def simulate_install(root, native, wheelhouse):
            (root / ".ready").touch()
            return agent.interpreter(root)
        self.args.offline = False
        with patch("agent.setup", side_effect=simulate_install) as start:
            first = agent.choose_python(self.args, False)
            self.args.offline = True
            with patch("agent.compatible", return_value=True):
                self.assertEqual(first, agent.choose_python(self.args, False))
                with self.assertRaisesRegex(ValueError, "Offline"):
                    agent.choose_python(self.args, True)
            with patch("agent.compatible", return_value=False), self.assertRaisesRegex(ValueError, "Offline"):
                agent.choose_python(self.args, False)
            start.assert_called_once()

    def test_wheelhouse_enforces_local_binary_hashes(self):
        self.cache.mkdir()
        with patch("agent.venv.EnvBuilder"), patch("agent.subprocess.run") as call, \
             patch("agent.compatible", return_value=True):
            agent.setup(self.cache, True, self.cache)
        cmd = call.call_args.args[0]
        self.assertIn("--no-index", cmd)
        self.assertIn("--require-hashes", cmd)
        self.assertIn("--only-binary=:all:", cmd)
        self.assertNotIn("--index-url", cmd)
        self.assertIn(str(agent.ASSETS / "windows.lock"), cmd)
        self.assertNotEqual(cmd[0], sys.executable)


class NativeFallback(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        job = ROOT / "assets/engineering-example"
        self.args = Namespace(source=job/"order.json", plan=self.directory/"plan.json",
                              baseline=job/"baseline.json", baseline_sha256=(job/"pin.txt").read_text().strip(),
                              document=job/"design.txt", bindings=job/"bindings.json",
                              template=None, timeout=20, fallback_dxf=True)
        self.args.plan.write_text(json.dumps(compile_order(self.args.source.read_bytes())))
        self.report = dict(native_readback="NOT_TESTED", order_acceptance="NOT_TESTED")

    def test_dxf_checked_separately_and_dwg_remains_blocked(self):
        with patch("run_native_dwg.host_roundtrip", side_effect=HostUnavailable("no host")), \
             self.assertRaises(HostUnavailable):
            run(self.args, self.directory, self.report)
        self.assertEqual(self.report["native_readback"], "NOT_TESTED")
        self.assertEqual(self.report["order_acceptance"], "NOT_TESTED")
        self.assertEqual(self.report["fallback_dxf"]["acceptance"], "BASELINE_CHECKS_PASSED")
        evidence = json.loads((self.directory/"fallback-acceptance.json").read_bytes())
        self.assertEqual(evidence["drawing"]["sha256"], self.report["fallback_dxf"]["sha256"])
        self.assertFalse(evidence["engineering_release"])
        self.assertFalse((self.directory/"candidate.dwg").exists())

    def test_no_fallback_after_drawing_started(self):
        self.report["native_readback"] = "IN_PROGRESS"
        with patch("run_native_dwg.host_roundtrip", side_effect=HostUnavailable("too late")), \
             self.assertRaises(HostUnavailable):
            run(self.args, self.directory, self.report)
        self.assertFalse((self.directory/"fallback.dxf").exists())

    def test_no_fallback_on_bad_baseline(self):
        self.args.baseline_sha256 = "1"*64
        with patch("run_native_dwg.host_roundtrip") as host, self.assertRaisesRegex(ValueError, "digest differs"):
            run(self.args, self.directory, self.report)
        host.assert_not_called()
        self.assertFalse((self.directory/"fallback.dxf").exists())
