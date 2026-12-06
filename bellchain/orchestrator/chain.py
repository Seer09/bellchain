"""Thin chain adapter: everything goes through cast/forge so the orchestrator has
no web3 dependency and signs exactly what the contract expects."""

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent


def _load_local():
    """Read the gitignored `local` file at the repo root, if present."""
    path = PACKAGE.parent / "local"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"'))


_load_local()


def _tool(name):
    exe = name + (".exe" if os.name == "nt" else "")
    root = os.environ.get("FOUNDRY_BIN")
    if root:
        candidate = Path(root) / exe
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    return found or exe


CAST = _tool("cast")
FORGE = _tool("forge")
CONTRACTS = os.environ.get("BELLCHAIN_CONTRACTS", str(PACKAGE / "contracts"))
RPC = os.environ.get("RPC_URL", "http://127.0.0.1:8545")

TUPLE = "(bytes32,bytes32,bytes32,bytes32,bytes32,bytes32,uint16,uint16,uint16,uint8,uint32,uint64)"
DIGEST_SIG = f"digest({TUPLE})"
COMMIT_SIG = f"commitSession({TUPLE},bytes[])"


class ChainError(RuntimeError):
    pass


def run(args, check=True, cwd=None):
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if check and p.returncode != 0:
        raise ChainError((p.stderr or p.stdout).strip()[:600])
    return p.stdout.strip()


def cast(*args, check=True):
    return run([CAST, *args], check=check)


def wait_ready(timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            cast("chain-id", "--rpc-url", RPC)
            return int(cast("chain-id", "--rpc-url", RPC))
        except Exception:
            time.sleep(0.4)
    raise ChainError("anvil did not come up")


def deploy(contract, ctor_args, pk):
    cmd = [FORGE, "create", contract, "--rpc-url", RPC, "--private-key", pk, "--broadcast"]
    if ctor_args:
        cmd += ["--constructor-args", *ctor_args]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=CONTRACTS)
    m = re.search(r"Deployed to:\s*(0x[0-9a-fA-F]{40})", (p.stdout or "") + (p.stderr or ""))
    if not m:
        raise ChainError("no deployment address: " + ((p.stderr or p.stdout).strip()[-300:]))
    return m.group(1)


def send(to, sig, args, pk):
    return json.loads(run([CAST, "send", to, sig, *args, "--rpc-url", RPC, "--private-key", pk, "--json"]))


def send_expect_revert(to, sig, args, pk):
    p = subprocess.run([CAST, "send", to, sig, *args, "--rpc-url", RPC, "--private-key", pk, "--json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode == 0:
        raise ChainError("expected a revert, transaction succeeded")
    return (p.stderr or p.stdout)


def call(to, sig, args=()):
    return cast("call", to, sig, *args, "--rpc-url", RPC)


def keccak(data):
    return cast("keccak", data)


def address_of(pk):
    return cast("wallet", "address", "--private-key", pk)


def sign_digest(pk, digest):
    return cast("wallet", "sign", "--no-hash", digest, "--private-key", pk)


def block_timestamp():
    return int(cast("block", "latest", "--field", "timestamp", "--rpc-url", RPC))


def as_bytes32(text):
    raw = text.encode().hex()
    return "0x" + raw.ljust(64, "0")[:64]


def tuple_arg(values):
    return "(" + ",".join(str(v) for v in values) + ")"