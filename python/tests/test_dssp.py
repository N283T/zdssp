"""Tests for dssp-zig Python bindings."""

from pathlib import Path

import pytest

from dssp_zig import (
    BatchResult,
    DsspResult,
    calculate,
    calculate_batch,
    calculate_from_file,
)
from dssp_zig.types import Angles, FileResult, HBond, Residue, Statistics

# Path to test data (relative to repo root)
TEST_DATA_DIR = Path(__file__).parent.parent.parent / "test_data"


class TestTypes:
    """Test type definitions."""

    def test_hbond_default(self) -> None:
        hb = HBond()
        assert hb.residue_index is None
        assert hb.energy == 0.0

    def test_hbond_with_values(self) -> None:
        hb = HBond(residue_index=5, energy=-2.5)
        assert hb.residue_index == 5
        assert hb.energy == -2.5

    def test_angles_default(self) -> None:
        angles = Angles()
        assert angles.phi is None
        assert angles.psi is None

    def test_statistics_from_dict(self) -> None:
        data = {
            "total_residues": 100,
            "complete_residues": 95,
            "chain_breaks": 2,
            "hbond_count": 50,
            "ss_bond_count": 3,
        }
        stats = Statistics.from_dict(data)
        assert stats.total_residues == 100
        assert stats.complete_residues == 95
        assert stats.chain_breaks == 2
        assert stats.hbond_count == 50
        assert stats.ss_bond_count == 3

    def test_residue_from_dict(self) -> None:
        data = {
            "chain_id": "A",
            "seq_id": 1,
            "compound_id": "ALA",
            "residue_type": "A",
            "secondary_structure": "H",
            "accessibility": 50.5,
            "angles": {"phi": -60.0, "psi": -45.0},
        }
        res = Residue.from_dict(data)
        assert res.chain_id == "A"
        assert res.seq_id == 1
        assert res.compound_id == "ALA"
        assert res.residue_type == "A"
        assert res.secondary_structure == "H"
        assert res.accessibility == 50.5
        assert res.angles.phi == -60.0
        assert res.angles.psi == -45.0


class TestDsspResult:
    """Test DsspResult parsing."""

    def test_from_dict(self) -> None:
        data = {
            "statistics": {
                "total_residues": 2,
                "complete_residues": 2,
                "chain_breaks": 0,
                "hbond_count": 1,
                "ss_bond_count": 0,
            },
            "residues": [
                {
                    "chain_id": "A",
                    "seq_id": 1,
                    "compound_id": "ALA",
                    "residue_type": "A",
                    "secondary_structure": " ",
                    "accessibility": 100.0,
                    "angles": {},
                },
                {
                    "chain_id": "A",
                    "seq_id": 2,
                    "compound_id": "GLY",
                    "residue_type": "G",
                    "secondary_structure": "H",
                    "accessibility": 50.0,
                    "angles": {"phi": -60.0},
                },
            ],
        }
        result = DsspResult.from_dict(data)
        assert result.statistics.total_residues == 2
        assert len(result.residues) == 2
        assert result.get_sequence() == "AG"
        assert result.get_secondary_structure() == " H"

    def test_get_accessibility(self) -> None:
        data = {
            "statistics": {
                "total_residues": 2,
                "complete_residues": 2,
                "chain_breaks": 0,
                "hbond_count": 0,
                "ss_bond_count": 0,
            },
            "residues": [
                {
                    "chain_id": "A",
                    "seq_id": 1,
                    "compound_id": "ALA",
                    "residue_type": "A",
                    "secondary_structure": " ",
                    "accessibility": 100.0,
                    "angles": {},
                },
                {
                    "chain_id": "A",
                    "seq_id": 2,
                    "compound_id": "GLY",
                    "residue_type": "G",
                    "secondary_structure": " ",
                    "accessibility": 50.0,
                    "angles": {},
                },
            ],
        }
        result = DsspResult.from_dict(data)
        assert result.get_accessibility() == [100.0, 50.0]


@pytest.mark.skipif(
    not (TEST_DATA_DIR / "1crn.cif").exists(),
    reason="Test data not available",
)
class TestCalculateFromFile:
    """Test calculate_from_file function with real structures."""

    def test_1crn_cif(self) -> None:
        """Test with crambin (1CRN) mmCIF file."""
        result = calculate_from_file(TEST_DATA_DIR / "1crn.cif")

        # Crambin has 46 residues
        assert result.statistics.total_residues == 46
        assert result.statistics.complete_residues == 46

        # Check sequence starts with THR
        assert result.residues[0].compound_id == "THR"
        assert result.residues[0].residue_type == "T"

        # Crambin has 3 disulfide bonds
        assert result.statistics.ss_bond_count == 3

    def test_1crn_with_options(self) -> None:
        """Test with various options."""
        result = calculate_from_file(
            TEST_DATA_DIR / "1crn.cif",
            model=1,
            n_threads=1,
        )
        assert result.statistics.total_residues == 46

    def test_no_accessibility(self) -> None:
        """Test with accessibility disabled."""
        result = calculate_from_file(
            TEST_DATA_DIR / "1crn.cif",
            no_accessibility=True,
        )
        # All accessibility values should be 0
        assert all(r.accessibility == 0.0 for r in result.residues)


@pytest.mark.skipif(
    not (TEST_DATA_DIR / "1crn.cif").exists(),
    reason="Test data not available",
)
class TestCalculate:
    """Test calculate function with structure data."""

    def test_from_string(self) -> None:
        """Test with structure data as string."""
        with open(TEST_DATA_DIR / "1crn.cif") as f:
            data = f.read()

        result = calculate(data, format="cif")
        assert result.statistics.total_residues == 46

    def test_from_bytes(self) -> None:
        """Test with structure data as bytes."""
        with open(TEST_DATA_DIR / "1crn.cif", "rb") as f:
            data = f.read()

        result = calculate(data, format="mmcif")
        assert result.statistics.total_residues == 46

    def test_from_file_object(self) -> None:
        """Test with file-like object."""
        with open(TEST_DATA_DIR / "1crn.cif", "rb") as f:
            result = calculate(f, format="cif")
        assert result.statistics.total_residues == 46

    def test_invalid_format(self) -> None:
        """Test with invalid format."""
        with pytest.raises(ValueError, match="Unsupported format"):
            calculate("data", format="xyz")


class TestExecutableNotFound:
    """Test error handling when executable is not found."""

    def test_executable_not_found(self) -> None:
        """Test error when explicit executable path is not found."""
        # When explicit path is given, subprocess raises FileNotFoundError directly
        with pytest.raises(FileNotFoundError):
            calculate_from_file(
                TEST_DATA_DIR / "1crn.cif",
                executable="/nonexistent/path/dssp_zig",
            )

    def test_input_file_not_found(self) -> None:
        """Test error when input file is not found."""
        with pytest.raises(FileNotFoundError, match="Input file not found"):
            calculate_from_file("/nonexistent/file.pdb")


class TestBatchTypes:
    """Test batch result types."""

    def test_file_result_ok(self) -> None:
        fr = FileResult(
            filename="test.cif", n_residues=100, dssp_time_ms=50.0, status="ok"
        )
        assert fr.filename == "test.cif"
        assert fr.n_residues == 100
        assert fr.status == "ok"
        assert fr.error_msg is None

    def test_file_result_error(self) -> None:
        fr = FileResult(
            filename="bad.cif",
            n_residues=0,
            dssp_time_ms=0.0,
            status="err",
            error_msg="parse failed",
        )
        assert fr.status == "err"
        assert fr.error_msg == "parse failed"

    def test_batch_result_throughput(self) -> None:
        br = BatchResult(
            total_files=10,
            successful=8,
            failed=2,
            total_dssp_time_ms=800.0,
            total_time_ms=1000.0,  # 1 second
            file_results=(),
            results={},
        )
        assert br.throughput == 8.0  # 8 files per second


@pytest.mark.skipif(
    not TEST_DATA_DIR.exists(),
    reason="Test data directory not available",
)
class TestCalculateBatch:
    """Test calculate_batch function."""

    def test_batch_cif_files(self) -> None:
        """Test batch processing of mmCIF files."""
        result = calculate_batch(TEST_DATA_DIR, input_format="cif", quiet=True)

        # Should have processed some files
        assert result.total_files > 0
        assert result.successful > 0
        assert result.total_time_ms > 0

        # Check results dict
        for _name, dssp_result in result.results.items():
            assert isinstance(dssp_result, DsspResult)
            assert dssp_result.statistics.total_residues > 0

    def test_batch_with_output_dir(self, tmp_path: Path) -> None:
        """Test batch processing with output directory."""
        output_dir = tmp_path / "output"

        result = calculate_batch(
            TEST_DATA_DIR,
            output_dir=output_dir,
            input_format="cif",
            quiet=True,
        )

        assert result.successful > 0

        # Check output files exist
        output_files = list(output_dir.glob("*.dssp.json"))
        assert len(output_files) == result.successful

    def test_batch_no_accessibility(self) -> None:
        """Test batch processing with accessibility disabled."""
        result = calculate_batch(
            TEST_DATA_DIR,
            input_format="cif",
            no_accessibility=True,
            quiet=True,
        )

        # All results should have zero accessibility
        for dssp_result in result.results.values():
            assert all(r.accessibility == 0.0 for r in dssp_result.residues)

    def test_batch_nonexistent_dir(self) -> None:
        """Test error when input directory doesn't exist."""
        with pytest.raises(FileNotFoundError, match="Input directory not found"):
            calculate_batch("/nonexistent/directory")

    def test_batch_recursive(self, tmp_path: Path) -> None:
        """Test recursive batch processing with subdirectories."""
        # Create directory structure with nested subdirs
        input_dir = tmp_path / "input"
        subdir1 = input_dir / "subdir1"
        subdir2 = input_dir / "subdir2"
        subdir1.mkdir(parents=True)
        subdir2.mkdir(parents=True)
        output_dir = tmp_path / "output"

        # Copy test file to different locations
        import shutil

        src_file = TEST_DATA_DIR / "1CRN.cif"
        if not src_file.exists():
            pytest.skip("Test data not available")

        shutil.copy(src_file, input_dir / "root.cif")
        shutil.copy(src_file, subdir1 / "nested1.cif")
        shutil.copy(src_file, subdir2 / "nested2.cif")

        # Non-recursive should only find root file
        result_flat = calculate_batch(
            input_dir, output_dir=output_dir, input_format="cif", quiet=True
        )
        assert result_flat.successful == 1
        assert "root" in result_flat.results

        # Clean output dir
        shutil.rmtree(output_dir)

        # Recursive should find all files
        result_recursive = calculate_batch(
            input_dir,
            output_dir=output_dir,
            input_format="cif",
            recursive=True,
            quiet=True,
        )
        assert result_recursive.successful == 3

        # Check that subdirectory structure is preserved in keys
        keys = set(result_recursive.results.keys())
        assert "root" in keys
        assert "subdir1/nested1" in keys or "subdir1\\nested1" in keys
        assert "subdir2/nested2" in keys or "subdir2\\nested2" in keys

        # Check output directory structure
        assert (output_dir / "root.dssp.json").exists()
        assert (output_dir / "subdir1" / "nested1.dssp.json").exists()
        assert (output_dir / "subdir2" / "nested2.dssp.json").exists()


@pytest.mark.skipif(
    not (TEST_DATA_DIR / "1CRN.cif").exists(),
    reason="Test data not available",
)
class TestReferenceComparison:
    """Test DSSP output against known reference values."""

    def test_1crn_secondary_structure(self) -> None:
        """Test 1CRN secondary structure matches reference DSSP."""
        result = calculate_from_file(TEST_DATA_DIR / "1CRN.cif")

        # Expected secondary structure from reference DSSP
        # (Space = coil, E = strand, S = bend, H = helix, T = turn, G = 3-10 helix)
        # 46 residues total, last 2 are coil (spaces)
        expected_ss = " EE SSHHHHHHHHHHHTTT  HHHHHHHHS EE SSS   GGG  "

        actual_ss = result.get_secondary_structure()
        assert actual_ss == expected_ss, (
            f"Expected: {expected_ss!r}\nActual: {actual_ss!r}"
        )

    def test_1crn_residue_count(self) -> None:
        """Test 1CRN has correct number of residues."""
        result = calculate_from_file(TEST_DATA_DIR / "1CRN.cif")
        assert result.statistics.total_residues == 46

    def test_1crn_disulfide_bonds(self) -> None:
        """Test 1CRN has correct number of disulfide bonds."""
        result = calculate_from_file(TEST_DATA_DIR / "1CRN.cif")
        # Crambin has 3 disulfide bonds (Cys3-Cys40, Cys4-Cys32, Cys16-Cys26)
        assert result.statistics.ss_bond_count == 3

    def test_1crn_sequence(self) -> None:
        """Test 1CRN sequence."""
        result = calculate_from_file(TEST_DATA_DIR / "1CRN.cif")
        sequence = result.get_sequence()
        # Crambin sequence starts with TTCCPSIVARSNFNVCRLPGT...
        assert sequence.startswith("TTC")
        assert len(sequence) == 46
