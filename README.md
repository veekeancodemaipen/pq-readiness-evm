# Post-Quantum Readiness for EVM Chains

**What happens to an EVM blockchain (Ethereum, KUB Chain, and other secp256k1 chains) when quantum computers can run Shor's algorithm, and how much would it cost to switch to post-quantum signatures?**

This repo has three parts:

1. **Shor's algorithm, end to end**: order finding with Quantum Phase Estimation in Qiskit. It factors 15 and 21 on a simulator.
2. **Threat sizing**: published resource estimates for breaking 256-bit elliptic-curve keys, the kind used by every EOA on an EVM chain.
3. **Migration cost**: a benchmark of NIST post-quantum signatures (ML-DSA / FIPS 204 and Falcon) against ECDSA secp256k1, translated into bytes and gas per transaction.

All numbers in this README are produced by the scripts in `src/` or quoted from the papers listed under [References](#references).

---

## Key findings

| | ECDSA secp256k1 | ML-DSA-44 | ML-DSA-65 | Falcon-512 | Falcon-1024 |
|---|---:|---:|---:|---:|---:|
| Public key (bytes) | 64 | 1,312 | 1,952 | 897 | 1,793 |
| Signature (bytes) | 65 | 2,420 | 3,309 | ~655 | ~1,271 |
| **Auth bytes per tx** (sig + key) | **65** | 3,732 | 5,261 | 1,552 | 3,064 |
| Size vs. today | 1x | 57x | 81x | 24x | 47x |
| Extra calldata gas per tx | 0 | +58,672 | +83,136 | +23,792 | +47,984 |
| Extra gas as % of a 21,000-gas transfer | 0% | 279% | 396% | 113% | 228% |
| Sign, median (µs) | 40 | 86 | 133 | 215 | 490 |
| Verify, median (µs) | 49 | 34 | 52 | 57 | 91 |

*Native code via libsecp256k1 (coincurve) and liboqs 0.16.0, x86_64 Linux, 300 iterations each. Falcon signatures vary in length, so the table shows a mean over 50 signatures. See `results/pqc_benchmark.csv`.*

1. **Bytes are the bottleneck, not CPU.** ML-DSA-44 verifies as fast as ECDSA (34 µs vs 49 µs), but its authorization data is about 57x larger. On a chain where bytes cost gas, a plain transfer would cost roughly 2–4x more under ML-DSA.
2. **Falcon-512 is the cheapest drop-in by size** (24x, about +24k gas per tx). The trade-off is slower, more complex signing that relies on floating-point arithmetic.
3. **Avoiding the public key in every tx cuts bytes by 35–59%.** ECDSA gets the key for free through `ecrecover`; PQ schemes cannot recover it. A key registry or smart-account design (store the key once, send only the signature) cuts ML-DSA-44 from 3,732 to 2,420 bytes per tx.
4. **The threat estimate keeps falling.** For RSA-2048, published estimates dropped from about 10⁹ physical qubits (2012) to 20M (2019) to under 1M (2025). For secp256k1, two 2026 estimates put it at under 500,000 superconducting qubits running about 18–23 minutes per key (Babbush et al.), or about 19,400 trapped-ion qubits running about 26 days (Häner et al.). Today's devices have on the order of 100–1,000 qubits with relevant error rates.
5. **Exposure on EVM chains is wide.** Any EOA that has sent at least one transaction has its public key recoverable from the signature on-chain. A future attacker would not need the address-hash preimage for those accounts.

![Authorization bytes per tx](results/tx_auth_bytes.png)

![Qubit estimates](results/qubit_estimates.png)

*The second chart mixes different hardware assumptions (superconducting surface-code vs. trapped-ion) and different speeds (minutes vs. weeks). Read it as a trend, not as a like-for-like comparison.*

---

## Part 1: Shor's algorithm (toy scale)

`src/shor_demo.py` implements the standard order-finding construction (Shor 1994; Nielsen & Chuang, ch. 5). The code is original, but the algorithm is textbook. It applies Hadamards to a counting register, then controlled modular multiplications $U^{2^k}|y\rangle = |a^{2^k} y \bmod N\rangle$, and an inverse QFT. Continued fractions then turn the measured phase into the period $r$, and $\gcd(a^{r/2} \pm 1, N)$ gives the factors.

| N | a | Qubits | True period | Factors found | P(useful result per shot) | Transpiled depth |
|---|---|---:|---:|---|---:|---:|
| 15 | 7 | 12 | 4 | 3, 5 | 0.51 | 910 |
| 21 | 2 | 15 | 6 | 3, 7 | 0.33 | 19,690 |

Going from N = 15 to N = 21 multiplies circuit depth by about 20x, even with oracles built as black-box permutation matrices. That cheat does not scale. Breaking a real key needs reversible modular arithmetic, which is why Part 2 counts Toffoli gates in the tens of millions.

![Shor N=15](results/shor_N15_a7.png)

## Part 2: How big a quantum computer breaks secp256k1?

| Year | Source | Logical qubits | Toffoli gates | Physical qubits |
|---|---|---:|---:|---:|
| 2017 | Roetteler, Naehrig, Svore, Lauter | ≤ 2,330 | ≤ 1.29 × 10¹¹ (formula upper bound) | n/a |
| 2023 | Litinski | n/a | 5 × 10⁷ | n/a |
| 2026 | Babbush et al. (Google Quantum AI et al.), secp256k1 | 1,200 (or 1,450) | 9 × 10⁷ (or 7 × 10⁷) | < 500,000 superconducting (~18–23 min/key) |
| 2026 | Luo et al. | 1,333 | n/a | n/a |
| 2026 | Häner et al. (IonQ), secp256k1 | ~1,450 | 4 × 10⁷ | 19,397 trapped-ion (~25.7 days) |

Physical-qubit figures assume each paper's own hardware model and are not directly comparable. The 2017 row is computed by `src/resource_estimates.py` from the paper's bounds at n = 256: $9n + 2\lceil\log_2 n\rceil + 10$ qubits and $448 n^3 \log_2 n + 4090 n^3$ Toffoli gates.

## Part 3: Assumptions behind the gas numbers

- Today's EOA transaction carries a 65-byte `(r, s, v)` signature and no public key.
- A PQ transaction carries the signature plus the public key (worst case), or only the signature if the key was registered earlier (best case).
- Extra bytes are priced at **16 gas per non-zero calldata byte** (EIP-2028). Signature and key bytes are high-entropy, so almost all of them are non-zero. Newer calldata floor-pricing EIPs (7623, 7976) would make PQ bytes *more* expensive, not less.
- This **does not** include on-chain verification cost. EVM chains have no PQ-verification precompile today, so verifying in Solidity would add much more gas. That is a separate, larger problem.
- Gas schedules on non-Ethereum EVM chains (for example KUB Chain) may differ. The byte counts hold regardless.

## Takeaways for an EVM chain

1. **Build in crypto-agility now.** Smart accounts (account abstraction) let the signature scheme change per account without a hard fork for every user.
2. **Pick the scheme by bytes.** Falcon-512 minimizes on-chain size; ML-DSA is simpler and more conservative to implement. The gap is about 2.4x in tx size.
3. **Design for key registration**, because PQ schemes cannot do `ecrecover`.
4. **Track resource estimates annually.** The trend in Part 2 is the risk signal to watch.

---

## Run it

```bash
pip install -r requirements.txt      # liboqs-python builds liboqs on first import (needs cmake + a C compiler)
python src/shor_demo.py              # ~15 s
python src/resource_estimates.py
python src/pqc_benchmark.py          # ~1 min
```

Outputs go to `results/` (JSON, CSV, PNG). Timings will differ by machine; byte counts will not.

## References

- M. Roetteler, M. Naehrig, K. Svore, K. Lauter, *Quantum resource estimates for computing elliptic curve discrete logarithms*, ASIACRYPT 2017. arXiv:1706.06752
- D. Litinski, *How to compute a 256-bit elliptic curve private key with only 50 million Toffoli gates*, arXiv:2306.08585 (2023)
- C. Gidney, *How to factor 2048 bit RSA integers with less than a million noisy qubits*, arXiv:2505.15917 (2025), and the Google Security Blog post *Tracking the Cost of Quantum Factoring* (May 2025)
- R. Babbush, A. Zalcman, C. Gidney, M. Broughton, T. Khattar, H. Neven, T. Bergamaschi, J. Drake, D. Boneh, *Securing Elliptic Curve Cryptocurrencies against Quantum Vulnerabilities: Resource Estimates and Mitigations*, arXiv:2603.28846 (2026)
- H. Luo et al., *Space-Efficient Quantum Algorithm for Elliptic Curve Discrete Logarithms with Resource Estimation*, arXiv:2604.02311 (2026)
- T. Häner, F. Tripier, J. Young, M. Naehrig et al. (IonQ), *Computing 256-bit elliptic curve discrete logarithms in 26 days on a fault-tolerant trapped-ion quantum computer with 20,000 qubits*, IACR ePrint 2026/1916
- P. Shor, *Algorithms for quantum computation: discrete logarithms and factoring*, FOCS 1994; M. Nielsen & I. Chuang, *Quantum Computation and Quantum Information*, ch. 5
- NIST FIPS 204 (ML-DSA); Falcon (NIST PQC selection, FN-DSA)
- EIP-2028, EIP-7623: calldata gas pricing
- Open Quantum Safe, liboqs / liboqs-python
