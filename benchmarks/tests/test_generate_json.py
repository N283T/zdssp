"""Tests for generate_json.py functions."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts.generate_json import (
    collect_input_files,
    get_base_stem,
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
        file2 = tmp_path / "test2.cif"
        file1.touch()
        file2.touch()

        files = collect_input_files([file1, file2])
        assert len(files) == 2
        assert file1 in files
        assert file2 in files

    def test_collect_from_directory_uses_cifwalk(self, tmp_path: Path) -> None:
        """Test collecting CIF files from directory uses CifWalk."""
        cif_file = tmp_path / "test.cif"
        cif_file.touch()

        # Mock gemmi.CifWalk to return our test file
        with patch("scripts.generate_json.gemmi.CifWalk") as mock_cifwalk:
            mock_cifwalk.return_value = [str(cif_file)]
            files = collect_input_files([tmp_path])

        mock_cifwalk.assert_called_once_with(str(tmp_path))
        assert len(files) == 1
        assert files[0] == cif_file

    def test_collect_from_directory_cifwalk_handles_gz(self, tmp_path: Path) -> None:
        """Test CifWalk handles .cif.gz files."""
        cif_file = tmp_path / "test.cif.gz"
        cif_file.touch()

        with patch("scripts.generate_json.gemmi.CifWalk") as mock_cifwalk:
            mock_cifwalk.return_value = [str(cif_file)]
            files = collect_input_files([tmp_path])

        assert len(files) == 1
        assert files[0] == cif_file

    def test_collect_nonexistent_file_warning(self, tmp_path: Path) -> None:
        """Test warning for nonexistent files."""
        nonexistent = tmp_path / "nonexistent.cif"

        with patch("scripts.generate_json.console.print") as mock_print:
            files = collect_input_files([nonexistent])

        assert len(files) == 0
        mock_print.assert_called_once()
        call_args = str(mock_print.call_args)
        assert "does not exist" in call_args


class TestGetBaseStem:
    """Tests for get_base_stem function."""

    def test_simple_cif(self) -> None:
        """Test simple .cif file."""
        assert get_base_stem(Path("1crn.cif")) == "1crn"

    def test_compressed_cif(self) -> None:
        """Test compressed .cif.gz file."""
        assert get_base_stem(Path("1crn.cif.gz")) == "1crn"

    def test_json_file(self) -> None:
        """Test .json file (no double extension handling)."""
        assert get_base_stem(Path("1crn.json")) == "1crn"

    def test_other_extension(self) -> None:
        """Test non-cif extension is not stripped."""
        assert get_base_stem(Path("file.pdb")) == "file"
        assert get_base_stem(Path("file.pdb.gz")) == "file.pdb"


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
        assert result == {"residue_count": 0, "residues": []}
