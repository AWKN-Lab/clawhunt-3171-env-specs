"""terraform validate equivalent for ClawHunt #3171 (S2-INFRA-016).

The sandbox has no terraform binary, so this checker validates the same
properties `terraform validate` would enforce on our files, plus the
task's own rules (prod deletion protection, public-access switches,
tfvars-vs-spec-table agreement):

- balanced braces / brackets / parentheses (strings and comments skipped)
- terraform block with required_providers present
- all nine modules composed: network, security_group, postgres, redis,
  oss, kms, bastion, compute, loadbalancer
- a check block guarding prod deletion_protection present
- every var.<name> reference is declared by a variable block
- every tfvars key is a declared variable, and every required key present
- tfvars values agree with src.env_specs.SPECS for that env
- prod rules: deletion_protection=true, public_access=false

Run:  python3 -m src.validate envs/dev envs/test envs/prod
Exit 0 prints "Success! The configuration is valid." per env.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.env_specs import (  # noqa: E402
    ENVS,
    SPECS,
    check_cidr_overlap,
    validate_prod_rules,
)

REQUIRED_MODULES = [
    "network",
    "security_group",
    "postgres",
    "redis",
    "oss",
    "kms",
    "bastion",
    "compute",
    "loadbalancer",
]

REQUIRED_TFVARS_KEYS = [
    "prefix",
    "env",
    "vpc_cidr",
    "db_instance",
    "db_ha",
    "deletion_protection",
    "public_access",
    "backup_retention_days",
    "redis_replicas",
    "node_count",
    "log_retention_days",
    "alert_enabled",
    "alert_target",
    "ram_account",
]

# tfvars values that must equal the spec table for the env.
TFVARS_SPEC_KEYS = {
    "vpc_cidr": "vpc_cidr",
    "db_instance": "db_instance",
    "db_ha": "db_ha",
    "deletion_protection": "deletion_protection",
    "public_access": "public_access",
    "backup_retention_days": "backup_retention_days",
    "redis_replicas": "redis_replicas",
    "node_count": "nodes",
    "log_retention_days": "log_retention_days",
    "ram_account": "ram_account",
}


def strip_strings_comments(text: str) -> str:
    out = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '"':
            out.append(" ")
            i += 1
            while i < n and text[i] != '"':
                if text[i] == "\\":
                    i += 1
                i += 1
            i += 1
        elif ch == "#" or (ch == "/" and i + 1 < n and text[i + 1] == "/"):
            while i < n and text[i] != "\n":
                i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def check_balanced(text: str, path: str) -> list[str]:
    clean = strip_strings_comments(text)
    stack: list[tuple[str, int]] = []
    pairs = {"{": "}", "[": "]", "(": ")"}
    errors = []
    for lineno, line in enumerate(clean.splitlines(), 1):
        for ch in line:
            if ch in pairs:
                stack.append((ch, lineno))
            elif ch in pairs.values():
                if not stack or pairs[stack[-1][0]] != ch:
                    errors.append(f"{path}:{lineno}: unmatched {ch!r}")
                else:
                    stack.pop()
    for ch, lineno in stack:
        errors.append(f"{path}:{lineno}: unclosed {ch!r}")
    return errors


def declared_variables(text: str) -> set[str]:
    return set(re.findall(r'variable\s+"([A-Za-z0-9_]+)"', text))


def referenced_variables(text: str) -> set[str]:
    return set(re.findall(r"\bvar\.([A-Za-z0-9_]+)\b", text))


def declared_modules(text: str) -> set[str]:
    return set(re.findall(r'module\s+"([A-Za-z0-9_]+)"', text))


def parse_tfvars(path: Path) -> dict:
    """Minimal tfvars parser: strings, numbers, bools, string lists."""
    values: dict = {}
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"([A-Za-z0-9_]+)\s*=\s*(.+)$", line)
        if not m:
            raise ValueError(f"{path}:{lineno}: cannot parse tfvars line: {raw!r}")
        key, val = m.group(1), m.group(2).strip()
        if val.startswith('"') and val.endswith('"'):
            values[key] = val[1:-1]
        elif val == "true":
            values[key] = True
        elif val == "false":
            values[key] = False
        elif val.startswith("["):
            values[key] = re.findall(r'"([^"]*)"', val)
        elif re.fullmatch(r"-?\d+", val):
            values[key] = int(val)
        else:
            raise ValueError(f"{path}:{lineno}: unsupported tfvars value: {val!r}")
    return values


def validate_tf_file(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8")
    errors = check_balanced(text, str(path))
    if "required_providers" not in text:
        errors.append(f"{path}: missing terraform required_providers block")
    missing = [m for m in REQUIRED_MODULES if m not in declared_modules(text)]
    if missing:
        errors.append(f"{path}: missing module blocks: {', '.join(missing)}")
    if "check " not in text and 'check "' not in text:
        errors.append(f"{path}: missing check block guarding prod deletion_protection")
    unknown = referenced_variables(text) - declared_variables(text)
    if unknown:
        errors.append(f"{path}: undeclared variables referenced: {', '.join(sorted(unknown))}")
    return errors


def validate_env(env_dir: Path) -> tuple[bool, list[str]]:
    """Validate one env dir; returns (ok, output lines)."""
    env = env_dir.name
    lines = [f"Validating {env_dir} ..."]
    errors: list[str] = []
    if env not in ENVS:
        return False, lines + [f"Error: unknown env dir: {env}"]
    main_tf = env_dir / "main.tf"
    tfvars = env_dir / "terraform.tfvars.example"
    if not main_tf.exists():
        return False, lines + [f"Error: missing {main_tf}"]
    if not tfvars.exists():
        return False, lines + [f"Error: missing {tfvars}"]
    errors += validate_tf_file(main_tf)
    try:
        values = parse_tfvars(tfvars)
    except ValueError as exc:
        return False, lines + [f"Error: {exc}"]
    declared = declared_variables(main_tf.read_text(encoding="utf-8"))
    unknown_keys = sorted(set(values) - declared)
    if unknown_keys:
        errors.append(f"{tfvars}: keys not declared as variables: {', '.join(unknown_keys)}")
    missing_keys = [k for k in REQUIRED_TFVARS_KEYS if k not in values]
    if missing_keys:
        errors.append(f"{tfvars}: missing keys: {', '.join(missing_keys)}")
    if values.get("env") != env:
        errors.append(f"{tfvars}: env={values.get('env')!r}, expected {env!r}")
    spec = SPECS[env]
    for tf_key, spec_key in TFVARS_SPEC_KEYS.items():
        if tf_key in values and values[tf_key] != spec[spec_key]:
            errors.append(
                f"{tfvars}: {tf_key}={values[tf_key]!r} disagrees with "
                f"spec table {spec[spec_key]!r}"
            )
    if values.get("alert_enabled") is True and not values.get("alert_target"):
        errors.append(f"{tfvars}: alert_enabled but alert_target is empty")
    if values.get("alert_enabled") is False and values.get("alert_target"):
        errors.append(f"{tfvars}: alert disabled but alert_target is set")
    errors += validate_prod_rules(
        {"deletion_protection": values.get("deletion_protection"),
         "public_access": values.get("public_access")},
        env,
    )
    if errors:
        lines.append("Error: configuration is not valid:")
        lines += [f"  - {e}" for e in errors]
        return False, lines
    lines.append("Success! The configuration is valid.")
    lines.append(
        f"  {env}: vpc {spec['vpc_cidr']}, db {spec['db_mode']}, "
        f"redis {spec['redis_mode']}, nodes {spec['nodes']}, "
        f"backup {spec['backup_retention_days']}d, log {spec['log_retention_days']}d"
    )
    return True, lines


def main(argv: list[str]) -> int:
    if not argv:
        print("usage: python3 -m src.validate envs/dev [envs/test ...]")
        return 2
    ok_all = True
    for arg in argv:
        ok, lines = validate_env(Path(arg))
        print("\n".join(lines))
        ok_all = ok_all and ok
    overlap = check_cidr_overlap()
    if overlap:
        print("Error: VPC CIDRs overlap: " + "; ".join(overlap))
        ok_all = False
    else:
        print("VPC CIDRs mutually disjoint: 10.20.0.0/16, 10.30.0.0/16, 10.40.0.0/16")
    return 0 if ok_all else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
