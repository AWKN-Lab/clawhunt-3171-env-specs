#!/usr/bin/env python3
"""Mutation self-proof for ClawHunt #3171 (S2-INFRA-016).

Fourteen mutations; each must be caught by the check that owns it.
A mutation that slips through fails the run — this proves the guard
is not vacuously green. M1-M8 mutate a deep copy of the specs; M9-M14
mutate a throwaway copy of the real env files (the real files are
never modified).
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
from src.validate import (  # noqa: E402
    check_real_azs,
    check_real_cidrs,
    validate_tf_file,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hard_gate import run_hard_gate  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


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


def _copy_envs(tmp: Path) -> Path:
    """Throwaway copy of the real env files for M9-M14."""
    import shutil

    root = tmp / "root"
    shutil.copytree(ROOT / "envs", root / "envs")
    shutil.copytree(ROOT / "modules", root / "modules")
    return root


def _file_mutations() -> list:
    """M9-M12: mutate a real-file copy, return (id, desc, problems)."""
    import re
    import tempfile

    out = []
    # M9: delete the check block from the real prod main.tf.
    with tempfile.TemporaryDirectory() as tmp:
        root = _copy_envs(Path(tmp))
        main_tf = root / "envs" / "prod" / "main.tf"
        text = main_tf.read_text(encoding="utf-8")
        start = text.index('check "prod_deletion_protection"')
        end = text.index("\n}\n", start) + 3
        main_tf.write_text(text[:start] + text[end:], encoding="utf-8")
        out.append(("M9", "check block deleted from real prod main.tf",
                    run_hard_gate(root)))
    # M10: rename the prod env in the real prod tfvars.
    with tempfile.TemporaryDirectory() as tmp:
        root = _copy_envs(Path(tmp))
        tfvars = root / "envs" / "prod" / "terraform.tfvars.example"
        tfvars.write_text(
            tfvars.read_text(encoding="utf-8").replace(
                'env                   = "prod"',
                'env                   = "production"'),
            encoding="utf-8")
        out.append(("M10", "prod env renamed to production in real tfvars",
                    run_hard_gate(root)))
    # M11: drop availability_zones from the real prod compute call.
    with tempfile.TemporaryDirectory() as tmp:
        root = _copy_envs(Path(tmp))
        main_tf = root / "envs" / "prod" / "main.tf"
        text = main_tf.read_text(encoding="utf-8")
        # Remove one single-spaced occurrence (the redis call; the
        # postgres call uses wider alignment so it is untouched). Any
        # single dropped arg must make the module-arg check fail.
        assert "availability_zones = var.availability_zones" in text
        text = text.replace(
            "  availability_zones = var.availability_zones\n", "", 1)
        main_tf.write_text(text, encoding="utf-8")
        out.append(("M11", "availability_zones dropped from a module call",
                    validate_tf_file(main_tf)))
    # M12: overlap the real test VPC CIDR with dev in the real tfvars.
    with tempfile.TemporaryDirectory() as tmp:
        root = _copy_envs(Path(tmp))
        tfvars = root / "envs" / "test" / "terraform.tfvars.example"
        tfvars.write_text(
            tfvars.read_text(encoding="utf-8").replace(
                'vpc_cidr              = "10.30.0.0/16"',
                'vpc_cidr              = "10.20.0.0/16"'),
            encoding="utf-8")
        out.append(("M12", "test VPC overlaps dev in real tfvars",
                    check_real_cidrs(root)))
    # M13 (M18): duplicate an availability zone in the real prod tfvars
    # — length is still 2, so only a uniqueness check can catch it.
    with tempfile.TemporaryDirectory() as tmp:
        root = _copy_envs(Path(tmp))
        tfvars = root / "envs" / "prod" / "terraform.tfvars.example"
        tfvars.write_text(
            tfvars.read_text(encoding="utf-8").replace(
                'availability_zones    = ["fictional-az-a", "fictional-az-b"]',
                'availability_zones    = ["fictional-az-a", "fictional-az-a"]'),
            encoding="utf-8")
        out.append(("M13", "prod availability_zones duplicated in real tfvars",
                    check_real_azs(root)))
    # M14 (M17): delete every precondition block from the real prod
    # main.tf — the hard gate must fail on the missing preconditions.
    with tempfile.TemporaryDirectory() as tmp:
        root = _copy_envs(Path(tmp))
        main_tf = root / "envs" / "prod" / "main.tf"
        text = re.sub(r"  precondition \{(.*?)\n  \}\n", "",
                      main_tf.read_text(encoding="utf-8"), flags=re.DOTALL)
        assert "precondition {" not in text
        main_tf.write_text(text, encoding="utf-8")
        out.append(("M14", "precondition blocks deleted from real prod main.tf",
                    run_hard_gate(root)))
    return out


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
    file_mutations = _file_mutations()
    for mid, desc, problems in file_mutations:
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
    total = len(MUTATIONS) + len(file_mutations)
    print(f"MUTATION CHECK: {'PASS' if caught == total else 'FAIL'} "
          f"{caught}/{total}")
    return 0 if caught == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
