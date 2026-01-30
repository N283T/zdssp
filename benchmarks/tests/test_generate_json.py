"""Tests for generate_json.py functions."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from scripts.generate_json import (
    collect_input_files,
    residue_to_dict,
    structure_to_dict,
)


class TestCollectInputFiles:
    """Tests for collect_input_files function."""

    def test_collect_single_file(self, tmp_path: Path) -> None:
        """Test collecting a single file."""
        test_file = tmp_path / "test.cif"
        test_file.touch()

        files = collect_input_files([test_file])
        assert len(files) == 1
        assert files[0] == test_file

    def test_collect_multiple_files(self, tmp_path: Path) -> None:
        """Test collecting multiple files."""
        file1 = tmp_path / "test1.cif"
        file2 = tmp_path / "test2.pdb"
        file1.touch()
        file2.touch()

        files = collect_input_files([file1, file2])
        assert len(files) == 2
        assert file1 in files
        assert file2 in files

    def test_collect_from_directory_auto(self, tmp_path: Path) -> None:
        """Test collecting files from directory with auto format."""
        (tmp_path / "test1.cif").touch()
        (tmp_path / "test2.pdb").touch()
        (tmp_path / "test3.ent").touch()
        (tmp_path / "other.txt").touch()  # Should be ignored

        files = collect_input_files([tmp_path])
        assert len(files) == 3
        extensions = {f.suffix for f in files}
        assert extensions == {".cif", ".pdb", ".ent"}

    def test_collect_from_directory_pdb_only(self, tmp_path: Path) -> None:
        """Test collecting only PDB files from directory."""
        (tmp_path / "test1.cif").touch()
        (tmp_path / "test2.pdb").touch()
        (tmp_path / "test3.ent").touch()

        files = collect_input_files([tmp_path], fmt="pdb")
        assert len(files) == 2
        extensions = {f.suffix for f in files}
        assert extensions == {".pdb", ".ent"}

    def test_collect_from_directory_cif_with_cifwalk(self, tmp_path: Path) -> None:
        """Test collecting CIF files using CifWalk."""
        cif_file = tmp_path / "test.cif"
        cif_file.touch()
        (tmp_path / "test.pdb").touch()

        # Mock gemmi.CifWalk to return our test file
        with patch("scripts.generate_json.gemmi.CifWalk") as mock_cifwalk:
            mock_cifwalk.return_value = [str(cif_file)]
            files = collect_input_files([tmp_path], fmt="cif")

        mock_cifwalk.assert_called_once_with(str(tmp_path))
        assert len(files) == 1
        assert files[0] == cif_file

    def test_collect_nested_directory(self, tmp_path: Path) -> None:
        """Test collecting files from nested directories."""
        subdir = tmp_path / "subdir"
        subdir.mkdir()
        (tmp_path / "test1.cif").touch()
        (subdir / "test2.cif").touch()

        files = collect_input_files([tmp_path])
        assert len(files) == 2

    def test_collect_compressed_files(self, tmp_path: Path) -> None:
        """Test collecting compressed files."""
        (tmp_path / "test1.cif.gz").touch()
        (tmp_path / "test2.pdb.gz").touch()
        (tmp_path / "test3.ent.gz").touch()

        files = collect_input_files([tmp_path])
        assert len(files) == 3

    def test_collect_nonexistent_file_warning(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """Test warning for nonexistent files."""
        nonexistent = tmp_path / "nonexistent.cif"

        files = collect_input_files([nonexistent])
        assert len(files) == 0

        captured = capsys.readouterr()
        assert "does not exist" in captured.err

    def test_collect_removes_duplicates(self, tmp_path: Path) -> None:
        """Test that duplicate files are removed."""
        test_file = tmp_path / "test.cif"
        test_file.touch()

        files = collect_input_files([test_file, test_file])
        assert len(files) == 1

    def test_collect_returns_sorted(self, tmp_path: Path) -> None:
        """Test that files are returned sorted."""
        (tmp_path / "c.cif").touch()
        (tmp_path / "a.cif").touch()
        (tmp_path / "b.cif").touch()

        files = collect_input_files([tmp_path])
        names = [f.name for f in files]
        assert names == sorted(names)


class TestResidueToDictEdgeCases:
    """Edge case tests for residue_to_dict function."""

    def test_residue_missing_all_backbone_atoms(self) -> None:
        """Test residue with no backbone atoms returns None."""
        mock_residue = MagicMock()
        mock_residue.find_atom.return_value = None
        mock_residue.__iter__ = lambda self: iter([])

        result = residue_to_dict(mock_residue, "A")
        assert result is None

    def test_residue_with_partial_backbone(self) -> None:
        """Test residue with partial backbone atoms."""
        mock_residue = MagicMock()
        mock_residue.seqid.num = 1
        mock_residue.name = "ALA"

        # Only N and CA atoms present
        def find_atom(name: str, altloc: str) -> MagicMock | None:
            if name in ("N", "CA"):
                atom = MagicMock()
                atom.pos.x, atom.pos.y, atom.pos.z = 1.0, 2.0, 3.0
                return atom
            return None

        mock_residue.find_atom.side_effect = find_atom
        mock_residue.__iter__ = lambda self: iter([])

        result = residue_to_dict(mock_residue, "A")
        assert result is not None
        assert "N" in result["atoms"]
        assert "CA" in result["atoms"]
        assert "C" not in result["atoms"]
        assert "O" not in result["atoms"]


class TestStructureToDictEmpty:
    """Tests for structure_to_dict with empty structures."""

    def test_empty_structure(self) -> None:
        """Test empty structure returns empty residues list."""
        mock_structure = MagicMock()
        mock_structure.__bool__ = lambda self: False
        mock_structure.connections = []

        result = structure_to_dict(mock_structure)
        assert result == {"residues": []}
