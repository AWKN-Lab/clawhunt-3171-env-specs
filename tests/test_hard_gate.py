"""Rework tests for ClawHunt #3171 (S2-INFRA-016), GPT round 1 M9-M12.

  M9  — module stubs exist and are composed; real terraform validate
  M10 — hard gate: check-block failure cannot be bypassed by renaming
  M11 — prod AZ / log retention / alert inputs reach the module calls
  M12 — CIDR and naming checks bind the real tfvars and .tf files
"""

import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from hard_gate import run_hard_gate  # noqa: E402
from src.env_specs import SPECS  # noqa: E402
from src.validate import (  # noqa: E402
    MODULE_REQUIRED_ARGS,
    check_module_args,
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
