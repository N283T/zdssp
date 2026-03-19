#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""Validate zdssp output against mkdssp reference.

Runs both zdssp and mkdssp on testdata CIF files and compares
secondary structure assignments.

Usage:
    ./scripts/validate.py
    ./scripts/validate.py --verbose
    ./scripts/validate.py --testdata-dir testdata/cif
    ./scripts/validate.py --mkdssp /path/to/mkdssp
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

SCRIPT_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent

DEFAULT_TESTDATA = PROJECT_ROOT / "testdata" / "cif"
DEFAULT_ZDSSP = PROJECT_ROOT / "zig-out" / "bin" / "zdssp"
DEFAULT_MKDSSP = Path.home() / "ghq" / "github.com" / "PDB-REDO" / "dssp" / "build" / "mkdssp"
DEFAULT_CIFPP_DATA = DEFAULT_MKDSSP.parent / "_deps" / "cifpp-src" / "rsrc"


@dataclass(frozen=True)
class Residue:
    """A single residue's SS assignment."""

    chain: str
    seq_id: int
    aa: str
    ss: str


@dataclass
class FileDiff:
    """Comparison result for a single file."""

    filename: str
    residue_count: int
    diffs: list[tuple[Residue, Residue]] = field(default_factory=list)
    error: str | None = None

    @property
    def match_count(self) -> int:
        return self.residue_count - len(self.diffs)

    @property
    def is_perfect(self) -> bool:
        return len(self.diffs) == 0 and self.error is None


def parse_mkdssp_output(text: str) -> list[Residue]:
    """Parse DSSP legacy format output from mkdssp."""
    residues: list[Residue] = []
    found_header = False
    for line in text.splitlines():
        if line.strip().startswith("#  RESIDUE"):
            found_header = True
            continue
        if not found_header or len(line) < 30:
            continue
        # Skip chain break lines (marked with '!' at column 13)
        if len(line) > 13 and line[13] == "!":
            continue
        chain = line[11] if len(line) > 11 else "?"
        aa = line[13] if len(line) > 13 else "?"
        ss = line[16] if len(line) > 16 else " "
        try:
            seq_id = int(line[5:10].strip())
        except ValueError:
            continue
        residues.append(Residue(chain=chain, seq_id=seq_id, aa=aa, ss=ss))
    return residues


def parse_zdssp_output(text: str) -> list[Residue]:
    """Parse JSON output from zdssp."""
    data = json.loads(text)
    residues: list[Residue] = []
    for r in data.get("residues", []):
        residues.append(
            Residue(
                chain=r.get("chain_id", "?"),
                seq_id=r.get("seq_id", 0),
                aa=r.get("residue_type", "?"),
                ss=r.get("secondary_structure", " "),
            )
        )
    return residues


def run_mkdssp(mkdssp: Path, cif_file: Path, env: dict[str, str]) -> str | None:
    """Run mkdssp and return DSSP-format output, or None on error."""
    try:
        result = subprocess.run(
            [str(mkdssp), str(cif_file), "--output-format", "dssp"],
            capture_output=True,
            text=True,
            timeout=60,
            env=env,
        )
        if result.returncode != 0:
            return None
        return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None


def run_zdssp(zdssp: Path, cif_file: Path) -> str | None:
    """Run zdssp and return JSON output, or None on error."""
    try:
        result = subprocess.run(
            [str(zdssp), str(cif_file)],
            capture_output=True,
            text=True,
            timeout=60,
        )
        if result.returncode != 0:
            return None
        return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None


def compare_file(
    cif_file: Path, zdssp: Path, mkdssp: Path, env: dict[str, str]
) -> FileDiff:
    """Compare zdssp and mkdssp on a single CIF file."""
    filename = cif_file.name

    zdssp_out = run_zdssp(zdssp, cif_file)
    if zdssp_out is None:
        return FileDiff(filename=filename, residue_count=0, error="zdssp failed")

    mkdssp_out = run_mkdssp(mkdssp, cif_file, env)
    if mkdssp_out is None:
        return FileDiff(filename=filename, residue_count=0, error="mkdssp failed")

    z_residues = parse_zdssp_output(zdssp_out)
    m_residues = parse_mkdssp_output(mkdssp_out)

    if len(z_residues) != len(m_residues):
        return FileDiff(
            filename=filename,
            residue_count=len(z_residues),
            error=f"residue count mismatch: zdssp={len(z_residues)}, mkdssp={len(m_residues)}",
        )

    diffs: list[tuple[Residue, Residue]] = []
    for z, m in zip(z_residues, m_residues):
        if z.ss != m.ss:
            diffs.append((z, m))

    return FileDiff(filename=filename, residue_count=len(z_residues), diffs=diffs)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--testdata-dir",
        type=Path,
        default=DEFAULT_TESTDATA,
        help="directory containing CIF test files",
    )
    parser.add_argument("--zdssp", type=Path, default=DEFAULT_ZDSSP, help="path to zdssp binary")
    parser.add_argument(
        "--mkdssp",
        type=Path,
        default=Path(os.environ.get("MKDSSP", str(DEFAULT_MKDSSP))),
        help="path to mkdssp binary",
    )
    parser.add_argument("--verbose", "-v", action="store_true", help="show per-residue diffs")
    args = parser.parse_args()

    # Validate paths
    if not args.zdssp.exists():
        print(f"ERROR: zdssp not found at {args.zdssp}", file=sys.stderr)
        print("  Build with: zig build -Doptimize=ReleaseFast", file=sys.stderr)
        return 1

    if not args.mkdssp.exists():
        print(f"ERROR: mkdssp not found at {args.mkdssp}", file=sys.stderr)
        return 1

    if not args.testdata_dir.exists():
        print(f"ERROR: testdata dir not found at {args.testdata_dir}", file=sys.stderr)
        return 1

    # Set up environment for mkdssp (needs LIBCIFPP_DATA_DIR)
    cifpp_data = DEFAULT_CIFPP_DATA
    if "LIBCIFPP_DATA_DIR" in os.environ:
        cifpp_data = Path(os.environ["LIBCIFPP_DATA_DIR"])
    env = {**os.environ, "LIBCIFPP_DATA_DIR": str(cifpp_data)}

    cif_files = sorted(args.testdata_dir.glob("*.cif"))
    if not cif_files:
        print(f"ERROR: no CIF files found in {args.testdata_dir}", file=sys.stderr)
        return 1

    print(f"zdssp:  {args.zdssp}")
    print(f"mkdssp: {args.mkdssp}")
    print(f"files:  {len(cif_files)}")
    print()

    results: list[FileDiff] = []
    total_residues = 0
    total_matches = 0

    for cif_file in cif_files:
        result = compare_file(cif_file, args.zdssp, args.mkdssp, env)
        results.append(result)

        if result.error:
            status = f"ERROR: {result.error}"
        elif result.is_perfect:
            status = f"OK  ({result.residue_count} residues)"
        else:
            status = f"DIFF ({len(result.diffs)}/{result.residue_count} differ)"

        # Short filename for display
        short_name = result.filename.replace("AF-", "").replace("-F1-model_v6.cif", "")
        print(f"  {short_name:<20s} {status}")

        if args.verbose and result.diffs:
            for z, m in result.diffs:
                print(f"    {z.chain}:{z.seq_id} {z.aa}  zdssp='{z.ss}' mkdssp='{m.ss}'")

        total_residues += result.residue_count
        total_matches += result.match_count

    # Summary
    print()
    errors = [r for r in results if r.error]
    diffs = [r for r in results if not r.error and not r.is_perfect]
    perfect = [r for r in results if r.is_perfect]

    if total_residues > 0:
        rate = total_matches / total_residues * 100
        print(f"Total: {total_matches}/{total_residues} residues match ({rate:.4f}%)")
    print(f"Files: {len(perfect)} perfect, {len(diffs)} with diffs, {len(errors)} errors")

    total_diffs = sum(len(r.diffs) for r in diffs)
    if total_diffs > 0:
        print(f"Diffs: {total_diffs} residues across {len(diffs)} files")

    if errors:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
