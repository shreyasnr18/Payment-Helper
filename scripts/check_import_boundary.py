"""CI Import-Boundary & Policy-Freeze Guard (`python scripts/check_import_boundary.py`).

Enforces two hard architectural invariants in CI:
  1. Pure Money/Verification Boundary:
     - `recon_policy.py` and `recon_verifier.py` may NEVER import network I/O, system clocks,
       randomness, or any LLM/SLM module (`urllib`, `http`, `socket`, `requests`, `httpx`,
       `random`, `time`, `slm_drafter`, `openai`, `google`, `langchain`, `anthropic`).
     - `recon_ledger.py` and `rail_adapters.py` may NEVER import any LLM/SLM module.
  2. `.policy-freeze` Hash Pin:
     - Computes the normalized LF SHA-256 of `ledgerconnect/recon_policy.py` and compares it
       against `.policy-freeze`. Any edit to `evaluate_close()` fails CI unless `.policy-freeze`
       is updated in plain sight in the same commit.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREEZE_FILE = os.path.join(ROOT_DIR, ".policy-freeze")
POLICY_FILE = os.path.join(ROOT_DIR, "ledgerconnect", "recon_policy.py")

FORBIDDEN_LLM_PREFIXES = (
    "slm_drafter",
    "ledgerconnect.slm_drafter",
    "inhouse_ai",
    "ledgerconnect.inhouse_ai",
    "openai",
    "anthropic",
    "google",
    "langchain",
    "groq",
)

FORBIDDEN_PURE_IO_PREFIXES = FORBIDDEN_LLM_PREFIXES + (
    "urllib",
    "http",
    "socket",
    "requests",
    "httpx",
    "boto3",
    "sqlite3",
    "random",
    "time",
    "datetime",
)

BOUNDARY_RULES: dict[str, tuple[str, ...]] = {
    "ledgerconnect/recon_policy.py": FORBIDDEN_PURE_IO_PREFIXES,
    "ledgerconnect/recon_verifier.py": FORBIDDEN_PURE_IO_PREFIXES,
    "ledgerconnect/recon_ledger.py": FORBIDDEN_LLM_PREFIXES,
    "ledgerconnect/rail_adapters.py": FORBIDDEN_LLM_PREFIXES,
}


def compute_normalized_sha256(path: str) -> str:
    with open(path, "rb") as f:
        normalized = f.read().replace(b"\r\n", b"\n")
    return hashlib.sha256(normalized).hexdigest()


def check_ast_imports(rel_path: str, forbidden: tuple[str, ...]) -> list[str]:
    abs_path = os.path.join(ROOT_DIR, rel_path)
    with open(abs_path, "r", encoding="utf-8") as f:
        tree = ast.parse(f.read(), filename=rel_path)

    violations: list[str] = []
    for node in ast.walk(tree):
        imported_names: list[str] = []
        if isinstance(node, ast.Import):
            imported_names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_names = [node.module]

        for mod in imported_names:
            for bad in forbidden:
                if mod == bad or mod.startswith(bad + "."):
                    violations.append(f"{rel_path}:L{node.lineno} imports forbidden module '{mod}' (matched '{bad}')")
    return violations


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-freeze", action="store_true", help="Write current recon_policy.py hash to .policy-freeze")
    args = parser.parse_args()

    if args.write_freeze:
        digest = compute_normalized_sha256(POLICY_FILE)
        with open(FREEZE_FILE, "w", encoding="utf-8") as f:
            f.write(f"{digest}  ledgerconnect/recon_policy.py\n")
        print(f"Pinned .policy-freeze -> {digest}")
        return 0

    all_violations: list[str] = []
    for rel, forbidden in BOUNDARY_RULES.items():
        all_violations.extend(check_ast_imports(rel, forbidden))

    if all_violations:
        for v in all_violations:
            print(f"[BOUNDARY VIOLATION] {v}", file=sys.stderr)
        return 1

    if not os.path.exists(FREEZE_FILE):
        print("[POLICY FREEZE MISSING] .policy-freeze not found.", file=sys.stderr)
        return 1

    with open(FREEZE_FILE, "r", encoding="utf-8") as f:
        expected_hash = f.read().strip().split()[0]

    actual_hash = compute_normalized_sha256(POLICY_FILE)
    if actual_hash != expected_hash:
        print(
            f"[POLICY FREEZE VIOLATION] ledgerconnect/recon_policy.py hash {actual_hash} != pinned {expected_hash}",
            file=sys.stderr,
        )
        return 1

    print(f"Import-boundary & .policy-freeze checks PASSED (policy sha256={actual_hash[:16]}...)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
