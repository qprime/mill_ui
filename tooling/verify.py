"""Copy to tooling/verify.py in a consuming project. See INSTALLATION.md."""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "tooling"
STORE = ROOT / "build/tooling"
PIN = CONFIG / "pin.json"


def git(root: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


def digest(tree: Path) -> str:
    total = hashlib.sha256()
    for path in sorted(tree.rglob("*"), key=lambda p: p.relative_to(tree).as_posix()):
        if path.is_symlink():
            raise ValueError(f"unexpected link in profile: {path}")
        if path.is_file():
            total.update(path.relative_to(tree).as_posix().encode() + b"\0")
            total.update(hashlib.sha256(path.read_bytes()).digest())
    return total.hexdigest()


def install(source: Path) -> None:
    revision = git(source, "rev-parse", "HEAD")
    archive = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=zip",
            revision,
            "profiles/build",
            "docs",
            "examples/mill-ui",
            "examples/sentinel-sender",
            "examples/spatial-search",
            "LICENSE",
        ],
        cwd=source,
    )
    with tempfile.TemporaryDirectory(dir=STORE) as temp:
        tree = Path(temp) / "profile"
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            z.extractall(tree)
        pin = {"revision": revision, "sha256": digest(tree)}
        if PIN.exists() and json.loads(PIN.read_text()) != pin:
            raise ValueError("pin differs. Review the upgrade and remove tooling/pin.json explicitly")
        if not PIN.exists():
            PIN.write_text(json.dumps(pin, indent=2) + "\n")
        dest = STORE / revision
        if dest.exists():
            if digest(dest) != pin["sha256"]:
                raise ValueError(f"move modified installation aside: {dest}")
        else:
            tree.rename(dest)
    print(dest)


def source_revision() -> str:
    inputs = CONFIG / "inputs.json"
    if inputs.exists():
        files: dict[str, str] = json.loads(inputs.read_text())
        for name, expected in files.items():
            if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
                raise ValueError(f"archive input changed: {name}")
        return "sha256:" + next(iter(files.values()))
    if git(ROOT, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("finish the local commit before verifying a clean revision")
    return git(ROOT, "rev-parse", "HEAD")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install-from", type=Path, metavar="CHECKOUT")
    parser.add_argument("--target", default="default")
    args = parser.parse_args()
    os.chdir(ROOT)
    os.umask(0o077)
    STORE.mkdir(parents=True, exist_ok=True)
    if args.install_from:
        install(args.install_from)
        return 0
    pin = json.loads(PIN.read_text())
    if not re.fullmatch("[0-9a-f]{40}", pin["revision"]):
        raise ValueError("expected a full Git SHA")
    tree = STORE / pin["revision"]
    if not tree.is_dir() or tree.is_symlink() or digest(tree) != pin["sha256"]:
        raise ValueError("missing or changed profile. Restore the pinned installation")
    if not re.fullmatch("[a-z0-9_-]+", args.target):
        raise ValueError("invalid target")
    plan = CONFIG / (args.target + ".json")
    if not json.loads(plan.read_text(encoding="utf-8"))["checks"]:
        raise ValueError("expected checks")
    revision = source_revision()
    run = Path(tempfile.mkdtemp(prefix="run-", dir=STORE))
    print(run, flush=True)
    os.environ.update(
        TOOLING_PROFILES=str(tree),
        TOOLING_REVISION=pin["revision"],
        RUN=str(run),
        REVISION=revision,
        TARGET=args.target,
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
    )
    python = [sys.executable, "-B", "-X", "utf8"]
    collect = CONFIG / "collect.py"
    command = [*python, str(collect)] if collect.exists() else ["bash", "tooling/collect.sh"]
    with (run / "collection.log").open("xb") as log:
        code = subprocess.call(command, stdout=log, stderr=subprocess.STDOUT)
    if source_revision() != revision:
        raise ValueError("source changed during collection")
    status = subprocess.call(
        [
            *python,
            str(tree / "profiles/build/cpp-cmake/expectations.py"),
            str(plan),
            "--root",
            str(run),
            "--revision",
            revision,
        ]
    )
    if not (run / "iteration.json").is_file() or (code and not status):
        print(
            f"Collection or validation error. Inspect {run / 'collection.log'}",
            file=sys.stderr,
        )
        return 2
    pointer = run / "pointer"
    pointer.write_text(run.name + "\n")
    pointer.replace(STORE / (args.target + ".latest"))
    return status


if __name__ == "__main__":
    sys.exit(main())
