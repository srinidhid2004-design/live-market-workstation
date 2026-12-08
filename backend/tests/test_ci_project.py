"""Read-only CI preservation and content-policy regression checks."""
import importlib.util
from pathlib import Path
import struct
import unittest
import zlib


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("ci_project_checker", ROOT / "scripts/check-project.py")
CHECKS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKS)


def png(*extra):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + b"".join(chunk(kind, body) for kind, body in extra)
        + chunk(b"IDAT", zlib.compress(b"\0\0\0\0")) + chunk(b"IEND", b""))


class ProjectPolicyTests(unittest.TestCase):
    def test_ordinary_tracked_source_is_allowed(self):
        CHECKS.inspect_name("backend/app/main.py")
        CHECKS.inspect_name(".github/workflows/windows-checks.yml")
        CHECKS.inspect_text("A bounded deterministic simulated check.")

    def test_runtime_generated_dependency_and_credential_paths_are_rejected(self):
        for name in ["backend/data/recording.sqlite3", "backend/data/recording.sqlite3-wal",
                     "frontend/node_modules/package/index.js", "frontend/dist/index.html",
                     "frontend/.cache/results.json", ".env", "server.log", "raw/normalized-snapshot.json"]:
            with self.subTest(name=name), self.assertRaises(CHECKS.CheckFailed):
                CHECKS.inspect_name(name)

    def test_private_paths_and_credential_content_are_rejected(self):
        for value in ["C:" + chr(92) + "Users" + chr(92) + "private", "/" + "home/private/project",
                      chr(92) * 2 + "server" + chr(92) + "share", "file:" + "//private/path",
                      "file:" + "///private/path", "D:" + "/private/project",
                      "ghp_" + "x" * 40, "Author" + "ization: Bearer private"]:
            with self.subTest(value=value[:4]), self.assertRaises(CHECKS.CheckFailed):
                CHECKS.inspect_text(value)

    def test_relative_paths_and_path_pattern_source_are_allowed(self):
        CHECKS.inspect_text("backend" + chr(92) * 2 + "Lib" + chr(92) * 2 + "site-packages")
        CHECKS.inspect_text("The bare file URI scheme is file:" + "//")
        CHECKS.inspect_text(CHECKS.PRIVATE_PATH.pattern)

    def test_platform_optional_lock_entries_are_filtered_exactly(self):
        self.assertTrue(CHECKS.allowed(None, "win32"))
        self.assertTrue(CHECKS.allowed(["win32"], "win32"))
        self.assertFalse(CHECKS.allowed(["darwin"], "win32"))
        self.assertFalse(CHECKS.allowed(["!win32"], "win32"))
        self.assertTrue(CHECKS.allowed(["!darwin"], "win32"))

    def test_png_crc_size_and_metadata_are_verified(self):
        self.assertEqual(CHECKS.png_check(png()), {"width": 1, "height": 1})
        for kind in [b"tEXt", b"iTXt", b"zTXt", b"eXIf"]:
            with self.subTest(kind=kind), self.assertRaises(CHECKS.CheckFailed):
                CHECKS.png_check(png((kind, b"not uploaded")))
        with self.assertRaises(CHECKS.CheckFailed):
            CHECKS.png_check(png() + b"trailing")
        broken = bytearray(png())
        broken[20] ^= 1
        with self.assertRaises(CHECKS.CheckFailed):
            CHECKS.png_check(bytes(broken))


if __name__ == "__main__":
    unittest.main()
