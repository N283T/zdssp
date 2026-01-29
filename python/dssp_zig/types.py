"""Type definitions for DSSP results."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class HBond:
    """Hydrogen bond information."""

    residue_index: int | None = None
    energy: float = 0.0


@dataclass(frozen=True)
class Angles:
    """Backbone dihedral angles."""

    phi: float | None = None
    psi: float | None = None
    omega: float | None = None
    kappa: float | None = None
    alpha: float | None = None
    tco: float | None = None


@dataclass(frozen=True)
class BetaPartner:
    """Beta sheet partner information."""

    residue_index: int | None = None
    ladder: int = 0
    parallel: bool = False


@dataclass(frozen=True)
class Residue:
    """DSSP result for a single residue."""

    chain_id: str
    seq_id: int
    compound_id: str
    residue_type: str
    secondary_structure: str
    accessibility: float
    angles: Angles
    hbond_donor: tuple[HBond, HBond] = field(default_factory=lambda: (HBond(), HBond()))
    hbond_acceptor: tuple[HBond, HBond] = field(
        default_factory=lambda: (HBond(), HBond())
    )
    beta_partner: tuple[BetaPartner, BetaPartner] = field(
        default_factory=lambda: (BetaPartner(), BetaPartner())
    )
    sheet: int = 0
    ss_bridge_nr: int = 0

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Residue:
        """Create Residue from JSON dict."""
        angles_data = data.get("angles", {})
        angles = Angles(
            phi=angles_data.get("phi"),
            psi=angles_data.get("psi"),
            omega=angles_data.get("omega"),
            kappa=angles_data.get("kappa"),
            alpha=angles_data.get("alpha"),
            tco=angles_data.get("tco"),
        )

        def parse_hbond(hb: dict[str, Any] | None) -> HBond:
            if hb is None:
                return HBond()
            return HBond(
                residue_index=hb.get("residue_index"),
                energy=hb.get("energy", 0.0),
            )

        def parse_beta_partner(bp: dict[str, Any] | None) -> BetaPartner:
            if bp is None:
                return BetaPartner()
            return BetaPartner(
                residue_index=bp.get("residue_index"),
                ladder=bp.get("ladder", 0),
                parallel=bp.get("parallel", False),
            )

        hbond_donor_data = data.get("hbond_donor", [{}, {}])
        hbond_acceptor_data = data.get("hbond_acceptor", [{}, {}])
        beta_partner_data = data.get("beta_partner", [{}, {}])

        return cls(
            chain_id=data["chain_id"],
            seq_id=data["seq_id"],
            compound_id=data["compound_id"],
            residue_type=data["residue_type"],
            secondary_structure=data["secondary_structure"],
            accessibility=data.get("accessibility", 0.0),
            angles=angles,
            hbond_donor=(
                parse_hbond(hbond_donor_data[0] if len(hbond_donor_data) > 0 else None),
                parse_hbond(hbond_donor_data[1] if len(hbond_donor_data) > 1 else None),
            ),
            hbond_acceptor=(
                parse_hbond(
                    hbond_acceptor_data[0] if len(hbond_acceptor_data) > 0 else None
                ),
                parse_hbond(
                    hbond_acceptor_data[1] if len(hbond_acceptor_data) > 1 else None
                ),
            ),
            beta_partner=(
                parse_beta_partner(
                    beta_partner_data[0] if len(beta_partner_data) > 0 else None
                ),
                parse_beta_partner(
                    beta_partner_data[1] if len(beta_partner_data) > 1 else None
                ),
            ),
            sheet=data.get("sheet", 0),
            ss_bridge_nr=data.get("ss_bridge_nr", 0),
        )


@dataclass(frozen=True)
class Statistics:
    """DSSP calculation statistics."""

    total_residues: int
    complete_residues: int
    chain_breaks: int
    hbond_count: int
    ss_bond_count: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Statistics:
        """Create Statistics from JSON dict."""
        return cls(
            total_residues=data["total_residues"],
            complete_residues=data["complete_residues"],
            chain_breaks=data["chain_breaks"],
            hbond_count=data["hbond_count"],
            ss_bond_count=data["ss_bond_count"],
        )


@dataclass(frozen=True)
class DsspResult:
    """Complete DSSP calculation result."""

    statistics: Statistics
    residues: tuple[Residue, ...]

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DsspResult:
        """Create DsspResult from JSON dict."""
        return cls(
            statistics=Statistics.from_dict(data["statistics"]),
            residues=tuple(Residue.from_dict(r) for r in data["residues"]),
        )

    def get_sequence(self) -> str:
        """Get one-letter sequence."""
        return "".join(r.residue_type for r in self.residues)

    def get_secondary_structure(self) -> str:
        """Get secondary structure string (H, E, T, S, G, I, B, or space)."""
        return "".join(r.secondary_structure for r in self.residues)

    def get_accessibility(self) -> list[float]:
        """Get accessibility values for all residues."""
        return [r.accessibility for r in self.residues]


@dataclass(frozen=True)
class FileResult:
    """Result for a single file in batch processing."""

    filename: str
    n_residues: int
    dssp_time_ms: float
    status: str  # "ok" or "err"
    error_msg: str | None = None


@dataclass(frozen=True)
class BatchResult:
    """Aggregate result for batch processing."""

    total_files: int
    successful: int
    failed: int
    total_dssp_time_ms: float
    total_time_ms: float
    file_results: tuple[FileResult, ...]
    results: dict[str, DsspResult]  # filename -> DsspResult for successful files
    stderr: str | None = None  # Captured stderr from dssp_zig process

    @property
    def throughput(self) -> float:
        """Files per second."""
        if self.total_time_ms > 0:
            return self.successful / (self.total_time_ms / 1000.0)
        return 0.0
