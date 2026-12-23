#!/usr/bin/env python3
"""
Piers60 Studio V2 — Fail-Fast Kodi 22.0 RC2 (22.0rc2-Piers) Source Patcher
Target: Google TV Streamer (4K) — MT8696T (armeabi-v7a) + PowerVR Rogue GE9215
Applies verified unified patches (ASTC 6x6 + mipmaps, 300 MB byte-budgeted UI RAM pool,
async GLES 3.0 PBOs, 4-core cache, SQLite WAL, No-PVR) with strict fail-fast verification.
"""
import subprocess
import sys
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python3 apply-piers60-patches.py <kodi-src-dir>", file=sys.stderr)
        sys.exit(1)

    root = Path(sys.argv[1]).resolve()
    script_dir = Path(__file__).resolve().parent
    patch_dir = script_dir / "patches"
    if not patch_dir.is_dir():
        patch_dir = script_dir.parent / "patches"
    if not patch_dir.is_dir():
        print(f"ERROR: Could not locate patches directory next to {script_dir}", file=sys.stderr)
        sys.exit(1)

    patch_files = sorted(patch_dir.glob("*.patch"))
    if not patch_files:
        print(f"ERROR: No .patch files found in {patch_dir}", file=sys.stderr)
        sys.exit(1)

    applied = 0
    for patch_file in patch_files:
        content = patch_file.read_text(encoding="utf-8")
        if "diff --git " not in content:
            print(f"[SKIP] Disabled/empty patch: {patch_file.name}")
            continue
        print(f"[VERIFY] git apply --check {patch_file.name}")
        subprocess.run(["git", "apply", "--check", str(patch_file)], cwd=root, check=True)
        print(f"[APPLY]  git apply {patch_file.name}")
        subprocess.run(["git", "apply", str(patch_file)], cwd=root, check=True)
        applied += 1

    if applied == 0:
        print("ERROR: Zero patches applied — refusing to build stock Kodi!", file=sys.stderr)
        sys.exit(1)

    print("\n=== Verified Piers60 V2 git diff --stat ===")
    subprocess.run(["git", "diff", "--stat"], cwd=root, check=True)


if __name__ == "__main__":
    main()
