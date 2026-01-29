"""CLI wrapper for dssp-zig."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import BinaryIO, Literal

from .types import BatchResult, DsspResult, FileResult


def _find_executable() -> str:
    """Find the dssp_zig executable."""
    # Check if in PATH
    exe = shutil.which("dssp_zig")
    if exe:
        return exe

    # Check common locations relative to this package
    package_dir = Path(__file__).parent
    candidates = [
        package_dir / "bin" / "dssp_zig",  # Bundled binary
        package_dir.parent.parent / "zig-out" / "bin" / "dssp_zig",  # Dev build
    ]

    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return str(candidate)

    raise FileNotFoundError(
        "dssp_zig executable not found. "
        "Please ensure it is installed and in your PATH, "
        "or build it with 'zig build' in the dssp-zig directory."
    )


def calculate_from_file(
    path: str | Path,
    *,
    model: int | None = None,
    no_accessibility: bool = False,
    pp_stretch: int | None = None,
    n_threads: int | None = None,
    executable: str | None = None,
) -> DsspResult:
    """
    Calculate DSSP for a structure file.

    Args:
        path: Path to PDB or mmCIF file.
        model: Model number to process (default: 1).
        no_accessibility: Skip accessibility calculation.
        pp_stretch: PP-II helix stretch length (2 or 3, default: 3).
        n_threads: Number of threads (0=auto, 1=single, default: 0).
        executable: Path to dssp_zig executable (auto-detected if None).

    Returns:
        DsspResult with secondary structure assignments.

    Raises:
        FileNotFoundError: If input file or executable not found.
        RuntimeError: If DSSP calculation fails.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    exe = executable or _find_executable()

    cmd = [exe, str(path), "--format", "json"]

    if model is not None:
        cmd.extend(["--model", str(model)])
    if no_accessibility:
        cmd.append("--no-accessibility")
    if pp_stretch is not None:
        cmd.extend(["--pp-stretch", str(pp_stretch)])
    if n_threads is not None:
        cmd.extend(["--n-threads", str(n_threads)])

    result = subprocess.run(cmd, capture_output=True, text=True, check=False)

    if result.returncode != 0:
        raise RuntimeError(f"DSSP calculation failed: {result.stderr}")

    data = json.loads(result.stdout)
    return DsspResult.from_dict(data)


def calculate(
    structure: str | bytes | BinaryIO,
    format: str = "pdb",  # noqa: A002
    *,
    model: int | None = None,
    no_accessibility: bool = False,
    pp_stretch: int | None = None,
    n_threads: int | None = None,
    executable: str | None = None,
) -> DsspResult:
    """
    Calculate DSSP for structure data.

    Args:
        structure: Structure data as string, bytes, or file-like object.
        format: Input format ('pdb', 'cif', or 'mmcif').
        model: Model number to process (default: 1).
        no_accessibility: Skip accessibility calculation.
        pp_stretch: PP-II helix stretch length (2 or 3, default: 3).
        n_threads: Number of threads (0=auto, 1=single, default: 0).
        executable: Path to dssp_zig executable (auto-detected if None).

    Returns:
        DsspResult with secondary structure assignments.

    Raises:
        ValueError: If format is invalid.
        RuntimeError: If DSSP calculation fails.
    """
    # Normalize format
    format_lower = format.lower()
    if format_lower in ("cif", "mmcif"):
        suffix = ".cif"
    elif format_lower == "pdb":
        suffix = ".pdb"
    else:
        raise ValueError(f"Unsupported format: {format}. Use 'pdb', 'cif', or 'mmcif'.")

    # Get structure data
    if isinstance(structure, str):
        data = structure.encode("utf-8")
    elif isinstance(structure, bytes):
        data = structure
    else:
        data = structure.read()
        if isinstance(data, str):
            data = data.encode("utf-8")

    # Write to temp file and calculate
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
        tmp.write(data)
        tmp.flush()

        return calculate_from_file(
            tmp.name,
            model=model,
            no_accessibility=no_accessibility,
            pp_stretch=pp_stretch,
            n_threads=n_threads,
            executable=executable,
        )


def calculate_batch(
    input_dir: str | Path,
    output_dir: str | Path | None = None,
    *,
    input_format: Literal["auto", "pdb", "cif", "mmcif"] = "auto",
    model: int | None = None,
    no_accessibility: bool = False,
    pp_stretch: int | None = None,
    n_threads: int | None = None,
    parallelism: Literal["file", "residue"] = "file",
    recursive: bool = False,
    quiet: bool = False,
    executable: str | None = None,
) -> BatchResult:
    """
    Calculate DSSP for all structure files in a directory.

    Args:
        input_dir: Directory containing structure files.
        output_dir: Directory for output files (optional).
        input_format: Input format filter ('auto', 'pdb', 'cif', or 'mmcif').
        model: Model number to process (default: 1).
        no_accessibility: Skip accessibility calculation.
        pp_stretch: PP-II helix stretch length (2 or 3, default: 3).
        n_threads: Number of threads (0=auto, 1=single, default: 0).
        parallelism: Parallelism strategy ('file' or 'residue').
        recursive: Recursively scan subdirectories.
        quiet: Suppress progress output.
        executable: Path to dssp_zig executable (auto-detected if None).

    Returns:
        BatchResult with results for all files.

    Raises:
        FileNotFoundError: If input directory or executable not found.
        RuntimeError: If batch processing fails completely.
    """
    input_dir = Path(input_dir)
    if not input_dir.is_dir():
        raise FileNotFoundError(f"Input directory not found: {input_dir}")

    exe = executable or _find_executable()

    # Use temp dir for output if not specified but we want results
    use_temp_output = output_dir is None
    if use_temp_output:
        temp_output = tempfile.mkdtemp(prefix="dssp_batch_")
        actual_output_dir = temp_output
    else:
        actual_output_dir = str(output_dir)
        temp_output = None

    cmd = [
        exe,
        str(input_dir),
        "--format",
        "json",
        "--output-dir",
        actual_output_dir,
    ]

    if input_format != "auto":
        cmd.extend(["--input-format", input_format])
    if model is not None:
        cmd.extend(["--model", str(model)])
    if no_accessibility:
        cmd.append("--no-accessibility")
    if pp_stretch is not None:
        cmd.extend(["--pp-stretch", str(pp_stretch)])
    if n_threads is not None:
        cmd.extend(["--n-threads", str(n_threads)])
    if parallelism != "file":
        cmd.extend(["--parallelism", parallelism])
    if recursive:
        cmd.append("--recursive")
    if quiet:
        cmd.append("--quiet")

    start_time = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    total_time_ms = (time.perf_counter() - start_time) * 1000

    # Capture stderr for debugging (partial success is possible so we don't raise)
    stderr_output = proc.stderr.strip() if proc.stderr else None

    # Parse results from output files
    file_results: list[FileResult] = []
    results: dict[str, DsspResult] = {}

    output_path = Path(actual_output_dir)
    if output_path.exists():
        # Use recursive glob to handle nested directories from recursive mode
        for json_file in sorted(output_path.glob("**/*.dssp.json")):
            # Preserve relative path for uniqueness (handles recursive mode subdirs)
            relative_path = json_file.relative_to(output_path)
            # Remove .dssp.json extension to get original base name
            orig_key = str(relative_path).replace(".dssp.json", "")
            try:
                with open(json_file) as f:
                    data = json.load(f)
                dssp_result = DsspResult.from_dict(data)
                results[orig_key] = dssp_result
                file_results.append(
                    FileResult(
                        filename=orig_key,
                        n_residues=dssp_result.statistics.total_residues,
                        dssp_time_ms=0.0,  # Not tracked per-file in Python wrapper
                        status="ok",
                    )
                )
            except (json.JSONDecodeError, KeyError) as e:
                file_results.append(
                    FileResult(
                        filename=orig_key,
                        n_residues=0,
                        dssp_time_ms=0.0,
                        status="err",
                        error_msg=str(e),
                    )
                )

    # Clean up temp directory if we created one
    if temp_output is not None:
        import shutil as sh

        sh.rmtree(temp_output, ignore_errors=True)

    successful = sum(1 for r in file_results if r.status == "ok")
    failed = len(file_results) - successful

    return BatchResult(
        total_files=len(file_results),
        successful=successful,
        failed=failed,
        total_dssp_time_ms=0.0,  # Not easily accessible from Python wrapper
        total_time_ms=total_time_ms,
        file_results=tuple(file_results),
        results=results,
        stderr=stderr_output,
    )
