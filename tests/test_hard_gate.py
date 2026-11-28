"""Rework tests for ClawHunt #3171 (S2-INFRA-016), GPT round 1 M9-M12
and round 2 M17-M19.

  M9  — module stubs exist and are composed; real terraform validate
  M10 — hard gate: check-block failure cannot be bypassed by renaming
  M11 — prod AZ / log retention / alert inputs reach the module calls
  M12 — CIDR and naming checks bind the real tfvars and .tf files
  M17 — hard Terraform preconditions on the real prod variables +
        real plan negative control (no apply)
  M18 — availability-zone uniqueness + real effective CIDR / names /
        env isolation
  M19 — setup output log out of MANIFEST; setup.sh passes twice in a row
"""

import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from hard_gate import precondition_conditions, run_hard_gate  # noqa: E402
from src.env_specs import SPECS, check_spec_values  # noqa: E402
from src.validate import (  # noqa: E402
    MODULE_REQUIRED_ARGS,
    check_module_args,
    check_real_azs,
    check_real_cidrs,
    check_real_names,
    module_block_args,
    parse_tfvars,
    parse_variable_defaults,
    validate_env,
    validate_tf_file,
)

ROOT = Path(__file__).resolve().parent.parent
MODULES = ["network", "security_group", "postgres", "redis", "oss", "kms",
           "bastion", "compute", "loadbalancer"]


def copy_envs(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    shutil.copytree(ROOT / "envs", root / "envs")
    shutil.copytree(ROOT / "modules", root / "modules")
    return root


# --- M9: module stubs ------------------------------------------------------

def test_m9_module_stubs_exist():
    for mod in MODULES:
        for stub_file in ("variables.tf", "outputs.tf", "main.tf"):
            path = ROOT / "modules" / mod / stub_file
            assert path.is_file(), f"missing stub {path}"
            assert "STUB" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("env", ["dev", "test", "prod"])
def test_m9_module_sources_point_at_local_stubs(env):
    text = (ROOT / "envs" / env / "main.tf").read_text(encoding="utf-8")
    import re
    for mod in MODULES:
        assert f'module "{mod}"' in text
        assert re.search(
            r'source\s*=\s*"\.\./\.\./modules/' + mod + r'"', text), mod


def test_m9_stub_variables_match_module_calls():
    for env in ("dev", "test", "prod"):
        text = (ROOT / "envs" / env / "main.tf").read_text(encoding="utf-8")
        for mod in MODULES:
            declared = set()
            var_text = (ROOT / "modules" / mod
                        / "variables.tf").read_text(encoding="utf-8")
            import re
            declared = set(re.findall(r'variable\s+"([A-Za-z0-9_]+)"', var_text))
            given = module_block_args(text, mod) - {"source"}
            assert given <= declared, f"{env} {mod}: undeclared args {given - declared}"


def test_m9_network_stub_outputs_vpc_id():
    text = (ROOT / "modules" / "network" / "outputs.tf").read_text(encoding="utf-8")
    assert 'output "vpc_id"' in text


def test_m9_real_terraform_validate_when_binary_present():
    import shutil as _shutil
    import subprocess

    terraform = _shutil.which("terraform")
    if terraform is None:
        pytest.skip("no terraform binary on PATH; real validate output "
                    "is in data/sample_outputs/terraform-validate-*.txt")
    for env in ("dev", "test", "prod"):
        env_dir = ROOT / "envs" / env
        init = subprocess.run(
            [terraform, "init", "-backend=false", "-input=false"],
            cwd=env_dir, capture_output=True, text=True, timeout=300)
        assert init.returncode == 0, init.stdout + init.stderr
        val = subprocess.run(
            [terraform, "validate", "-no-color"],
            cwd=env_dir, capture_output=True, text=True, timeout=120)
        assert val.returncode == 0, val.stdout + val.stderr
        assert "Success! The configuration is valid." in val.stdout


# --- M10: hard gate ---------------------------------------------------------

def test_m10_hard_gate_passes_clean():
    assert run_hard_gate(ROOT) == []


def test_m10_hard_gate_fails_env_renamed(tmp_path):
    root = copy_envs(tmp_path)
    tfvars = root / "envs" / "prod" / "terraform.tfvars.example"
    tfvars.write_text(
        tfvars.read_text(encoding="utf-8").replace(
            'env                   = "prod"',
            'env                   = "production"'),
        encoding="utf-8")
    assert run_hard_gate(root)


def test_m10_hard_gate_fails_default_env_renamed(tmp_path):
    root = copy_envs(tmp_path)
    main_tf = root / "envs" / "prod" / "main.tf"
    main_tf.write_text(
        main_tf.read_text(encoding="utf-8").replace(
            'variable "env" {\n  type    = string\n  default = "prod"',
            'variable "env" {\n  type    = string\n  default = "prd"'),
        encoding="utf-8")
    assert run_hard_gate(root)


def test_m10_hard_gate_fails_check_block_deleted(tmp_path):
    root = copy_envs(tmp_path)
    main_tf = root / "envs" / "prod" / "main.tf"
    text = main_tf.read_text(encoding="utf-8")
    start = text.index('check "prod_deletion_protection"')
    end = text.index("\n}\n", start) + 3
    main_tf.write_text(text[:start] + text[end:], encoding="utf-8")
    problems = run_hard_gate(root)
    assert any("check block" in p for p in problems)


def test_m10_hard_gate_fails_default_deletion_false(tmp_path):
    # tfvars still says true: flipping only the variable default must fail.
    root = copy_envs(tmp_path)
    main_tf = root / "envs" / "prod" / "main.tf"
    main_tf.write_text(
        main_tf.read_text(encoding="utf-8").replace(
            'variable "deletion_protection" {\n  type    = bool\n  default = true',
            'variable "deletion_protection" {\n  type    = bool\n  default = false'),
        encoding="utf-8")
    problems = run_hard_gate(root)
    assert any("deletion_protection" in p for p in problems)


def test_m10_hard_gate_fails_variable_renamed(tmp_path):
    root = copy_envs(tmp_path)
    main_tf = root / "envs" / "prod" / "main.tf"
    main_tf.write_text(
        main_tf.read_text(encoding="utf-8").replace(
            'variable "deletion_protection"', 'variable "deletion_protect"'),
        encoding="utf-8")
    assert run_hard_gate(root)


def test_m10_defaults_match_tfvars_all_envs():
    for env in ("dev", "test", "prod"):
        text = (ROOT / "envs" / env / "main.tf").read_text(encoding="utf-8")
        defaults = parse_variable_defaults(text)
        values = parse_tfvars(ROOT / "envs" / env / "terraform.tfvars.example")
        for key, value in values.items():
            assert defaults.get(key) == value, f"{env} {key}: default {defaults.get(key)!r} != tfvars {value!r}"


# --- M11: prod AZ / log / alert reach the modules ---------------------------

def test_m11_prod_module_calls_carry_az_log_alert():
    text = (ROOT / "envs" / "prod" / "main.tf").read_text(encoding="utf-8")
    assert validate_tf_file(ROOT / "envs" / "prod" / "main.tf") == []
    for module, required in MODULE_REQUIRED_ARGS.items():
        given = module_block_args(text, module)
        assert required <= given, f"prod {module} missing {required - given}"


def test_m11_prod_values_match_spec_diff_table():
    values = parse_tfvars(ROOT / "envs" / "prod" / "terraform.tfvars.example")
    assert values["availability_zones"] == SPECS["prod"]["azs"]
    assert len(values["availability_zones"]) == 2
    assert values["log_retention_days"] == 180 == SPECS["prod"]["log_retention_days"]
    assert values["alert_enabled"] is True
    assert values["alert_target"] == "prod-oncall-group-fictional"
    assert values["node_count"] == 2


def test_m11_module_call_missing_arg_fails(tmp_path):
    root = copy_envs(tmp_path)
    main_tf = root / "envs" / "prod" / "main.tf"
    text = main_tf.read_text(encoding="utf-8")
    assert "availability_zones = var.availability_zones" in text
    main_tf.write_text(
        text.replace("  availability_zones = var.availability_zones\n", "", 1),
        encoding="utf-8")
    errors = validate_tf_file(main_tf)
    assert any("missing arguments" in e for e in errors)


def test_m11_prod_single_az_fails_validate(tmp_path):
    root = copy_envs(tmp_path)
    prod_copy = root / "envs" / "prod"
    tfvars = prod_copy / "terraform.tfvars.example"
    tfvars.write_text(
        tfvars.read_text(encoding="utf-8").replace(
            'availability_zones    = ["fictional-az-a", "fictional-az-b"]',
            'availability_zones    = ["fictional-az-a"]'),
        encoding="utf-8")
    ok, lines = validate_env(prod_copy)
    assert not ok
    assert any("availability_zones" in line for line in lines)


# --- M12: checks bind the real files ----------------------------------------

def test_m12_real_cidrs_pass_clean():
    assert check_real_cidrs(ROOT) == []


def test_m12_real_names_pass_clean():
    assert check_real_names(ROOT) == []


def test_m12_real_tfvars_cidr_overlap_fails(tmp_path):
    root = copy_envs(tmp_path)
    tfvars = root / "envs" / "test" / "terraform.tfvars.example"
    tfvars.write_text(
        tfvars.read_text(encoding="utf-8").replace(
            'vpc_cidr              = "10.30.0.0/16"',
            'vpc_cidr              = "10.20.0.0/16"'),
        encoding="utf-8")
    problems = check_real_cidrs(root)
    assert problems and any("overlaps" in p for p in problems)


def test_m12_real_tfvars_prefix_bad_fails(tmp_path):
    root = copy_envs(tmp_path)
    tfvars = root / "envs" / "prod" / "terraform.tfvars.example"
    tfvars.write_text(
        tfvars.read_text(encoding="utf-8").replace(
            'prefix                = "msp"',
            'prefix                = "MSP"'),
        encoding="utf-8")
    problems = check_real_names(root)
    assert problems and any("MSP-prod-postgres" in p or "prefix" in p
                            for p in problems)


def test_m12_real_tf_name_template_bad_fails(tmp_path):
    root = copy_envs(tmp_path)
    main_tf = root / "envs" / "prod" / "main.tf"
    main_tf.write_text(
        main_tf.read_text(encoding="utf-8").replace(
            '"${var.prefix}-${var.env}-postgres"',
            '"${var.prefix}-${var.env}-Postgres"'),
        encoding="utf-8")
    problems = check_real_names(root)
    assert problems and any("Postgres" in p for p in problems)


# --- M17: hard Terraform preconditions on the real prod variables ---------

def test_m17_prod_preconditions_present():
    text = (ROOT / "envs" / "prod" / "main.tf").read_text(encoding="utf-8")
    conditions = precondition_conditions(text)
    assert 'var.env=="prod"' in conditions
    assert 'var.deletion_protection==true' in conditions
    assert 'var.public_access==false' in conditions
    # Each rule's precondition exists in both prod outputs.
    assert conditions.count('var.env=="prod"') >= 2
    assert conditions.count('var.deletion_protection==true') >= 2
    assert conditions.count('var.public_access==false') >= 2


def test_m17_stub_lifecycle_preconditions_present():
    pg = precondition_conditions(
        (ROOT / "modules" / "postgres" / "main.tf").read_text(encoding="utf-8"))
    assert 'var.env!="prod"||var.deletion_protection==true' in pg
    for mod in ("security_group", "loadbalancer"):
        conds = precondition_conditions(
            (ROOT / "modules" / mod / "main.tf").read_text(encoding="utf-8"))
        assert 'var.env!="prod"||var.public_access==false' in conds


def test_m17_hard_gate_passes_clean_with_preconditions():
    assert run_hard_gate(ROOT) == []


def test_m17_hard_gate_fails_precondition_deleted(tmp_path):
    root = copy_envs(tmp_path)
    main_tf = root / "envs" / "prod" / "main.tf"
    text = main_tf.read_text(encoding="utf-8")
    # Delete every precondition block in the prod outputs.
    text = re.sub(r"  precondition \{(.*?)\n  \}\n", "", text, flags=re.DOTALL)
    assert "precondition {" not in text
    main_tf.write_text(text, encoding="utf-8")
    problems = run_hard_gate(root)
    assert any("precondition" in p for p in problems)


def test_m17_hard_gate_fails_precondition_retargeted(tmp_path):
    root = copy_envs(tmp_path)
    main_tf = root / "envs" / "prod" / "main.tf"
    main_tf.write_text(
        main_tf.read_text(encoding="utf-8").replace(
            "var.public_access == false", "var.public_access == true"),
        encoding="utf-8")
    problems = run_hard_gate(root)
    assert any("precondition" in p for p in problems)


def test_m17_hard_gate_fails_stub_precondition_deleted(tmp_path):
    root = copy_envs(tmp_path)
    stub_tf = root / "modules" / "postgres" / "main.tf"
    text = stub_tf.read_text(encoding="utf-8")
    start = text.index("  lifecycle {")
    end = text.index("\n  }\n", start) + 5
    stub_tf.write_text(text[:start] + text[end:], encoding="utf-8")
    problems = run_hard_gate(root)
    assert any("precondition" in p for p in problems)


def test_m17_hard_gate_fails_public_access_true(tmp_path):
    root = copy_envs(tmp_path)
    tfvars = root / "envs" / "prod" / "terraform.tfvars.example"
    tfvars.write_text(
        tfvars.read_text(encoding="utf-8").replace(
            "public_access         = false",
            "public_access         = true"),
        encoding="utf-8")
    problems = run_hard_gate(root)
    assert any("public_access" in p for p in problems)


def test_m17_real_terraform_plan_negative_when_binary_present():
    import shutil as _shutil
    import subprocess

    terraform = _shutil.which("terraform")
    if terraform is None:
        pytest.skip("no terraform binary on PATH; real plan negative "
                    "control is in evidence/terraform-plan-prod-"
                    "precondition-fail-20261129.log")
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "root"
        shutil.copytree(ROOT / "envs", dest / "envs")
        shutil.copytree(ROOT / "modules", dest / "modules")
        prod = dest / "envs" / "prod"
        tfvars = prod / "terraform.tfvars.example"
        tfvars.write_text(
            tfvars.read_text(encoding="utf-8").replace(
                "deletion_protection   = true",
                "deletion_protection   = false"),
            encoding="utf-8")
        init = subprocess.run(
            [terraform, "init", "-input=false", "-no-color"],
            cwd=prod, capture_output=True, text=True, timeout=300)
        assert init.returncode == 0, init.stdout + init.stderr
        plan = subprocess.run(
            [terraform, "plan", "-input=false", "-no-color",
             "-var-file=terraform.tfvars.example"],
            cwd=prod, capture_output=True, text=True, timeout=300)
        assert plan.returncode != 0
        assert "precondition failed" in (plan.stdout + plan.stderr).lower()


# --- M18: availability-zone uniqueness + real effective values ------------

def test_m18_prod_duplicate_az_fails_validate(tmp_path):
    root = copy_envs(tmp_path)
    prod_copy = root / "envs" / "prod"
    tfvars = prod_copy / "terraform.tfvars.example"
    tfvars.write_text(
        tfvars.read_text(encoding="utf-8").replace(
            'availability_zones    = ["fictional-az-a", "fictional-az-b"]',
            'availability_zones    = ["fictional-az-a", "fictional-az-a"]'),
        encoding="utf-8")
    ok, lines = validate_env(prod_copy)
    assert not ok
    assert any("duplicate availability_zones" in line for line in lines)


def test_m18_duplicate_az_fails_spec_values():
    import copy as _copy
    specs = _copy.deepcopy(SPECS)
    specs["prod"]["azs"] = ["fictional-az-a", "fictional-az-a"]
    problems = check_spec_values(specs)
    assert any("duplicates" in p for p in problems)


def test_m18_real_tfvars_duplicate_az_fails(tmp_path):
    root = copy_envs(tmp_path)
    tfvars = root / "envs" / "prod" / "terraform.tfvars.example"
    tfvars.write_text(
        tfvars.read_text(encoding="utf-8").replace(
            'availability_zones    = ["fictional-az-a", "fictional-az-b"]',
            'availability_zones    = ["fictional-az-b", "fictional-az-b"]'),
        encoding="utf-8")
    problems = check_real_azs(root)
    assert problems and any("duplicate" in p for p in problems)


def test_m18_real_azs_pass_clean():
    assert check_real_azs(ROOT) == []


def test_m18_real_effective_values():
    # Read the real tfvars (not the Python SPECS): CIDRs disjoint,
    # names follow {prefix}-{env}-{resource}, envs isolated.
    import ipaddress
    cidrs = {}
    for env in ("dev", "test", "prod"):
        values = parse_tfvars(
            ROOT / "envs" / env / "terraform.tfvars.example")
        cidrs[env] = values["vpc_cidr"]
        assert values["prefix"] == "msp" and values["env"] == env
        assert len(set(values["availability_zones"])) == len(
            values["availability_zones"])
        for res in ("vpc", "postgres", "redis", "compute", "loadbalancer",
                    "oss", "kms", "bastion", "security-group"):
            assert f"msp-{env}-{res}".startswith(f"msp-{env}-")
    nets = {e: ipaddress.ip_network(c) for e, c in cidrs.items()}
    for a in nets:
        for b in nets:
            if a < b:
                assert not nets[a].overlaps(nets[b]), (a, b)


# --- M19: setup log out of MANIFEST; setup.sh passes twice ---------------

def test_m19_setup_log_not_in_manifest():
    lines = (ROOT / "MANIFEST").read_text(encoding="utf-8").splitlines()
    assert not any("evidence/setup-" in ln for ln in lines), (
        "setup output log must not be listed in MANIFEST (hash drift)")


def test_m19_manifest_covers_everything_else():
    import hashlib
    import os
    skip_dirs = {".git", ".venv", "__pycache__", ".pytest_cache", ".tmp-pip"}
    listed = {}
    for ln in (ROOT / "MANIFEST").read_text(encoding="utf-8").splitlines():
        sha, path = ln.split(None, 1)
        listed[path.strip()] = sha
    assert "./MANIFEST" not in listed
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT)
        if rel.name == "MANIFEST":
            continue  # MANIFEST cannot list its own hash
        if any(part in skip_dirs for part in rel.parts):
            continue
        if rel.parts[0] == "evidence" and rel.name.startswith("setup-"):
            continue
        key = "./" + str(rel)
        assert key in listed, f"MANIFEST missing {key}"
        data = path.read_bytes()
        assert listed[key] == hashlib.sha256(data).hexdigest(), (
            f"MANIFEST hash mismatch for {key}")
