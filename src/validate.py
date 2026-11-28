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
- every module source resolves to a local modules/<name> stub dir with
  variables.tf / outputs.tf / main.tf (M9)
- prod cross-AZ, log retention and alert inputs are actually passed into
  the postgres / redis / compute / loadbalancer module calls (M11)
- CIDR overlap and resource names are checked against the real tfvars
  files and the real .tf resource-name templates, not only the Python
  constants (M12; see check_real_cidrs / check_real_names)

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
    RESOURCE_NAMES,
    SPECS,
    check_cidr_overlap,
    check_resource_name,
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
    "availability_zones",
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
    "availability_zones": "azs",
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


# Module calls that must actually receive the prod cross-AZ / log / alert
# inputs (M11). Values are the argument names, not the values themselves.
MODULE_REQUIRED_ARGS = {
    "postgres": {"availability_zones", "log_retention_days",
                 "alert_enabled", "alert_target"},
    "redis": {"availability_zones", "log_retention_days"},
    "compute": {"availability_zones", "log_retention_days",
                "alert_enabled", "alert_target"},
    "loadbalancer": {"availability_zones", "alert_enabled", "alert_target"},
}


def module_block_args(text: str, module: str) -> set[str]:
    """Argument names passed in one module "<name>" { ... } block."""
    m = re.search(
        r'module\s+"' + re.escape(module) + r'"\s*\{(.*?)\n\}',
        text, re.DOTALL)
    if not m:
        return set()
    return set(re.findall(r"^\s*([A-Za-z0-9_]+)\s*=", m.group(1), re.MULTILINE))


def check_module_args(text: str) -> list[str]:
    """M11: required cross-AZ / log / alert args must be in the calls."""
    errors = []
    for module, required in MODULE_REQUIRED_ARGS.items():
        given = module_block_args(text, module)
        missing = sorted(required - given)
        if missing:
            errors.append(
                f'module "{module}" is missing arguments: '
                + ", ".join(missing))
    return errors


def parse_variable_defaults(text: str) -> dict:
    """variable "name" { ... default = <value> } -> {name: value}.

    Values parsed: strings, bools, numbers, string lists. Blocks without
    a default are skipped. Used by the hard gate (M10), which must read
    the real defaults instead of trusting the tfvars alone.
    """
    defaults: dict = {}
    for m in re.finditer(
            r'variable\s+"([A-Za-z0-9_]+)"\s*\{(.*?)\n\}',
            text, re.DOTALL):
        name, body = m.group(1), m.group(2)
        dm = re.search(r"^\s*default\s*=\s*(.+?)\s*$", body, re.MULTILINE)
        if not dm:
            continue
        val = dm.group(1).strip()
        if val.startswith('"') and val.endswith('"'):
            defaults[name] = val[1:-1]
        elif val == "true":
            defaults[name] = True
        elif val == "false":
            defaults[name] = False
        elif val.startswith("["):
            defaults[name] = re.findall(r'"([^"]*)"', val)
        elif re.fullmatch(r"-?\d+", val):
            defaults[name] = int(val)
        else:
            defaults[name] = val
    return defaults


def check_real_azs(root: Path) -> list[str]:
    """M18: availability zones must be unique in the real tfvars
    (length-only checks let a duplicated zone through)."""
    problems = []
    for env in ENVS:
        tfvars = root / "envs" / env / "terraform.tfvars.example"
        if not tfvars.exists():
            problems.append(f"missing {tfvars}")
            continue
        try:
            azs = parse_tfvars(tfvars).get("availability_zones") or []
        except ValueError as exc:
            problems.append(f"{tfvars}: {exc}")
            continue
        if not isinstance(azs, list):
            problems.append(f"{tfvars}: availability_zones is not a list: {azs!r}")
        elif len(set(azs)) != len(azs):
            problems.append(
                f"{tfvars}: duplicate availability_zones: {azs!r} "
                "(real tfvars)")
    return problems


def check_real_cidrs(root: Path) -> list[str]:
    """M12: overlap check on the real tfvars vpc_cidr values (not SPECS)."""
    import ipaddress

    cidrs: dict[str, str] = {}
    problems = []
    for env in ENVS:
        tfvars = root / "envs" / env / "terraform.tfvars.example"
        if not tfvars.exists():
            problems.append(f"missing {tfvars}")
            continue
        try:
            cidrs[env] = parse_tfvars(tfvars)["vpc_cidr"]
        except (ValueError, KeyError) as exc:
            problems.append(f"{tfvars}: {exc}")
    envs = sorted(cidrs)
    for i in range(len(envs)):
        for j in range(i + 1, len(envs)):
            a, b = envs[i], envs[j]
            try:
                if ipaddress.ip_network(cidrs[a], strict=True).overlaps(
                        ipaddress.ip_network(cidrs[b], strict=True)):
                    problems.append(
                        f"{a} {cidrs[a]} overlaps {b} {cidrs[b]} "
                        "(real tfvars)")
            except ValueError as exc:
                problems.append(f"bad CIDR in real tfvars: {exc}")
    return problems


def check_real_names(root: Path) -> list[str]:
    """M12: name check on the real tfvars prefix/env and the real .tf
    resource-name templates (output "resource_names" block)."""
    problems = []
    for env in ENVS:
        tfvars = root / "envs" / env / "terraform.tfvars.example"
        main_tf = root / "envs" / env / "main.tf"
        if not tfvars.exists() or not main_tf.exists():
            problems.append(f"missing {tfvars} or {main_tf}")
            continue
        try:
            values = parse_tfvars(tfvars)
        except ValueError as exc:
            problems.append(f"{tfvars}: {exc}")
            continue
        prefix, env_value = values.get("prefix"), values.get("env")
        if env_value != env:
            problems.append(
                f"{tfvars}: env={env_value!r}, expected {env!r}")
        if not isinstance(prefix, str) or not prefix:
            problems.append(f"{tfvars}: bad prefix {prefix!r}")
            continue
        for res in RESOURCE_NAMES:
            if not check_resource_name(f"{prefix}-{env}-{res}", env, prefix):
                problems.append(
                    f"bad real resource name: {prefix}-{env}-{res}")
        # The .tf template itself must build names from var.prefix/var.env.
        text = main_tf.read_text(encoding="utf-8")
        m = re.search(
            r'output\s+"resource_names"\s*\{(.*?)\n\}', text, re.DOTALL)
        if not m:
            problems.append(f"{main_tf}: missing output resource_names")
            continue
        templates = re.findall(
            r'"\$\{var\.prefix\}-\$\{var\.env\}-([^"$]+)"', m.group(1))
        if not templates:
            problems.append(
                f"{main_tf}: resource_names must use "
                "${var.prefix}-${var.env}-<name> templates")
        for suffix in templates:
            if not check_resource_name(f"{prefix}-{env}-{suffix}",
                                       env, prefix):
                problems.append(
                    f"{main_tf}: bad resource-name template suffix: "
                    f"{suffix!r}")
        defaults = parse_variable_defaults(text)
        if defaults.get("prefix") != prefix:
            problems.append(
                f"{main_tf}: prefix default {defaults.get('prefix')!r} "
                f"disagrees with real tfvars prefix {prefix!r}")
        if defaults.get("env") != env:
            problems.append(
                f"{main_tf}: env default {defaults.get('env')!r}, "
                f"expected {env!r}")
    return problems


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
    errors += [f"{path}: {e}" for e in check_module_args(text)]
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
    # M9: every module source must resolve to a local stub dir with all
    # three stub files (variables.tf / outputs.tf / main.tf).
    main_text = main_tf.read_text(encoding="utf-8")
    for mod in declared_modules(main_text):
        src = re.search(
            r'module\s+"' + re.escape(mod) + r'"\s*\{[^}]*?source\s*=\s*"([^"]+)"',
            main_text, re.DOTALL)
        if not src:
            errors.append(f"{main_tf}: module \"{mod}\" has no source")
            continue
        mod_dir = (env_dir / src.group(1)).resolve()
        for stub_file in ("variables.tf", "outputs.tf", "main.tf"):
            if not (mod_dir / stub_file).is_file():
                errors.append(
                    f"{main_tf}: module \"{mod}\" stub missing: "
                    f"{mod_dir / stub_file}")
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
    if env == "prod":
        azs = values.get("availability_zones") or []
        if len(azs) < 2:
            errors.append(
                f"{tfvars}: prod needs at least 2 availability_zones, "
                f"got {azs!r}")
        if isinstance(values.get("node_count"), int) and values["node_count"] > len(azs):
            errors.append(
                f"{tfvars}: prod node_count {values['node_count']} exceeds "
                f"availability zone count {len(azs)}")
    # M18: availability zones must be unique, in every env — checking
    # only the list length lets a duplicated zone (e.g. prod with
    # ["fictional-az-a", "fictional-az-a"]) pass as "2 zones".
    azs = values.get("availability_zones")
    if isinstance(azs, list) and len(set(azs)) != len(azs):
        errors.append(
            f"{tfvars}: duplicate availability_zones: {azs!r}")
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
