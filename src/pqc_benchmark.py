"""
Benchmark post-quantum signatures (liboqs) against ECDSA secp256k1 (coincurve,
the libsecp256k1 binding used across the Ethereum tooling ecosystem) and
estimate what swapping signatures would do to an EVM transaction.

EVM model (deliberately simple, see README "Assumptions"):
  * Today an EOA tx carries a 65-byte (r, s, v) signature and NO public key --
    the sender's key is recovered with ecrecover.
  * PQ schemes here have no key recovery, so a tx must carry signature + public
    key (worst case), or reference a pre-registered key (best case: signature only).
  * Extra bytes are priced as calldata at 16 gas per non-zero byte (EIP-2028).
    Signature/key bytes are high-entropy so ~all bytes are non-zero.
    Newer floor-pricing EIPs (7623/7976) would only make PQ bytes MORE expensive.

Usage:  python src/pqc_benchmark.py
"""
from __future__ import annotations

import csv
import json
import os
import platform
import statistics
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import oqs
from coincurve import PrivateKey, PublicKey

RESULTS = Path(__file__).resolve().parent.parent / "results"
RESULTS.mkdir(exist_ok=True)
ITER = 300
MSG = os.urandom(32)  # stand-in for a 32-byte tx hash

GAS_PER_NONZERO_BYTE = 16
BASE_TX_GAS = 21_000
ECDSA_TX_SIG_BYTES = 65  # r(32) + s(32) + v(1)

PQ_SCHEMES = ["ML-DSA-44", "ML-DSA-65", "ML-DSA-87", "Falcon-512", "Falcon-1024"]
NIST_LEVEL = {"ECDSA secp256k1": "~128-bit classical, 0 vs quantum",
              "ML-DSA-44": "2", "ML-DSA-65": "3", "ML-DSA-87": "5",
              "Falcon-512": "1", "Falcon-1024": "5"}


def median_us(fn, n=ITER):
    ts = []
    for _ in range(n):
        t0 = time.perf_counter_ns()
        fn()
        ts.append(time.perf_counter_ns() - t0)
    return statistics.median(ts) / 1000


def bench_ecdsa():
    sk = PrivateKey()
    sig = sk.sign_recoverable(MSG, hasher=None)
    assert PublicKey.from_signature_and_message(sig, MSG, hasher=None).format() == sk.public_key.format()
    sig_der = sk.sign(MSG, hasher=None)
    return {
        "scheme": "ECDSA secp256k1",
        "public_key_bytes": len(sk.public_key.format(compressed=False)) - 1,  # 64 B raw (x,y)
        "signature_bytes": len(sig),  # 65 B recoverable
        "keygen_us": median_us(lambda: PrivateKey()),
        "sign_us": median_us(lambda: sk.sign_recoverable(MSG, hasher=None)),
        "verify_us": median_us(lambda: sk.public_key.verify(sig_der, MSG, hasher=None)),
        "recover_us": median_us(lambda: PublicKey.from_signature_and_message(sig, MSG, hasher=None)),
    }


def bench_pq(name):
    with oqs.Signature(name) as signer:
        pk = signer.generate_keypair()
        sig = signer.sign(MSG)
        with oqs.Signature(name) as v:
            assert v.verify(MSG, sig, pk)
            verify_us = median_us(lambda: v.verify(MSG, sig, pk))
        sizes = [len(signer.sign(MSG)) for _ in range(50)]  # Falcon sigs vary in length
        return {
            "scheme": name,
            "public_key_bytes": len(pk),
            "signature_bytes": round(statistics.mean(sizes)),
            "signature_bytes_max_spec": signer.details["length_signature"],
            "keygen_us": median_us(lambda: oqs.Signature(name).generate_keypair(), n=50),
            "sign_us": median_us(lambda: signer.sign(MSG)),
            "verify_us": verify_us,
            "recover_us": None,
        }


def evm_impact(row):
    if row["scheme"].startswith("ECDSA"):
        best = worst = ECDSA_TX_SIG_BYTES
    else:
        best = row["signature_bytes"]
        worst = row["signature_bytes"] + row["public_key_bytes"]
    extra_best = best - ECDSA_TX_SIG_BYTES
    extra_worst = worst - ECDSA_TX_SIG_BYTES
    return {
        "tx_auth_bytes_best": best,
        "tx_auth_bytes_worst": worst,
        "size_ratio_vs_ecdsa_worst": worst / ECDSA_TX_SIG_BYTES,
        "extra_calldata_gas_best": extra_best * GAS_PER_NONZERO_BYTE,
        "extra_calldata_gas_worst": extra_worst * GAS_PER_NONZERO_BYTE,
        "extra_gas_pct_of_21000_transfer_worst": 100 * extra_worst * GAS_PER_NONZERO_BYTE / BASE_TX_GAS,
    }


def main():
    rows = [bench_ecdsa()] + [bench_pq(s) for s in PQ_SCHEMES]
    for r in rows:
        r["nist_level"] = NIST_LEVEL[r["scheme"]]
        r.update(evm_impact(r))

    meta = {"python": platform.python_version(), "machine": platform.machine(),
            "processor": platform.processor() or platform.platform(),
            "liboqs": oqs.oqs_version(), "liboqs_python": oqs.oqs_python_version(),
            "iterations": ITER}
    (RESULTS / "pqc_benchmark.json").write_text(json.dumps({"meta": meta, "rows": rows}, indent=2))
    with open(RESULTS / "pqc_benchmark.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[-1].keys()))
        w.writeheader()
        w.writerows(rows)

    # chart: bytes an EVM tx must carry for authorization (log scale)
    fig, ax = plt.subplots(figsize=(7.5, 3.6))
    names = [r["scheme"] for r in rows]
    best = [r["tx_auth_bytes_best"] for r in rows]
    worst = [r["tx_auth_bytes_worst"] for r in rows]
    x = range(len(rows))
    ax.bar([i - 0.2 for i in x], best, 0.4, label="signature only (key pre-registered)", color="#3b6ea5")
    ax.bar([i + 0.2 for i in x], worst, 0.4, label="signature + public key", color="#d08c2c")
    ax.set_yscale("log")
    ax.set_xticks(list(x), names, rotation=20, ha="right", fontsize=8)
    ax.set_ylabel("bytes per tx (log)")
    ax.set_title("Authorization bytes per EVM transaction")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(RESULTS / "tx_auth_bytes.png", dpi=150)
    plt.close(fig)

    print(json.dumps(meta))
    hdr = f"{'scheme':16}{'pk':>6}{'sig':>6}{'sign_us':>9}{'verify_us':>10}{'tx_worst':>9}{'x65':>6}{'+gas':>8}{'%21k':>7}"
    print(hdr)
    for r in rows:
        print(f"{r['scheme']:16}{r['public_key_bytes']:>6}{r['signature_bytes']:>6}{r['sign_us']:>9.1f}"
              f"{r['verify_us']:>10.1f}{r['tx_auth_bytes_worst']:>9}{r['size_ratio_vs_ecdsa_worst']:>6.1f}"
              f"{r['extra_calldata_gas_worst']:>8}{r['extra_gas_pct_of_21000_transfer_worst']:>7.1f}")


if __name__ == "__main__":
    main()
