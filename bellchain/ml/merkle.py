"""Sorted-pair Merkle tree over Keccak-256, matching EpochAnchor.verifySession."""

from keccak import keccak256


def _h(a, b):
    ab = bytes.fromhex(a[2:])
    bb = bytes.fromhex(b[2:])
    return keccak256(ab + bb) if ab <= bb else keccak256(bb + ab)


def merkle_root(leaves):
    if not leaves:
        raise ValueError("empty tree")
    level = list(leaves)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [_h(level[i], level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def merkle_proof(leaves, idx):
    level, i, prf = list(leaves), idx, []
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        prf.append(level[i ^ 1])
        level = [_h(level[k], level[k + 1]) for k in range(0, len(level), 2)]
        i //= 2
    return prf


def verify(leaf, proof, root):
    h = leaf
    for p in proof:
        h = _h(h, p)
    return h == root