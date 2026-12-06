"""E91 core: density matrices, Kraus channels, CHSH. Physics decides, not dice.

Verifies the textbook numbers first (S = 2 sqrt2 clean, sqrt2 under full
intercept-resend, QBER 25%) so the simulator is trustworthy before any model
is trained on it.
"""
import json
import numpy as np

I2 = np.eye(2, dtype=complex)
X = np.array([[0, 1], [1, 0]], dtype=complex)
Z = np.array([[1, 0], [0, -1]], dtype=complex)


def obs(theta):
    return np.cos(theta) * Z + np.sin(theta) * X


def bell_phi_plus():
    v = np.array([1, 0, 0, 1], dtype=complex) / np.sqrt(2)
    return np.outer(v, v.conj())


def correlator(rho, a, b):
    return float(np.real(np.trace(rho @ np.kron(obs(a), obs(b)))))


def chsh(rho):
    a1, a2, b1, b2 = 0.0, np.pi / 2, np.pi / 4, -np.pi / 4
    return correlator(rho, a1, b1) + correlator(rho, a1, b2) + correlator(rho, a2, b1) - correlator(rho, a2, b2)


def qber(rho):
    p01 = np.kron(np.diag([1, 0]), np.diag([0, 1]))
    p10 = np.kron(np.diag([0, 1]), np.diag([1, 0]))
    return float(np.real(np.trace(rho @ (p01 + p10))))


def dephase_qubit(rho, which, basis):
    """Measure-and-resend on one qubit, in a chosen basis, averaged over outcomes."""
    if basis == "z":
        vecs = [np.array([1, 0], dtype=complex), np.array([0, 1], dtype=complex)]
    else:
        vecs = [np.array([1, 1], dtype=complex) / np.sqrt(2),
                np.array([1, -1], dtype=complex) / np.sqrt(2)]
    out = np.zeros_like(rho)
    for v in vecs:
        proj = np.outer(v, v.conj())
        p = np.kron(proj, I2) if which == "a" else np.kron(I2, proj)
        out += p @ rho @ p.conj().T
    return out


def intercept_resend(rho):
    """Eve measures both qubits in one random basis and resends the outcomes."""
    def both(basis):
        return dephase_qubit(dephase_qubit(rho, "a", basis), "b", basis)
    return 0.5 * both("z") + 0.5 * both("x")


def depolarize(rho, p):
    return (1 - p) * rho + p * np.eye(4, dtype=complex) / 4


def partial_attack(rho, q):
    return (1 - q) * rho + q * intercept_resend(rho)


def task(mean_photon=0.5, dark=1e-4):
    """Photon loss + dark counts: the rates a device monitor would watch."""
    return {"detection_rate": round(1 - np.exp(-mean_photon), 4),
            "dark_count_rate": dark}


def main():
    rho = bell_phi_plus()
    checks = {"clean_S": round(chsh(rho), 4), "clean_QBER": round(qber(rho), 6)}
    full = intercept_resend(rho)
    checks["ir_S"] = round(chsh(full), 4)
    checks["ir_QBER"] = round(qber(full), 4)

    sweep = []
    for q in (0.0, 0.1, 0.2, 0.3, 0.44, 0.586, 0.7):
        r = partial_attack(rho, q)
        s, e = chsh(r), qber(r)
        sweep.append({"q": q, "S": round(s, 4), "QBER": round(e, 4),
                      "passes_S": s > 2.0, "passes_QBER": e < 0.11,
                      "static_accept": bool(s > 2.0 and e < 0.11)})

    depol = [{"p": p, "S": round(chsh(depolarize(rho, p)), 4),
              "QBER": round(qber(depolarize(rho, p)), 4)} for p in (0.0, 0.1, 0.2, 0.3)]

    out = {"checks": checks, "partial_intercept_sweep": sweep, "depolarizing": depol,
           "device": task()}
    print(json.dumps(out, indent=2))
    with open("qkd/results/e91_core.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)


if __name__ == "__main__":
    main()