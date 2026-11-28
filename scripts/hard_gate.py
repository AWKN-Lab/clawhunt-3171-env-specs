#!/usr/bin/env python3
"""Hard gate for ClawHunt #3171 (S2-INFRA-016) — M10 + M17 (see below).

A Terraform `check` block that fails only produces a warning, so it
cannot be the enforcement mechanism. This CI script is the hard gate:
it exits non-zero on any prod-rule violation, and it reads the REAL
files — the three terraform.tfvars.example files, the variable defaults
in each envs/*/main.tf, and the check block text — so renaming the env
or a variable cannot bypass it:

  * identity: envs/prod must declare env == "prod" in BOTH its tfvars
    and its variable default. Renaming prod to "production"/"prd" (so
    the check block's `var.env != "prod"` guard goes vacuously true)
    fails here.
  * prod rules from real files: deletion_protection must be true and
    public_access must be false in the prod tfvars AND in the prod
    variable defaults. Changing only one side fails.
  * check block: envs/prod/main.tf must still contain a check block
    that mentions deletion_protection and prod. Deleting the block
    fails here even if every value still looks right.
  * variable rename: every required tfvars key must be present and
    declared as a variable; renaming deletion_protection (or any other
    required variable) fails as a missing/unknown key.
  * M17 preconditions: the prod outputs must carry one precondition per
    rule (env identity, deletion_protection, public_access), each
    referencing the real variable; the postgres / security_group /
    loadbalancer stub resources must carry the matching lifecycle
    preconditions. Deleting or retargeting any of them fails here.

Prints "HARD GATE: PASS" and exits 0, or lists violations and exits 1.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.validate import (  # noqa: E402
    REQUIRED_TFVARS_KEYS,
    declared_variables,
    parse_tfvars,
    parse_variable_defaults,
)


def precondition_conditions(text: str) -> list[str]:
    """Condition expressions of every `precondition { ... }` block,
    whitespace-normalised. Scoped to precondition blocks only, so the
    check-block asserts (which also contain `condition =`) are not
    mistaken for preconditions."""
    import re

    conditions = []
    for body in re.findall(r"precondition\s*\{(.*?)\n\s*\}", text, re.DOTALL):
        m = re.search(r"condition\s*=\s*(.+)", body)
        if m:
            conditions.append(re.sub(r"\s+", "", m.group(1).strip()))
    return conditions


def run_hard_gate(root: Path | None = None) -> list[str]:
    root = root or Path(__file__).resolve().parent.parent
    problems: list[str] = []
    for env in ("dev", "test", "prod"):
        main_tf = root / "envs" / env / "main.tf"
        tfvars = root / "envs" / env / "terraform.tfvars.example"
        if not main_tf.is_file():
            problems.append(f"missing {main_tf}")
            continue
        if not tfvars.is_file():
            problems.append(f"missing {tfvars}")
            continue
        text = main_tf.read_text(encoding="utf-8")
        try:
            values = parse_tfvars(tfvars)
        except ValueError as exc:
            problems.append(f"{tfvars}: {exc}")
            continue
        defaults = parse_variable_defaults(text)
        declared = declared_variables(text)
        # Identity: the prod directory must really be prod, in both files.
        if values.get("env") != env:
            problems.append(
                f"{tfvars}: env={values.get('env')!r}, expected {env!r} "
                "(renaming the env must not bypass prod rules)")
        if defaults.get("env") != env:
            problems.append(
                f"{main_tf}: env default={defaults.get('env')!r}, "
                f"expected {env!r} (renaming the env must not bypass "
                "prod rules)")
        if values.get("prefix") != defaults.get("prefix"):
            problems.append(
                f"{main_tf}: prefix default {defaults.get('prefix')!r} "
                f"disagrees with real tfvars prefix "
                f"{values.get('prefix')!r}")
        # Variable rename: required keys must exist in tfvars and be
        # declared as variables in main.tf.
        missing_keys = [k for k in REQUIRED_TFVARS_KEYS if k not in values]
        if missing_keys:
            problems.append(
                f"{tfvars}: missing required keys: {', '.join(missing_keys)}")
        unknown_keys = sorted(set(values) - declared)
        if unknown_keys:
            problems.append(
                f"{tfvars}: keys not declared as variables: "
                + ", ".join(unknown_keys))
        if env != "prod":
            continue
        # Prod rules, checked on BOTH the tfvars and the defaults.
        for source, got in (("tfvars", values.get("deletion_protection")),
                            ("default", defaults.get("deletion_protection"))):
            if got is not True:
                problems.append(
                    "prod deletion_protection must be true, "
                    f"{source} has {got!r}")
        for source, got in (("tfvars", values.get("public_access")),
                            ("default", defaults.get("public_access"))):
            if got is not False:
                problems.append(
                    "prod public_access must be false, "
                    f"{source} has {got!r}")
        # The check block itself must still be there and constrain prod:
        # read the check block bodies, not the file as a whole, so
        # deleting the block (or emptying it) cannot hide behind a
        # variable declaration that merely mentions the same name.
        import re

        check_bodies = re.findall(
            r'check\s+"[^"]*"\s*\{(.*?)\n\}', text, re.DOTALL)
        if not check_bodies:
            problems.append(f"{main_tf}: check block deleted")
        elif not any("deletion_protection" in b and '"prod"' in b
                     for b in check_bodies):
            problems.append(
                f"{main_tf}: no check block constrains prod "
                "deletion_protection")
        # M17: hard Terraform preconditions, read from the .tf originals.
        # The prod outputs must carry one precondition per rule, each
        # referencing the real variable (bound from the real tfvars at
        # plan time) — env identity, deletion protection, public switch.
        conditions = precondition_conditions(text)
        for want, label in (
                ('var.env=="prod"', "prod environment identity"),
                ('var.deletion_protection==true', "prod deletion_protection"),
                ('var.public_access==false', "prod public_access")):
            if want not in conditions:
                problems.append(
                    f"{main_tf}: missing precondition for {label} "
                    f"(expected condition {want!r} in a precondition block)")
        # The stub resources must carry matching lifecycle preconditions
        # for the variables they actually receive.
        stub_wants = {
            "postgres": 'var.env!="prod"||var.deletion_protection==true',
            "security_group": 'var.env!="prod"||var.public_access==false',
            "loadbalancer": 'var.env!="prod"||var.public_access==false',
        }
        for mod, want in stub_wants.items():
            stub_tf = root / "modules" / mod / "main.tf"
            if not stub_tf.is_file():
                problems.append(f"missing {stub_tf}")
                continue
            stub_conditions = precondition_conditions(
                stub_tf.read_text(encoding="utf-8"))
            if want not in stub_conditions:
                problems.append(
                    f"{stub_tf}: missing lifecycle precondition "
                    f"(expected condition {want!r})")
    return problems


def main() -> int:
    problems = run_hard_gate()
    if problems:
        print("HARD GATE: FAIL")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("HARD GATE: PASS (prod rules enforced on real tfvars + "
          "variable defaults + check block + Terraform preconditions; "
          "env/variable rename cannot bypass)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
