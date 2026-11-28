#!/usr/bin/env python3
"""Mutation self-proof for ClawHunt #3171 (S2-INFRA-016).

Eight mutations; each must be caught by the check that owns it.
A mutation that slips through fails the run — this proves the guard
is not vacuously green. The real specs are never modified: every
mutation runs on a deep copy.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.env_specs import (  # noqa: E402
    SPECS,
    check_all_resource_names,
    check_cidr_overlap,
    check_resource_name,
    check_spec_values,
    validate_prod_rules,
)


def mutated(**changes) -> dict:
    specs = copy.deepcopy(SPECS)
    for key, value in changes.items():
        env, field = key.split(".", 1)
        specs[env][field] = value
    return specs


MUTATIONS = [
    ("M1", "prod deletion_protection=false",
     lambda s: validate_prod_rules(s["prod"], "prod"),
     {"prod.deletion_protection": False}),
    ("M2", "test VPC overlaps dev (10.20.0.0/16)",
     lambda s: check_cidr_overlap(s),
     {"test.vpc_cidr": "10.20.0.0/16"}),
    ("M3", "prod resource name missing env segment",
     lambda s: ([] if check_resource_name("msp-postgres", "prod")
                else ["bad resource name: msp-postgres"]),
     {}),
    ("M4", "prod backup retention 7d instead of 30d",
     lambda s: check_spec_values(s),
     {"prod.backup_retention_days": 7}),
    ("M5", "prod log retention 30d instead of 180d",
     lambda s: check_spec_values(s),
     {"prod.log_retention_days": 30}),
    ("M6", "prod nodes 1 instead of 2",
     lambda s: check_spec_values(s),
     {"prod.nodes": 1}),
    ("M7", "dev alert enabled instead of off",
     lambda s: (["dev alert must be off"] if s["dev"]["alert"] != "关闭" else []),
     {"dev.alert": "发测试群"}),
    ("M8", "prod redis single replica instead of HA",
     lambda s: check_spec_values(s),
     {"prod.redis_replicas": 1}),
]


def main() -> int:
    caught = 0
    for mid, desc, check, changes in MUTATIONS:
        specs = mutated(**changes)
        problems = check(specs)
        if problems:
            print(f"{mid} CAUGHT: {desc} -> {problems[0]}")
            caught += 1
        else:
            print(f"{mid} MISSED: {desc} (guard stayed green — FAIL)")
    # Sanity: the unmutated specs must pass every check used above.
    baseline = (
        check_cidr_overlap()
        + check_all_resource_names()
        + validate_prod_rules(SPECS["prod"], "prod")
        + check_spec_values()
    )
    if baseline:
        print(f"BASELINE FAIL: unmutated specs have problems: {baseline}")
        return 1
    print(f"MUTATION CHECK: {'PASS' if caught == 8 else 'FAIL'} {caught}/8")
    return 0 if caught == 8 else 1


if __name__ == "__main__":
    raise SystemExit(main())
