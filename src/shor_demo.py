"""
Shor's algorithm demo (order finding via Quantum Phase Estimation) on Qiskit Aer.

The modular-multiplication oracle U|y> = |a*y mod N> is built as an explicit
permutation matrix. That is fine for toy N (15, 21) but does NOT scale --
real attacks need reversible arithmetic circuits, which is exactly why the
resource estimates in resource_estimates.py are so large.

Usage:  python src/shor_demo.py
"""
from __future__ import annotations

import json
import math
from fractions import Fraction
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.circuit.library import QFT, UnitaryGate
from qiskit_aer import AerSimulator

RESULTS = Path(__file__).resolve().parent.parent / "results"
RESULTS.mkdir(exist_ok=True)
SHOTS = 4096
SEED = 1234


def modmul_unitary(a: int, N: int, n_work: int) -> np.ndarray:
    """Permutation matrix for |y> -> |a*y mod N> (y < N); identity for y >= N."""
    dim = 2 ** n_work
    U = np.zeros((dim, dim))
    for y in range(dim):
        U[(a * y) % N if y < N else y, y] = 1
    return U


def shor_circuit(a: int, N: int, n_count: int) -> QuantumCircuit:
    n_work = math.ceil(math.log2(N))
    qc = QuantumCircuit(n_count + n_work, n_count)
    qc.h(range(n_count))
    qc.x(n_count)  # work register starts in |1>
    for k in range(n_count):
        a_pow = pow(a, 2 ** k, N)
        cu = UnitaryGate(modmul_unitary(a_pow, N, n_work), label=f"x{a_pow} mod {N}").control(1)
        qc.append(cu, [k] + list(range(n_count, n_count + n_work)))
    qc.append(QFT(n_count, inverse=True), range(n_count))
    qc.measure(range(n_count), range(n_count))
    return qc


def period_from_phase(measured: int, n_count: int, N: int) -> int:
    phase = measured / 2 ** n_count
    return Fraction(phase).limit_denominator(N).denominator


def run(a: int, N: int, n_count: int) -> dict:
    sim = AerSimulator(seed_simulator=SEED)
    qc = shor_circuit(a, N, n_count)
    tqc = transpile(qc, sim, seed_transpiler=SEED)
    counts = sim.run(tqc, shots=SHOTS).result().get_counts()

    true_r = next(r for r in range(1, N) if pow(a, r, N) == 1)
    rows, factors = [], set()
    for bitstr, c in sorted(counts.items(), key=lambda kv: -kv[1]):
        m = int(bitstr, 2)
        r = period_from_phase(m, n_count, N)
        f = None
        if r % 2 == 0 and pow(a, r, N) == 1:
            x = pow(a, r // 2, N)
            if x != N - 1:
                f = sorted({math.gcd(x - 1, N), math.gcd(x + 1, N)} - {1, N})
                factors.update(f)
        rows.append({"measured": m, "phase": m / 2 ** n_count, "count": c,
                     "period_guess": r, "factors": f})

    success_shots = sum(r["count"] for r in rows if r["factors"])
    out = {
        "N": N, "a": a, "counting_qubits": n_count,
        "total_qubits": qc.num_qubits, "true_period": true_r,
        "factors_found": sorted(factors),
        "shots": SHOTS, "success_probability_per_shot": success_shots / SHOTS,
        "transpiled_depth": tqc.depth(), "transpiled_ops": dict(tqc.count_ops()),
        "outcomes": rows,
    }

    fig, ax = plt.subplots(figsize=(7, 3.4))
    ms = sorted(int(b, 2) for b in counts)
    ax.bar([str(m) for m in ms], [counts[format(m, f"0{n_count}b")] for m in ms], color="#3b6ea5")
    ax.set_title(f"Shor order finding: N={N}, a={a}  (true period r={true_r})")
    ax.set_xlabel("measured value m  (phase = m / 2^n)")
    ax.set_ylabel(f"counts / {SHOTS}")
    ax.tick_params(axis="x", labelrotation=90, labelsize=7)
    fig.tight_layout()
    fig.savefig(RESULTS / f"shor_N{N}_a{a}.png", dpi=150)
    plt.close(fig)
    return out


if __name__ == "__main__":
    results = [run(a=7, N=15, n_count=8), run(a=2, N=21, n_count=10)]
    (RESULTS / "shor_results.json").write_text(json.dumps(results, indent=2))
    for r in results:
        print(f"N={r['N']} a={r['a']}: qubits={r['total_qubits']} true r={r['true_period']} "
              f"factors={r['factors_found']} P(success/shot)={r['success_probability_per_shot']:.3f} "
              f"depth={r['transpiled_depth']}")
