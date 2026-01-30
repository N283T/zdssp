"""Tests for benchmark runner functions."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from scripts.run import (
    BenchmarkResult,
    TimingResult,
    find_mkdssp_binary,
    parse_timing_json,
    parse_timing_json_mkdssp,
    write_comparison_csv,
)


class TestParseTimingJson:
    """Tests for parse_timing_json function."""

    def test_parse_valid_json(self, tmp_path: Path) -> None:
        """Test parsing a valid JSON timing file."""
        timing_data = {
            "residues": 46,
            "parse_ms": 0.123,
            "dssp": {
                "chain_breaks_ms": 0.001,
                "hydrogen_ms": 0.002,
                "geometry_ms": 0.003,
                "near_pairs_ms": 0.004,
                "hbond_ms": 0.005,
                "beta_sheet_ms": 0.006,
                "helix_ms": 0.007,
                "pp_helix_ms": 0.008,
                "accessibility_ms": 0.009,
                "total_ms": 0.045,
            },
            "total_ms": 0.168,
        }
        json_file = tmp_path / "timing.json"
        json_file.write_text(json.dumps(timing_data))

        result = parse_timing_json(json_file)

        assert result is not None
        assert result.residues == 46
        assert result.parse_ms == pytest.approx(0.123)
        assert result.chain_breaks_ms == pytest.approx(0.001)
        assert result.hydrogen_ms == pytest.approx(0.002)
        assert result.geometry_ms == pytest.approx(0.003)
        assert result.near_pairs_ms == pytest.approx(0.004)
        assert result.hbond_ms == pytest.approx(0.005)
        assert result.beta_sheet_ms == pytest.approx(0.006)
        assert result.helix_ms == pytest.approx(0.007)
        assert result.pp_helix_ms == pytest.approx(0.008)
        assert result.accessibility_ms == pytest.approx(0.009)
        assert result.calc_total_ms == pytest.approx(0.045)

    def test_parse_minimal_json(self, tmp_path: Path) -> None:
        """Test parsing JSON without dssp breakdown."""
        timing_data = {"residues": 100, "parse_ms": 1.0, "total_ms": 2.0}
        json_file = tmp_path / "timing.json"
        json_file.write_text(json.dumps(timing_data))

        result = parse_timing_json(json_file)

        assert result is not None
        assert result.residues == 100
        assert result.parse_ms == pytest.approx(1.0)
        # dssp fields default to 0.0
        assert result.chain_breaks_ms == 0.0
        assert result.accessibility_ms == 0.0

    def test_parse_nonexistent_file(self, tmp_path: Path) -> None:
        """Test parsing nonexistent file returns None."""
        result = parse_timing_json(tmp_path / "nonexistent.json")
        assert result is None

    def test_parse_invalid_json(self, tmp_path: Path) -> None:
        """Test parsing invalid JSON returns None."""
        json_file = tmp_path / "invalid.json"
        json_file.write_text("not valid json")
        result = parse_timing_json(json_file)
        assert result is None


class TestParseTimingJsonMkdssp:
    """Tests for parse_timing_json_mkdssp function."""

    def test_parse_valid_json(self, tmp_path: Path) -> None:
        """Test parsing a valid mkdssp JSON timing file."""
        timing_data = {
            "residues": 100,
            "parse_ms": 1.234,
            "calc_total_ms": 5.678,
        }
        json_file = tmp_path / "timing.json"
        json_file.write_text(json.dumps(timing_data))

        result = parse_timing_json_mkdssp(json_file)

        assert result is not None
        assert result.residues == 100
        assert result.parse_ms == pytest.approx(1.234)
        assert result.calc_total_ms == pytest.approx(5.678)
        # mkdssp doesn't provide step breakdown
        assert result.chain_breaks_ms == 0.0
        assert result.accessibility_ms == 0.0

    def test_parse_partial_json(self, tmp_path: Path) -> None:
        """Test parsing JSON with missing fields uses defaults."""
        timing_data = {"residues": 50}  # Missing parse_ms and calc_total_ms
        json_file = tmp_path / "timing.json"
        json_file.write_text(json.dumps(timing_data))

        result = parse_timing_json_mkdssp(json_file)

        assert result is not None
        assert result.residues == 50
        assert result.parse_ms == 0.0  # Default
        assert result.calc_total_ms == 0.0  # Default

    def test_parse_nonexistent_file(self, tmp_path: Path) -> None:
        """Test parsing nonexistent file returns None."""
        result = parse_timing_json_mkdssp(tmp_path / "nonexistent.json")
        assert result is None

    def test_parse_invalid_json(self, tmp_path: Path) -> None:
        """Test parsing invalid JSON returns None."""
        json_file = tmp_path / "invalid.json"
        json_file.write_text("not valid json")
        result = parse_timing_json_mkdssp(json_file)
        assert result is None


class TestFindMkdsspBinary:
    """Tests for find_mkdssp_binary function."""

    def test_returns_none_when_not_found(self) -> None:
        # This should return None since dssp-bench isn't cloned
        result = find_mkdssp_binary()
        # Can't assert exact value since it depends on environment
        assert result is None or isinstance(result, Path)


class TestWriteComparisonCsv:
    """Tests for write_comparison_csv function."""

    def test_write_comparison(self) -> None:
        zig_results = [
            BenchmarkResult(
                file="test.json",
                residues=100,
                iterations=5,
                timings=[TimingResult(residues=100, calc_total_ms=1.0)],
            ),
        ]
        mkdssp_results = [
            BenchmarkResult(
                file="test.json",
                residues=100,
                iterations=5,
                timings=[TimingResult(residues=100, calc_total_ms=2.0)],
            ),
        ]

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            output_path = Path(f.name)

        try:
            write_comparison_csv(zig_results, mkdssp_results, output_path)

            content = output_path.read_text()
            assert "test.json" in content
            assert "1.000" in content  # zig_calc_ms
            assert "2.000" in content  # mkdssp_calc_ms
            assert "speedup" in content
        finally:
            output_path.unlink(missing_ok=True)

    def test_skip_missing_mkdssp_result(self) -> None:
        zig_results = [
            BenchmarkResult(
                file="test1.json",
                residues=100,
                iterations=5,
                timings=[TimingResult(residues=100, calc_total_ms=1.0)],
            ),
            BenchmarkResult(
                file="test2.json",
                residues=200,
                iterations=5,
                timings=[TimingResult(residues=200, calc_total_ms=2.0)],
            ),
        ]
        mkdssp_results = [
            BenchmarkResult(
                file="test1.json",
                residues=100,
                iterations=5,
                timings=[TimingResult(residues=100, calc_total_ms=2.0)],
            ),
            # test2.json is missing
        ]

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            output_path = Path(f.name)

        try:
            write_comparison_csv(zig_results, mkdssp_results, output_path)

            content = output_path.read_text()
            assert "test1.json" in content
            assert "test2.json" not in content  # Should be skipped
        finally:
            output_path.unlink(missing_ok=True)


class TestTimingResult:
    """Tests for TimingResult dataclass."""

    def test_total_ms_property(self) -> None:
        result = TimingResult(parse_ms=1.5, calc_total_ms=3.5)
        assert result.total_ms == pytest.approx(5.0)

    def test_default_values(self) -> None:
        result = TimingResult()
        assert result.residues == 0
        assert result.parse_ms == 0.0
        assert result.calc_total_ms == 0.0


class TestBenchmarkResult:
    """Tests for BenchmarkResult dataclass."""

    def test_mean_timing_empty(self) -> None:
        result = BenchmarkResult(file="test.json", residues=0, iterations=0)
        mean = result.mean_timing()
        assert mean.calc_total_ms == 0.0

    def test_mean_timing_single(self) -> None:
        result = BenchmarkResult(
            file="test.json",
            residues=100,
            iterations=1,
            timings=[TimingResult(calc_total_ms=5.0, accessibility_ms=2.0)],
        )
        mean = result.mean_timing()
        assert mean.calc_total_ms == pytest.approx(5.0)
        assert mean.accessibility_ms == pytest.approx(2.0)

    def test_mean_timing_multiple(self) -> None:
        result = BenchmarkResult(
            file="test.json",
            residues=100,
            iterations=3,
            timings=[
                TimingResult(calc_total_ms=4.0),
                TimingResult(calc_total_ms=5.0),
                TimingResult(calc_total_ms=6.0),
            ],
        )
        mean = result.mean_timing()
        assert mean.calc_total_ms == pytest.approx(5.0)

    def test_stdev_calc_total_single(self) -> None:
        result = BenchmarkResult(
            file="test.json",
            residues=100,
            iterations=1,
            timings=[TimingResult(calc_total_ms=5.0)],
        )
        assert result.stdev_calc_total() == 0.0

    def test_stdev_calc_total_multiple(self) -> None:
        result = BenchmarkResult(
            file="test.json",
            residues=100,
            iterations=3,
            timings=[
                TimingResult(calc_total_ms=4.0),
                TimingResult(calc_total_ms=5.0),
                TimingResult(calc_total_ms=6.0),
            ],
        )
        # stdev of [4, 5, 6] = 1.0
        assert result.stdev_calc_total() == pytest.approx(1.0)
