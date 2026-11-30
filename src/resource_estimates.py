"""
Published quantum resource estimates for breaking 256-bit elliptic-curve keys
(secp256k1 / P-256), with RSA-2048 for comparison. Numbers are copied from the
papers cited in README.md -- they are estimates under each paper's own
hardware assumptions, not measurements.

Usage:  python src/resource_estimates.py
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

RESULTS = Path(__file__).resolve().parent.parent / "results"
RESULTS.mkdir(exist_ok=True)

n = 256
rnsl_qubits = 9 * n + 2 * math.ceil(math.log2(n)) + 10
rnsl_toffoli = 448 * n**3 * math.log2(n) + 4090 * n**3

ECC_256 = [
    {"year": 2017, "work": "Roetteler, Naehrig, Svore, Lauter (ASIACRYPT 2017)",
     "logical_qubits": rnsl_qubits, "toffoli": rnsl_toffoli,
     "physical": None, "note": "upper bound 9n+2ceil(log2 n)+10 qubits, 448n^3 log2 n + 4090n^3 Toffoli"},
    {"year": 2023, "work": "Litinski, arXiv:2306.08585",
     "logical_qubits": None, "toffoli": 50e6,
     "physical": None, "note": "50M Toffoli; trades extra qubits for fewer gates"},
    {"year": 2026, "work": "Luo, Yang, Wang, Su, Li, arXiv:2604.02311",
     "logical_qubits": 1333, "toffoli": None,
     "physical": None, "note": "space-efficient, 5n + 4 floor(log2 n) + O(1) qubits"},
    {"year": 2026, "work": "Babbush, Zalcman, Gidney, ..., Drake, Boneh, arXiv:2603.28846",
     "logical_qubits": 1200, "toffoli": 90e6,
     "physical": 500_000, "note": "secp256k1; alt. point 1450 logical / 70M Toffoli; < 0.5M superconducting "
                                  "physical qubits (1e-3 error rate), ~18-23 minutes per key"},
    {"year": 2026, "work": "Haener et al. (IonQ), IACR ePrint 2026/1916",
     "logical_qubits": 1450, "toffoli": 40e6,
     "physical": 19_397, "note": "secp256k1; ~25.7 days on a fault-tolerant trapped-ion machine, 63% success"},
]

RSA_2048 = [
    {"year": 2012, "physical": 1e9, "work": "historical estimate cited by Google (2025)"},
    {"year": 2019, "physical": 20e6, "work": "Gidney & Ekeraa 2019 (8 hours)"},
    {"year": 2025, "physical": 1e6, "work": "Gidney, arXiv:2505.15917 (< 1 week, < 1M noisy qubits)"},
]

TODAY_HW_QUBITS = (100, 1000)  # order of magnitude of today's devices with relevant error rates (Google, 2025)


def main():
    (RESULTS / "resource_estimates.json").write_text(json.dumps(
        {"ecc_256": ECC_256, "rsa_2048": RSA_2048, "today_hw_qubits_range": TODAY_HW_QUBITS}, indent=2))

    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.plot([r["year"] for r in RSA_2048], [r["physical"] for r in RSA_2048], "o-",
            color="#d08c2c", label="RSA-2048 (physical qubits)")
    ax.plot([2026], [500_000], "^", color="#3b6ea5", ms=8, label="secp256k1, Babbush et al. 2026 (superconducting, ~20 min)")
    ax.plot([2026], [19_397], "s", color="#2a8f6a", ms=8, label="secp256k1, Haener et al. 2026 (trapped-ion, ~26 days)")
    ax.axhspan(*TODAY_HW_QUBITS, color="#999", alpha=0.25, label="today's devices (~100-1000 qubits)")
    ax.set_yscale("log")
    ax.set_xlabel("year of estimate")
    ax.set_ylabel("physical qubits needed (log)")
    ax.set_title("How many qubits does it take to break today's public-key crypto?")
    ax.legend(fontsize=7, loc="lower left", bbox_to_anchor=(0.01, 0.27))
    fig.tight_layout()
    fig.savefig(RESULTS / "qubit_estimates.png", dpi=150)
    plt.close(fig)

    print(f"RNSL 2017 at n=256: {rnsl_qubits} logical qubits, {rnsl_toffoli:.3e} Toffoli")
    for r in ECC_256:
        print(r["year"], r["work"], r["logical_qubits"], r["toffoli"], r["physical"])


if __name__ == "__main__":
    main()
