"""Tests for sample.py functions."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.sample import (
    BINS,
    RARE_BINS,
    categorize_by_bin,
    load_index,
    stratified_sample,
)


class TestLoadIndex:
    """Tests for load_index function."""

    def test_load_valid_index(self, tmp_path: Path) -> None:
        """Test loading a valid index file."""
        index_data = {
            "version": 1,
            "entries": {"1abc": 100, "2def": 500, "3ghi": 1000},
        }
        index_file = tmp_path / "index.json"
        index_file.write_text(json.dumps(index_data))

        result = load_index(index_file)
        assert result == {"1abc": 100, "2def": 500, "3ghi": 1000}

    def test_load_empty_entries(self, tmp_path: Path) -> None:
        """Test loading index with empty entries."""
        index_data = {"version": 1, "entries": {}}
        index_file = tmp_path / "index.json"
        index_file.write_text(json.dumps(index_data))

        result = load_index(index_file)
        assert result == {}

    def test_load_missing_entries_key(self, tmp_path: Path) -> None:
        """Test loading index without entries key."""
        index_data = {"version": 1}
        index_file = tmp_path / "index.json"
        index_file.write_text(json.dumps(index_data))

        result = load_index(index_file)
        assert result == {}


class TestCategorizeByBin:
    """Tests for categorize_by_bin function."""

    def test_categorize_empty_entries(self) -> None:
        """Test with empty entries."""
        result = categorize_by_bin({})
        for name, _, _ in BINS:
            assert result[name] == []

    def test_categorize_single_entry_each_bin(self) -> None:
        """Test with one entry in each bin."""
        entries = {
            "small": 50,  # 0-100
            "typical": 300,  # 100-500
            "medium": 750,  # 500-1k
            "large": 2000,  # 1k-5k
            "xlarge": 7000,  # 5k-10k
            "huge": 15000,  # 10k+
        }
        result = categorize_by_bin(entries)

        assert "small" in result["0-100"]
        assert "typical" in result["100-500"]
        assert "medium" in result["500-1k"]
        assert "large" in result["1k-5k"]
        assert "xlarge" in result["5k-10k"]
        assert "huge" in result["10k+"]

    def test_categorize_boundary_values(self) -> None:
        """Test boundary values are assigned correctly."""
        entries = {
            "at_100": 100,  # Should be in 100-500
            "at_500": 500,  # Should be in 500-1k
            "at_1000": 1000,  # Should be in 1k-5k
            "at_5000": 5000,  # Should be in 5k-10k
            "at_10000": 10000,  # Should be in 10k+
        }
        result = categorize_by_bin(entries)

        assert "at_100" in result["100-500"]
        assert "at_500" in result["500-1k"]
        assert "at_1000" in result["1k-5k"]
        assert "at_5000" in result["5k-10k"]
        assert "at_10000" in result["10k+"]

    def test_categorize_zero_residues(self) -> None:
        """Test entry with 0 residues."""
        entries = {"empty": 0}
        result = categorize_by_bin(entries)
        assert "empty" in result["0-100"]


class TestStratifiedSample:
    """Tests for stratified_sample function."""

    def test_sample_takes_all_rare(self) -> None:
        """Test that all rare bin entries are taken."""
        entries = {
            "rare1": 6000,  # 5k-10k (rare)
            "rare2": 12000,  # 10k+ (rare)
            "normal": 200,  # 100-500
        }
        samples, dist = stratified_sample(entries, target=100, seed=42)

        # Both rare entries should be included
        assert "rare1" in samples
        assert "rare2" in samples

    def test_sample_proportional_allocation(self) -> None:
        """Test proportional allocation for non-rare bins."""
        # Create entries with known distribution
        entries = {}
        # 50 entries in 100-500
        for i in range(50):
            entries[f"a{i}"] = 200
        # 50 entries in 500-1k
        for i in range(50):
            entries[f"b{i}"] = 700

        samples, dist = stratified_sample(entries, target=20, seed=42)

        # Should have roughly equal samples from each bin
        assert dist["100-500"]["sampled"] == 10  # round(20 * 0.5)
        assert dist["500-1k"]["sampled"] == 10  # round(20 * 0.5)

    def test_sample_reproducible_with_seed(self) -> None:
        """Test that same seed produces same results."""
        entries = {f"entry{i}": i * 10 + 50 for i in range(100)}

        samples1, _ = stratified_sample(entries, target=20, seed=42)
        samples2, _ = stratified_sample(entries, target=20, seed=42)

        assert samples1 == samples2

    def test_sample_different_seeds_different_results(self) -> None:
        """Test that different seeds produce different results."""
        entries = {f"entry{i}": i * 10 + 50 for i in range(100)}

        samples1, _ = stratified_sample(entries, target=20, seed=42)
        samples2, _ = stratified_sample(entries, target=20, seed=123)

        assert samples1 != samples2

    def test_sample_target_exceeds_available(self) -> None:
        """Test when target exceeds bin availability."""
        entries = {"a": 200, "b": 300}  # Only 2 entries
        samples, dist = stratified_sample(entries, target=10, seed=42)

        # Should only get the 2 available entries
        assert len(samples) == 2

    def test_sample_empty_rare_bins(self) -> None:
        """Test with no entries in rare bins."""
        entries = {f"entry{i}": 200 for i in range(50)}  # All in 100-500
        samples, dist = stratified_sample(entries, target=10, seed=42)

        assert dist["5k-10k"]["sampled"] == 0
        assert dist["10k+"]["sampled"] == 0
        assert len(samples) == 10

    def test_sample_distribution_tracking(self) -> None:
        """Test that distribution is correctly tracked."""
        entries = {
            "small1": 50,
            "small2": 75,
            "medium1": 600,
        }
        _, dist = stratified_sample(entries, target=10, seed=42)

        assert dist["0-100"]["total"] == 2
        assert dist["500-1k"]["total"] == 1
        assert all(d["total"] >= d["sampled"] for d in dist.values())


class TestBinsConfiguration:
    """Tests for BINS and RARE_BINS configuration."""

    def test_bins_cover_all_ranges(self) -> None:
        """Test that bins cover from 0 to infinity."""
        assert BINS[0][1] == 0  # First bin starts at 0
        assert BINS[-1][2] == float("inf")  # Last bin goes to infinity

    def test_bins_are_contiguous(self) -> None:
        """Test that bins are contiguous (no gaps)."""
        for i in range(len(BINS) - 1):
            current_high = BINS[i][2]
            next_low = BINS[i + 1][1]
            assert current_high == next_low, f"Gap between {BINS[i]} and {BINS[i + 1]}"

    def test_rare_bins_exist(self) -> None:
        """Test that rare bins are defined in BINS."""
        bin_names = {name for name, _, _ in BINS}
        assert RARE_BINS.issubset(bin_names)
