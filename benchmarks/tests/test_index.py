"""Tests for index.py functions."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

from scripts.index import count_residues


class TestCountResidues:
    """Tests for count_residues function."""

    def test_count_with_residue_count_field(self, tmp_path: Path) -> None:
        """Test using residue_count field when available."""
        data = {"residue_count": 100, "residues": [{"id": 1}]}  # Only 1 in array
        json_file = tmp_path / "test.json"
        json_file.write_text(json.dumps(data))

        result = count_residues(json_file)
        assert result == 100  # Uses field, not array length

    def test_count_without_residue_count_field(self, tmp_path: Path) -> None:
        """Test counting residues array when field is missing."""
        data = {"residues": [{"id": 1}, {"id": 2}, {"id": 3}]}
        json_file = tmp_path / "test.json"
        json_file.write_text(json.dumps(data))

        result = count_residues(json_file)
        assert result == 3

    def test_count_empty_residues(self, tmp_path: Path) -> None:
        """Test with empty residues array."""
        data = {"residues": []}
        json_file = tmp_path / "test.json"
        json_file.write_text(json.dumps(data))

        result = count_residues(json_file)
        assert result == 0

    def test_count_gzip_file(self, tmp_path: Path) -> None:
        """Test reading gzipped JSON file."""
        data = {"residue_count": 50, "residues": []}
        json_file = tmp_path / "test.json.gz"
        with gzip.open(json_file, "wt", encoding="utf-8") as f:
            json.dump(data, f)

        result = count_residues(json_file)
        assert result == 50

    def test_count_gzip_without_residue_count(self, tmp_path: Path) -> None:
        """Test gzipped file without residue_count field."""
        data = {"residues": [{"id": i} for i in range(25)]}
        json_file = tmp_path / "test.json.gz"
        with gzip.open(json_file, "wt", encoding="utf-8") as f:
            json.dump(data, f)

        result = count_residues(json_file)
        assert result == 25

    def test_count_nonexistent_file(self, tmp_path: Path) -> None:
        """Test with nonexistent file."""
        result = count_residues(tmp_path / "nonexistent.json")
        assert result is None

    def test_count_invalid_json(self, tmp_path: Path) -> None:
        """Test with invalid JSON."""
        json_file = tmp_path / "invalid.json"
        json_file.write_text("not valid json")

        result = count_residues(json_file)
        assert result is None

    def test_count_invalid_gzip(self, tmp_path: Path) -> None:
        """Test with invalid gzip file."""
        json_file = tmp_path / "invalid.json.gz"
        json_file.write_text("not a gzip file")

        result = count_residues(json_file)
        assert result is None

    def test_count_missing_residues_key(self, tmp_path: Path) -> None:
        """Test with JSON missing residues key."""
        data = {"other_field": "value"}
        json_file = tmp_path / "test.json"
        json_file.write_text(json.dumps(data))

        result = count_residues(json_file)
        assert result == 0  # Empty list default
