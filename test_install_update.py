"""Update a synthetic standalone skill without touching the user's installation."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from install_skill import BASE, NAME, install


def snapshot(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class InstallUpdateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "本地 Agent"
        self.default = self.root / ".agents" / "skills" / "topology-verify"
        self.parent = self.root / "skills"
        self.folder = install(self.parent)
        for script in ("otdr_routes.py", "verify_svg.py"):
            (self.folder / "scripts" / script).unlink()
        (self.folder / "scripts/scan.py").write_bytes(b"# old version")
        self.custom = Path("references/自定义知识库.md")
        (self.folder / self.custom).write_bytes(b"local rules")
        self.old = snapshot(self.folder)

    def run_default_cli(self):
        env = dict(os.environ, HOME=str(self.root), USERPROFILE=str(self.root))
        return subprocess.run([sys.executable, "-B", "-X", "utf8", BASE / "install_skill.py"],
                              cwd=self.parent, env=env, capture_output=True, encoding="utf-8")

    def test_default_cli_installs_updates_and_skips_unchanged(self):
        result = self.run_default_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = snapshot(install(self.root / "clean"))
        self.assertEqual(snapshot(self.default), expected)

        (self.default / "scripts/scan.py").write_bytes(b"# old version")
        (self.default / self.custom).write_bytes(b"local rules")
        old = snapshot(self.default)
        result = self.run_default_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        agents = self.root / ".agents"
        backup, = agents.glob(f".{NAME}-backup-*/{NAME}")
        self.assertEqual(snapshot(backup), old)
        expected[self.custom] = old[self.custom]
        self.assertEqual(snapshot(self.default), expected)

        result = self.run_default_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(agents.glob(f".{NAME}-backup-*")), [backup.parent])
        self.assertEqual(snapshot(self.default), expected)

    def test_default_cli_rejects_foreign_directory(self):
        self.default.mkdir(parents=True)
        (self.default / "SKILL.md").write_bytes(b"unrelated skill")
        before = snapshot(self.root / ".agents")
        result = self.run_default_cli()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertEqual(snapshot(self.root / ".agents"), before)

    def test_default_cli_completes_manually_copied_skill(self):
        shutil.copytree(BASE / "skills" / NAME, self.default)
        self.assertFalse((self.default / "scripts/svg_tool.py").exists())
        result = self.run_default_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = snapshot(install(self.root / "clean"))
        actual = snapshot(self.default)
        self.assertEqual({p: actual[p] for p in expected}, expected)

    def test_cli_update_retains_custom_files_and_full_backup(self):
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", BASE / "install_skill.py",
                                 self.parent, "--update"], capture_output=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        backup, = self.root.glob(f".{NAME}-backup-*/{NAME}")
        self.assertIn(str(backup), result.stdout)
        self.assertEqual(snapshot(backup), self.old)
        self.assertEqual(list(self.parent.rglob("SKILL.md")), [self.folder / "SKILL.md"])
        expected = snapshot(install(self.root / "clean"))
        expected[self.custom] = self.old[self.custom]
        self.assertEqual(snapshot(self.folder), expected)

    def test_rejects_missing_foreign_and_source_directories(self):
        with self.assertRaises(OSError):
            install(self.root / "missing", update=True)
        with patch("install_skill.BASE", self.root):
            with self.assertRaisesRegex(OSError, "源码"):
                install(self.parent, update=True)
        note = self.folder / "SKILL.md"
        note.write_bytes(b"---\nname: unrelated\n---\n")
        original = snapshot(self.folder)
        with self.assertRaisesRegex(OSError, "未识别"):
            install(self.parent, update=True)
        self.assertEqual(snapshot(self.folder), original)

    def test_rejects_links_before_copying(self):
        outside = self.root / "outside"
        outside.write_bytes(b"private")
        entry = self.folder / "scripts/scan.py"
        entry.unlink()
        try:
            entry.symlink_to(outside)
        except OSError as exc:
            self.skipTest(str(exc))
        with self.assertRaisesRegex(OSError, "符号链接"):
            install(self.parent, update=True)
        self.assertTrue(entry.is_symlink())
        self.assertEqual(outside.read_bytes(), b"private")

    def test_failed_switch_restores_original(self):
        rename = Path.rename

        def fail_switch(source, target):
            if target == self.folder and (source / "scripts/verify_svg.py").exists():
                raise OSError("switch failed")
            return rename(source, target)

        with patch.object(Path, "rename", fail_switch), self.assertRaisesRegex(OSError, "switch failed"):
            install(self.parent, update=True)
        self.assertEqual(snapshot(self.folder), self.old)
        self.assertEqual(list(self.root.iterdir()), [self.parent])

    def test_failed_rollback_reports_intact_backup(self):
        rename = Path.rename

        def fail_publish_and_rollback(source, target):
            if target == self.folder:
                raise OSError("destination unavailable")
            return rename(source, target)

        with patch.object(Path, "rename", fail_publish_and_rollback):
            with self.assertRaisesRegex(OSError, "自动恢复失败") as error:
                install(self.parent, update=True)
        backup, = self.root.glob(f".{NAME}-backup-*/{NAME}")
        self.assertIn(str(backup), str(error.exception))
        self.assertEqual(snapshot(backup), self.old)


if __name__ == "__main__":
    unittest.main()
