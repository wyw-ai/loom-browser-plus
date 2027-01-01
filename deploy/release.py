#!/usr/bin/env python3
"""Verify a Browser Plus package and render its DevOps source snapshot.

    python deploy/release.py --archive dist/browser-plus-linux-x64.tar.gz

The archive must already have been produced by `npm run package`. Release output
contains a verified `deploy/deployment.json` and a `RELEASE.json` provenance
record. The package itself is not copied again; its source path is retained.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath

import yaml

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "deploy/deployment.yaml"
MARKER = '"__PACKAGE_SHA256__"'
PACKAGE_NAME = "browser-plus-linux-x64"
EXPECTED_NODE = "v24.13.0"
EXPECTED_PLATFORM = "linux"
EXPECTED_ARCH = "x64"


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def git_commit():
    result = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def snapshot(root):
    entries = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise SystemExit(f"package contains a link: {path}")
        if path.is_file():
            relative = path.relative_to(root).as_posix()
            entries[relative] = [path.stat().st_mode & 0o111, sha256_file(path)]
    canonical = json.dumps(entries, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest(), entries


def extract(archive, destination):
    with tarfile.open(archive, "r:gz") as stream:
        for member in stream:
            parts = PurePosixPath(member.name).parts
            if not parts or parts[0] != PACKAGE_NAME or ".." in parts:
                raise SystemExit(f"unsafe package path: {member.name}")
            relative = Path(*parts[1:])
            if member.isdir():
                (destination / relative).mkdir(parents=True, exist_ok=True)
                continue
            if not member.isfile():
                raise SystemExit(f"package member is not a regular file: {member.name}")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            with stream.extractfile(member) as source, target.open("xb") as output:
                shutil.copyfileobj(source, output)
            os.chmod(target, 0o755 if member.mode & 0o111 else 0o644)


def verify(package):
    tree_digest, entries = snapshot(package)
    checked = 0
    for line in (package / "checksums.txt").read_text(encoding="utf-8").splitlines():
        expected, relative = line.split("  ", 1)
        if "/" in relative or ".." in Path(relative).parts:
            raise SystemExit(f"unsafe checksum path: {relative}")
        if sha256_file(package / relative) != expected:
            raise SystemExit(f"checksum mismatch: {relative}")
        checked += 1
    if not checked or checked != len(entries):
        raise SystemExit("checksum manifest does not cover the package")

    lock = json.loads((package / "release-lock.json").read_text(encoding="utf-8"))
    if lock["node"] != EXPECTED_NODE or lock["platform"] != EXPECTED_PLATFORM or lock["arch"] != EXPECTED_ARCH:
        raise SystemExit("release lock platform mismatch")
    app = yaml.safe_load((package / "app.yaml").read_text(encoding="utf-8"))
    package_json = json.loads((package / "package-lock.json").read_text(encoding="utf-8"))
    if app["app"]["code"] != "browser-plus":
        raise SystemExit("package app code mismatch")
    if str(app["app"]["version"]) != package_json["version"]:
        raise SystemExit("package app version mismatch")
    if app["app"]["platform"] != EXPECTED_PLATFORM or app["app"]["arch"] != EXPECTED_ARCH:
        raise SystemExit("package manifest platform mismatch")
    expected_exports = sorted(app["actions"])
    if sorted(app.get("exports", {}).get("actions", [])) != expected_exports:
        raise SystemExit("package static exports do not cover every action")
    return {
        "tree_digest": tree_digest,
        "entries": len(entries),
        "app": app["app"],
        "lock": lock,
        "exports": app["exports"],
    }


def render_manifest(digest):
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(MARKER) != 1:
        raise SystemExit(f"{TEMPLATE} must contain {MARKER} exactly once")
    rendered = template.replace(MARKER, f'"{digest}"')
    document = yaml.safe_load(rendered)
    if document["project"] != "browser-plus":
        raise SystemExit("deployment project mismatch")
    if document["artifacts"]["app"]["version"] != digest:
        raise SystemExit("rendered deployment digest mismatch")
    return rendered.encode("utf-8")


def release(archive, output):
    if archive.is_symlink() or not archive.is_file():
        raise SystemExit(f"archive is not a regular file: {archive}")
    checksum_path = Path(str(archive) + ".sha256")
    expected_digest, package_name = checksum_path.read_text(encoding="ascii").strip().split("  ", 1)
    if package_name != archive.name:
        raise SystemExit("checksum file names a different archive")
    actual_digest = sha256_file(archive)
    if actual_digest != expected_digest:
        raise SystemExit("archive SHA-256 mismatch")

    package_json = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    version = package_json["version"]
    output.mkdir(parents=True, exist_ok=False)
    staging = Path(tempfile.mkdtemp(prefix=".browser-plus-release-", dir=output.parent))
    try:
        package = staging / PACKAGE_NAME
        package.mkdir()
        extract(archive, package)
        verified = verify(package)
        commit = git_commit()
        if verified["lock"]["source_commit"] != commit:
            raise SystemExit("package source commit mismatch")
        deployment = output / "deploy"
        deployment.mkdir()
        (deployment / "deployment.json").write_bytes(render_manifest(verified["tree_digest"]))
        record = {
            "app": "browser-plus",
            "version": version,
            "sha256": actual_digest,
            "deployment_digest": verified["tree_digest"],
            "package": str(archive.resolve()),
            "source_commit": commit,
            "app": verified["app"],
            "exports": verified["exports"],
            "node": EXPECTED_NODE,
            "chromium": verified["lock"]["chromium"],
            "verified_entries": verified["entries"],
        }
        (output / "RELEASE.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        return record
    except BaseException:
        shutil.rmtree(output, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def main():
    default_archive = ROOT / "dist" / f"{PACKAGE_NAME}.tar.gz"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=default_archive)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    package_json = json.loads((ROOT / "package-lock.json").read_text(encoding="utf-8"))
    output = arguments.output or ROOT / "dist" / f"{package_json['version']}-release"
    print(json.dumps(release(arguments.archive, output), indent=2))


if __name__ == "__main__":
    main()
