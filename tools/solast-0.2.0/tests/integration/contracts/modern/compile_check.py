#!/usr/bin/env python3
"""Compiles every fixture in this folder with the exact solc of its pragma and writes compile.log next to it.

The fixtures exist to show that SolAST's parser accepts post-0.8.0 syntax; this check makes sure each one is
valid Solidity for the compiler version that introduced the feature, so a SolAST result on it means something.
The binaries are the linux/amd64 builds that SmartBugs' own solc_select downloads (SmartBugs has no macOS
solc), so each one runs inside the SolAST image with the fixture and the binary mounted read-only.

Usage (needs Docker and SmartBugs' Python):
  SB=/path/to/smartbugs; PYTHONPATH="$SB" "$SB/.venv/bin/python" <this file> [download dir]
Default download dir: $TMPDIR/solc-select-modern (binaries are cached there between runs). Exit 1 if any
fixture does not compile.
"""
import hashlib
import os
import pathlib
import re
import subprocess
import sys

import solc_select.infrastructure.filesystem as fs
import solc_select.models.platforms as mp
import solc_select.models.versions as mv
import solc_select.services.solc_service as ss

HERE = pathlib.Path(__file__).resolve().parent
IMAGE = "smartbugs/solast:0.2.0"


def main():
    dl = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.environ.get("TMPDIR", "/tmp"), "solc-select-modern"))
    dl.mkdir(parents=True, exist_ok=True)
    fs.SOLC_SELECT_DIR = dl
    fs.ARTIFACTS_DIR = dl / "artifacts"
    service = ss.SolcService(mp.Platform("linux", "amd64"))
    installed = {str(v) for v in service.get_installed_versions()}

    lines, status = [], 0
    for f in sorted(HERE.glob("*.sol")):
        ver = re.search(r"pragma solidity (\d+\.\d+\.\d+);", f.read_text()).group(1)
        if ver not in installed:
            if not service.artifact_manager.install_versions([mv.SolcVersion(ver)], silent=True):
                lines.append(f"{f.name}: solc {ver} could not be downloaded")
                status = 1
                continue
            installed.add(ver)
        binary = fs.ARTIFACTS_DIR / f"solc-{ver}" / f"solc-{ver}"
        digest = hashlib.sha256(binary.read_bytes()).hexdigest()
        cmd = ["docker", "run", "--rm", "--platform", "linux/amd64", "--network", "none",
               "-v", f"{binary}:/solc:ro", "-v", f"{f}:/fixture/{f.name}:ro",
               "--entrypoint", "/solc", IMAGE, "--bin", f"/fixture/{f.name}"]
        r = subprocess.run(cmd, capture_output=True, text=True)
        ok = r.returncode == 0 and "Binary:" in r.stdout
        lines.append(f"{f.name}: solc {ver} (linux/amd64 sha256 {digest[:16]}) exit {r.returncode} -> {'ok' if ok else 'FAILED'}")
        if not ok:
            status = 1
            lines.extend("    " + l for l in (r.stdout + r.stderr).strip().splitlines()[:12])
    text = "\n".join(lines) + "\n"
    (HERE / "compile.log").write_text(text)
    print(text, end="")
    sys.exit(status)


if __name__ == "__main__":
    main()
