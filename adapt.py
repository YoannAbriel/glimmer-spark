"""Verify and apply the pinned Spark patch set to the isolated engine."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATCHES = ROOT / "patches/v1"
ENGINE = ROOT / ".lab/engine"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare(name, pending=None):
    """Return verified postimages. Only engine.patch may already be installed."""
    manifest = json.loads((PATCHES / "manifest.json").read_text())[name]
    patch = PATCHES / f"{name}.patch"
    data = patch.read_bytes()
    if digest(data) != manifest["sha256"]:
        raise SystemExit(f"Checksum mismatch for {patch.name}")

    before = manifest["before"]
    after = manifest["after"]
    if not before or before.keys() != after.keys():
        raise SystemExit(f"Invalid file list for {patch.name}")

    sources = {}
    for path in before:
        source = ENGINE / path
        if source.resolve() != source or not source.is_relative_to(ENGINE):
            raise SystemExit(f"Unexpected source path: {path}")
        if pending and path in pending:
            sources[path] = pending[path]
        else:
            sources[path] = source.read_bytes()
    hashes = {path: digest(content) for path, content in sources.items()}
    if name == "engine" and hashes == after:
        return sources
    drift = [path for path in before if hashes[path] != before[path]]
    if drift:
        raise SystemExit(f"Unexpected input for {patch.name}: {', '.join(drift)}")

    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp).resolve()
        for path, content in sources.items():
            (stage / path).parent.mkdir(parents=True, exist_ok=True)
            (stage / path).write_bytes(content)
        # Stay independent of any checkout containing TMPDIR.
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env["GIT_CEILING_DIRECTORIES"] = str(stage.parent)
        subprocess.run(
            ["git", "apply", "--whitespace=error", "-"],
            cwd=stage,
            input=data,
            env=env,
            check=True,
        )
        result = {path: (stage / path).read_bytes() for path in after}
        for path, content in result.items():
            if digest(content) != after[path]:
                raise SystemExit(f"Unexpected result for {patch.name}: {path}")
        return result


def write_changed(path, data):
    """Publish a complete file and preserve timestamps on repeat installs."""
    if path.resolve() != path:
        raise SystemExit(f"Unexpected destination path: {path}")
    if path.exists() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.close()
            temp.chmod(0o644)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def overlay(name, out):
    files = prepare(name)
    out.mkdir(exist_ok=True)
    for path, data in files.items():
        write_changed(out / Path(path).name, data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check-overlays",
        action="store_true",
        help="Validate the pilot and CUDA patches before installing engine files",
    )
    options = parser.parse_args()
    files = prepare("engine")
    if options.check_overlays:
        for name in ("pilot", "tiles"):
            prepare(name, files)
    for header in ("budget.hpp", "copy.hpp"):
        files["common/spark-" + header] = (ROOT / header).read_bytes()
    for path, data in files.items():
        write_changed(ENGINE / path, data)


if __name__ == "__main__":
    main()
