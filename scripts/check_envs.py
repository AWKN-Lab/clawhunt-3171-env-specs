#!/usr/bin/env python3
"""Guard check for ClawHunt #3171 (S2-INFRA-016) — the second half of the
dual check (Terraform check block in main.tf + this CI script).

Checks, all against src.env_specs.SPECS and the env files on disk:
  1. VPC CIDRs mutually disjoint (AC 4)
  2. every resource name matches {prefix}-{env}-{name} (AC 4)
  3. prod rules: deletion_protection=true, public_access=false (AC 3)
  4. spec values match the task description (AC 2 numbers)
  5. spec-difference table covers exactly the 6 required items (AC 2)
  6. each env validates (terraform validate equivalent, AC 1)
  7. hard gate on the real files: prod rules hold in tfvars AND variable
     defaults AND the check block; env/variable rename cannot bypass (M10)
  8. CIDR overlap and resource names checked against the real tfvars
     files and the real .tf name templates, not only Python constants (M12)
  9. availability zones unique in the real tfvars, with the real
     vpc_cidr, resource names and env isolation cross-checked (M18)

Prints "ENV CHECK: PASS" and exits 0, or lists violations and exits 1.
Negative control: scripts/mutation_check.py proves each check can go red.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.env_specs import (  # noqa: E402
    ENVS,
    SPECS,
    SPEC_ITEMS,
    check_all_resource_names,
    check_cidr_overlap,
    check_spec_values,
    spec_diff_rows,
    validate_prod_rules,
)
from src.validate import (  # noqa: E402
    check_real_azs,
    check_real_cidrs,
    check_real_names,
    validate_env,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hard_gate import run_hard_gate  # noqa: E402


def run_checks(root: Path | None = None) -> list[str]:
    root = root or Path(__file__).resolve().parent.parent
    problems: list[str] = []
    problems += [f"cidr: {p}" for p in check_cidr_overlap()]
    problems += [f"name: {p}" for p in check_all_resource_names()]
    for env in ENVS:
        problems += [f"prod-rule {env}: {p}" for p in validate_prod_rules(SPECS[env], env)]
    problems += [f"spec: {p}" for p in check_spec_values()]
    items = [row["item"] for row in spec_diff_rows()]
    if items != SPEC_ITEMS:
        problems.append(f"diff-table items: expected {SPEC_ITEMS}, got {items}")
    for env in ENVS:
        ok, lines = validate_env(root / "envs" / env)
        if not ok:
            problems.append(f"validate {env}: " + "; ".join(lines[1:]))
    problems += [f"hard-gate: {p}" for p in run_hard_gate(root)]
    problems += [f"real-cidr: {p}" for p in check_real_cidrs(root)]
    problems += [f"real-name: {p}" for p in check_real_names(root)]
    problems += [f"real-az: {p}" for p in check_real_azs(root)]
    return problems


def main() -> int:
    problems = run_checks()
    if problems:
        print("ENV CHECK: FAIL")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("ENV CHECK: PASS (9 checks: cidr disjoint, names, prod rules, "
          "spec values, diff-table 6 items, 3 envs validate, hard gate, "
          "real tfvars CIDR/names, real tfvars AZ uniqueness)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
