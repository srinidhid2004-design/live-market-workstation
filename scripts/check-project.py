"""Deterministic, read-only preservation, lock and syntax checks for Windows CI."""
from __future__ import annotations

import argparse
import ast
import collections
import hashlib
import importlib.metadata
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
from urllib.parse import unquote, urlsplit
import zlib

PYTHON = (3, 14, 7)
NODE = "v24.20.0"
MANIFEST = Path(__file__).with_name("protected-files.json")
PRIVATE_INPUTS = (
    "backend/data/observations.sqlite3",
    "frontend/.cache/09ka-historical-evidence/historical-evidence.sqlite3",
)
FORBIDDEN_PARTS = frozenset({".git", ".venv", "venv", "node_modules", ".cache", "__pycache__",
    "dist", "build", "logs", "coverage", "playwright-report", "test-results", "provider-cache"})
PRIVATE_PATH = re.compile(
    r"(?i)(?:\b[a-z]:[\\/]|(?<![\w./\\])\\\\[a-z0-9][a-z0-9._-]*\\[a-z0-9]|"
    r"/(?:Users|home)/|file:[/]{2}(?:[/\\]|[a-z0-9]))"
)
CREDENTIAL = re.compile(r"(?i)(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"(?:authorization|set-cookie)\s*:\s*(?:bearer|basic|session=))")


class CheckFailed(ValueError):
    pass


def need(condition, message):
    if not condition:
        raise CheckFailed(message)


def git(root: Path, *args: str) -> bytes:
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args], capture_output=True, timeout=30)
    need(result.returncode == 0, "read_only_git_check_failed")
    return result.stdout


def candidate_paths(root: Path, include_untracked: bool = False) -> list[str]:
    values = git(root, "ls-files", "-z").split(b"\0")
    if include_untracked:
        values += git(root, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0")
    return sorted({value.decode("utf-8") for value in values if value})


def inspect_name(name: str) -> None:
    path = Path(name)
    lower = name.lower()
    need(not path.is_absolute() and ".." not in path.parts, "unsafe_tracked_path")
    need(not any(part.lower() in FORBIDDEN_PARTS for part in path.parts), "generated_or_private_file_tracked")
    need(not re.search(r"(?:\.(?:sqlite3?|db)(?:-(?:wal|shm|journal))?|\.py[co]|\.log(?:\..*)?)$", lower),
        "runtime_database_or_generated_file_tracked")
    need(not (path.name.startswith(".env") or path.name in {".envrc", ".npmrc.local"}), "private_configuration_tracked")
    need(not any(word in lower for word in ("normalized-snapshot", "provider-progress", "provider-cache")),
        "raw_provider_file_tracked")


def inspect_text(text: str) -> None:
    need(PRIVATE_PATH.search(text) is None, "private_absolute_path_in_candidate")
    need(CREDENTIAL.search(text) is None, "credential_in_candidate")


def png_check(data: bytes) -> dict:
    need(data.startswith(b"\x89PNG\r\n\x1a\n"), "invalid_evidence_image")
    offset, width, height, ended = 8, None, None, False
    while offset < len(data):
        need(offset + 12 <= len(data), "invalid_png_chunk")
        size = int.from_bytes(data[offset:offset + 4], "big")
        kind = data[offset + 4:offset + 8]
        body = data[offset + 8:offset + 8 + size]
        need(offset + size + 12 <= len(data), "invalid_png_chunk")
        crc = int.from_bytes(data[offset + size + 8:offset + size + 12], "big")
        need(zlib.crc32(kind + body) & 0xffffffff == crc, "invalid_png_crc")
        need(kind not in {b"tEXt", b"iTXt", b"zTXt", b"eXIf"}, "private_image_metadata_rejected")
        if kind == b"IHDR":
            width, height = struct.unpack(">II", body[:8])
        offset += size + 12
        if kind == b"IEND":
            ended = True
            break
    need(ended and offset == len(data) and width and height, "invalid_png_termination")
    return {"width": width, "height": height}


def markdown_check(root: Path, names: list[str]) -> dict:
    pages, slugs = {}, {}
    for name in names:
        if not name.endswith(".md"):
            continue
        fence, visible, seen, anchors = None, [], collections.Counter(), set()
        for line in (root / name).read_text(encoding="utf-8-sig").splitlines():
            marker = re.match(r"^\s*(`{3,}|~{3,})", line)
            if marker:
                mark = marker[1]
                if fence is None:
                    fence = (mark[0], len(mark))
                elif mark[0] == fence[0] and len(mark) >= fence[1]:
                    fence = None
                continue
            if fence is not None:
                continue
            visible.append(line)
            heading = re.match(r"^\s{0,3}#{1,6}\s+(.+?)(?:\s+#+\s*)?$", line)
            if heading:
                slug = re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", re.sub(r"<[^>]*>", "", heading[1]).lower().strip()))
                number = seen[slug]
                seen[slug] += 1
                anchors.add(slug if not number else slug + "-" + str(number))
        need(fence is None, "unclosed_markdown_fence")
        pages[name], slugs[name] = "\n".join(visible), anchors
    links = 0
    for name, text in pages.items():
        for match in re.finditer(r'''!?\[[^\]]*\]\((<[^>]+>|[^\s)]+)(?:\s+["'][^)]*)?\)''', text):
            target = urlsplit(match[1].strip("<>"))
            if target.scheme or target.netloc:
                continue
            links += 1
            destination = (root / name).parent.joinpath(unquote(target.path)).resolve() if target.path else root / name
            try:
                relative = destination.relative_to(root).as_posix()
            except ValueError:
                raise CheckFailed("markdown_link_outside_project") from None
            need(destination.exists(), "missing_local_markdown_link")
            if target.fragment:
                need(relative in slugs and unquote(target.fragment) in slugs[relative], "missing_markdown_anchor")
    return {"markdown_files": len(pages), "local_links": links}


def preservation(root: Path, include_untracked=False, require_private_data_absent=False) -> dict:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    names = candidate_paths(root, include_untracked)
    need(bool(names), "empty_source_checkout")
    tracked = set(candidate_paths(root))
    for name, expected in manifest["files"].items():
        need(name in tracked, "protected_material_not_tracked")
        path = root / name
        need(path.is_file() and not path.is_symlink(), "protected_material_missing")
        blob = git(root, "hash-object", "--path=" + name, "--", name).decode().strip()
        need(blob == expected["git_blob"], "protected_material_changed")
        canonical = git(root, "cat-file", "blob", expected["git_blob"])
        need(hashlib.sha256(canonical).hexdigest() == expected["canonical_sha256"], "protected_identity_mismatch")
    images = 0
    for name in names:
        inspect_name(name)
        path = root / name
        need(path.is_file() and not path.is_symlink(), "non_regular_candidate")
        data = path.read_bytes()
        if name.lower().endswith(".png"):
            png_check(data)
            images += 1
        else:
            try:
                inspect_text(data.decode("utf-8-sig"))
            except UnicodeError:
                raise CheckFailed("unapproved_binary_candidate") from None
    for relative in PRIVATE_INPUTS:
        need(relative not in tracked, "private_database_tracked")
        if require_private_data_absent:
            path = root / relative
            need(not path.exists() and not any(path.parent.glob(path.name + "-*")), "private_database_present_in_clean_checkout")
    lock = json.loads((root / "frontend/package-lock.json").read_text())
    for package in lock["packages"].values():
        source = package.get("resolved")
        need(source is None or source.startswith("https://registry.npmjs.org/"), "nonofficial_npm_registry_in_lock")
    report = {"files": len(names), "protected_files": len(manifest["files"]), "evidence_images": images,
        "private_data_absence_required": require_private_data_absent}
    report.update(markdown_check(root, names))
    return report


def allowed(rules, value):
    return not rules or ("!" + value not in rules and
        (not [item for item in rules if not item.startswith("!")] or value in rules))


def dependencies(root: Path) -> dict:
    need(sys.version_info[:3] == PYTHON, "locked_python_runtime_unavailable")
    result = subprocess.run(["node.exe", "-p", "JSON.stringify([process.version,process.platform,process.arch])"],
        capture_output=True, text=True, timeout=10)
    need(result.returncode == 0, "locked_node_runtime_unavailable")
    node, os_name, cpu = json.loads(result.stdout)
    need(node == NODE and os_name == "win32" and cpu == "x64", "locked_node_runtime_unavailable")
    count = 0
    for line in (root / "backend/requirements.lock.txt").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        need(re.fullmatch(r"[A-Za-z0-9_.-]+==[A-Za-z0-9_.+-]+", line) is not None, "unpinned_python_requirement")
        name, version = line.split("==")
        try:
            actual = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            raise CheckFailed("locked_python_dependency_missing") from None
        need(actual == version, "locked_python_dependency_mismatch")
        count += 1
    lock = json.loads((root / "frontend/package-lock.json").read_text())
    manifest = json.loads((root / "frontend/package.json").read_text())
    node_count = 0
    for relative, package in lock["packages"].items():
        if not relative or not allowed(package.get("os"), os_name) or not allowed(package.get("cpu"), cpu):
            continue
        path = root / "frontend" / relative / "package.json"
        need(path.is_file(), "locked_node_dependency_missing")
        need(json.loads(path.read_text())["version"] == package["version"], "locked_node_dependency_mismatch")
        node_count += 1
    direct = {**manifest.get("dependencies", {}), **manifest.get("devDependencies", {})}
    for name, version in direct.items():
        need(re.fullmatch(r"\d+\.\d+\.\d+", version) is not None, "unpinned_direct_node_dependency")
        need(json.loads((root / "frontend/node_modules" / name / "package.json").read_text())["version"] == version,
            "direct_node_dependency_mismatch")
    return {"python_runtime": ".".join(map(str, PYTHON)), "node_runtime": NODE,
        "python_pins": count, "node_applicable_pins": node_count, "direct_node_pins": len(direct)}


def syntax(root: Path, include_untracked=False) -> dict:
    counts = {"python": 0, "javascript": 0}
    for name in candidate_paths(root, include_untracked):
        path = root / name
        if path.suffix == ".py":
            ast.parse(path.read_bytes(), filename=name)
            counts["python"] += 1
        elif path.suffix in {".js", ".mjs", ".cjs"}:
            result = subprocess.run(["node.exe", "--check", str(path)], capture_output=True, timeout=15)
            need(result.returncode == 0, "javascript_syntax_failure")
            counts["javascript"] += 1
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--mode", choices=("preservation", "dependencies", "syntax", "all"), default="all")
    parser.add_argument("--include-untracked", action="store_true")
    parser.add_argument("--require-private-data-absent", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        need((root / "AGENTS.md").is_file(), "repository_root_required")
        report = {"status": "passed", "checks": {}}
        if args.mode in {"preservation", "all"}:
            report["checks"]["preservation"] = preservation(root, args.include_untracked, args.require_private_data_absent)
        if args.mode in {"dependencies", "all"}:
            report["checks"]["dependencies"] = dependencies(root)
        if args.mode in {"syntax", "all"}:
            report["checks"]["syntax"] = syntax(root, args.include_untracked)
        print(json.dumps(report, sort_keys=True))
        return 0
    except (CheckFailed, OSError, ValueError, SyntaxError, subprocess.TimeoutExpired) as error:
        message = str(error) if isinstance(error, CheckFailed) else "local_verification_failed"
        print(json.dumps({"status": "failed", "failure_code": message}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
