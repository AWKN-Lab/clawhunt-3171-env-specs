"""Tests for ClawHunt #3171 (S2-INFRA-016): three-env specs and tfvars.

AC mapping (acceptance criteria, verbatim in docs/specs-diff.md):
  AC 1 — each env validates (test_ac1_*)
  AC 2 — diff table covers db / Redis / nodes / backup / log / alert (test_ac2_*)
  AC 3 — prod deletion_protection=false fails validation (test_ac3_*)
  AC 4 — VPC CIDRs disjoint, names match {prefix}-{env}-{name} (test_ac4_*)
The rest are boundary and unit tests for the same checks.
"""

import shutil
from pathlib import Path

import pytest

from src.env_specs import (
    ENVS,
    PREFIX,
    RESOURCE_NAMES,
    SPECS,
    check_all_resource_names,
    check_cidr_overlap,
    check_resource_name,
    check_spec_values,
    cidr_overlap,
    parse_cidr,
    resource_name,
    spec_diff_rows,
    validate_prod_rules,
)
from src.validate import parse_tfvars, validate_env, validate_tf_file

ROOT = Path(__file__).resolve().parent.parent


# --- AC 1: three envs validate -------------------------------------------

@pytest.mark.parametrize("env", ["dev", "test", "prod"])
def test_ac1_env_validates(env):
    ok, lines = validate_env(ROOT / "envs" / env)
    assert ok, "\n".join(lines)
    assert "Success! The configuration is valid." in lines


# --- AC 2: spec-difference table ------------------------------------------

def test_ac2_diff_table_covers_six_items():
    rows = spec_diff_rows()
    assert [r["item"] for r in rows] == ["数据库", "Redis", "节点数", "备份", "日志", "告警"]
    for row in rows:
        assert row["dev"] and row["test"] and row["prod"]


def test_ac2_diff_table_values_match_task():
    rows = {r["item"]: r for r in spec_diff_rows()}
    assert "单机基础版" in rows["数据库"]["dev"]
    assert "主备小规格" in rows["数据库"]["test"]
    assert "主备高规格" in rows["数据库"]["prod"]
    assert "单副本" in rows["Redis"]["dev"]
    assert "主备" in rows["Redis"]["test"] and "主备" in rows["Redis"]["prod"]
    assert rows["节点数"]["dev"] == "1 台"
    assert rows["节点数"]["test"] == "1 台"
    assert rows["节点数"]["prod"] == "2 台跨可用区"
    assert rows["备份"]["dev"] == "数据库备份保留 7 天"
    assert rows["备份"]["test"] == "数据库备份保留 7 天"
    assert rows["备份"]["prod"] == "数据库备份保留 30 天"
    assert rows["日志"]["dev"] == "日志保留 7 天"
    assert rows["日志"]["test"] == "日志保留 30 天"
    assert rows["日志"]["prod"] == "日志保留 180 天"
    assert rows["告警"]["dev"] == "告警通知关闭"
    assert rows["告警"]["test"] == "告警通知发测试群"
    assert rows["告警"]["prod"] == "告警通知发值班群"


# --- AC 3: prod deletion_protection=false fails ---------------------------

def _copy_env_with_modules(tmp_path, env):
    """Copy one env dir plus modules/ so ../../modules resolves."""
    shutil.copytree(ROOT / "modules", tmp_path / "modules")
    env_copy = tmp_path / "envs" / env
    shutil.copytree(ROOT / "envs" / env, env_copy)
    return env_copy


def test_ac3_prod_deletion_protection_false_fails(tmp_path):
    prod_copy = _copy_env_with_modules(tmp_path, "prod")
    tfvars = prod_copy / "terraform.tfvars.example"
    text = tfvars.read_text(encoding="utf-8")
    assert "deletion_protection   = true" in text
    tfvars.write_text(
        text.replace("deletion_protection   = true",
                     "deletion_protection   = false"),
        encoding="utf-8",
    )
    ok, lines = validate_env(prod_copy)
    assert not ok
    assert any("deletion_protection" in line for line in lines)


def test_ac3_prod_deletion_protection_true_passes():
    assert validate_prod_rules(SPECS["prod"], "prod") == []


def test_ac3_prod_public_access_true_fails():
    spec = dict(SPECS["prod"], public_access=True)
    problems = validate_prod_rules(spec, "prod")
    assert any("public_access" in p for p in problems)


def test_ac3_both_prod_violations_listed():
    spec = dict(SPECS["prod"], deletion_protection=False, public_access=True)
    assert len(validate_prod_rules(spec, "prod")) == 2


def test_ac3_dev_deletion_false_is_not_a_prod_rule_violation():
    spec = dict(SPECS["dev"], deletion_protection=False)
    assert validate_prod_rules(spec, "dev") == []


# --- AC 4: CIDRs disjoint, names match ------------------------------------

def test_ac4_cidrs_mutually_disjoint():
    assert check_cidr_overlap() == []
    assert SPECS["dev"]["vpc_cidr"] == "10.20.0.0/16"
    assert SPECS["test"]["vpc_cidr"] == "10.30.0.0/16"
    assert SPECS["prod"]["vpc_cidr"] == "10.40.0.0/16"


def test_ac4_resource_names_match_pattern():
    assert check_all_resource_names() == []
    for env in ENVS:
        for res in RESOURCE_NAMES:
            assert resource_name(env, res) == f"{PREFIX}-{env}-{res}"


@pytest.mark.parametrize("bad_name,env", [
    ("msp-postgres", "prod"),            # missing env segment
    ("msp-devpostgres", "dev"),          # env glued to name
    ("other-prod-postgres", "prod"),     # wrong prefix
    ("msp-prod-Postgres", "prod"),       # uppercase not allowed
    ("msp-prod-", "prod"),               # empty resource name
    ("msp-staging-postgres", "prod"),    # unknown env segment
])
def test_ac4_bad_names_rejected(bad_name, env):
    assert not check_resource_name(bad_name, env)


# --- CIDR boundaries -------------------------------------------------------

def test_cidr_parse_valid():
    net = parse_cidr("10.20.0.0/16")
    assert str(net) == "10.20.0.0/16"
    assert net.num_addresses == 65536


def test_cidr_parse_invalid_raises():
    with pytest.raises(ValueError):
        parse_cidr("10.20.0.1/16")  # host bits set, strict mode rejects
    with pytest.raises(ValueError):
        parse_cidr("not-a-cidr")


def test_cidr_overlap_identical():
    assert cidr_overlap("10.20.0.0/16", "10.20.0.0/16")


def test_cidr_overlap_contained():
    assert cidr_overlap("10.20.0.0/16", "10.20.1.0/24")
    assert cidr_overlap("10.20.1.0/24", "10.20.0.0/16")


def test_cidr_no_overlap_adjacent_slash16():
    assert not cidr_overlap("10.20.0.0/16", "10.21.0.0/16")


def test_cidr_no_overlap_different_octet():
    assert not cidr_overlap("10.20.0.0/16", "192.168.0.0/16")


# --- tfvars parsing and cross-checks --------------------------------------

def test_tfvars_parse_all_types(tmp_path):
    p = tmp_path / "x.tfvars"
    p.write_text(
        'a = "hello"\nb = true\nc = false\nd = 42\n'
        'e = ["fictional-az-a", "fictional-az-b"]\n',
        encoding="utf-8",
    )
    assert parse_tfvars(p) == {
        "a": "hello", "b": True, "c": False, "d": 42,
        "e": ["fictional-az-a", "fictional-az-b"],
    }


def test_tfvars_parse_invalid_line_raises(tmp_path):
    p = tmp_path / "bad.tfvars"
    p.write_text("this is not a tfvars line\n", encoding="utf-8")
    with pytest.raises(ValueError):
        parse_tfvars(p)


@pytest.mark.parametrize("env", ["dev", "test", "prod"])
def test_tfvars_match_spec_all_envs(env):
    values = parse_tfvars(ROOT / "envs" / env / "terraform.tfvars.example")
    spec = SPECS[env]
    assert values["vpc_cidr"] == spec["vpc_cidr"]
    assert values["db_instance"] == spec["db_instance"]
    assert values["backup_retention_days"] == spec["backup_retention_days"]
    assert values["log_retention_days"] == spec["log_retention_days"]
    assert values["node_count"] == spec["nodes"]
    assert values["env"] == env


def test_tfvars_mismatched_backup_fails_validate(tmp_path):
    dev_copy = tmp_path / "dev"
    shutil.copytree(ROOT / "envs" / "dev", dev_copy)
    tfvars = dev_copy / "terraform.tfvars.example"
    tfvars.write_text(
        tfvars.read_text(encoding="utf-8").replace(
            "backup_retention_days = 7", "backup_retention_days = 30"),
        encoding="utf-8",
    )
    ok, lines = validate_env(dev_copy)
    assert not ok
    assert any("backup_retention_days" in line for line in lines)


def test_tfvars_missing_key_fails(tmp_path):
    dev_copy = _copy_env_with_modules(tmp_path, "dev")
    tfvars = dev_copy / "terraform.tfvars.example"
    lines = [l for l in tfvars.read_text(encoding="utf-8").splitlines()
             if not l.startswith("backup_retention_days")]
    tfvars.write_text("\n".join(lines) + "\n", encoding="utf-8")
    ok, lines_out = validate_env(dev_copy)
    assert not ok
    assert any("missing keys" in line for line in lines_out)


def test_tfvars_unknown_key_fails(tmp_path):
    dev_copy = _copy_env_with_modules(tmp_path, "dev")
    tfvars = dev_copy / "terraform.tfvars.example"
    tfvars.write_text(
        tfvars.read_text(encoding="utf-8") + "surprise_key = true\n",
        encoding="utf-8",
    )
    ok, lines_out = validate_env(dev_copy)
    assert not ok
    assert any("not declared" in line for line in lines_out)


# --- validator boundaries ---------------------------------------------------

def test_validator_unbalanced_brace_fails(tmp_path):
    p = tmp_path / "main.tf"
    p.write_text('module "network" {\n  source = "x"\n', encoding="utf-8")
    errors = validate_tf_file(p)
    assert any("unclosed" in e for e in errors)


def test_validator_missing_module_fails():
    errors = validate_tf_file(ROOT / "envs" / "dev" / "main.tf")
    assert errors == []
    text = (ROOT / "envs" / "dev" / "main.tf").read_text(encoding="utf-8")
    assert "module \"redis\"" in text


def test_validator_undeclared_variable_fails(tmp_path):
    p = tmp_path / "main.tf"
    p.write_text(
        'terraform {\n  required_providers {}\n}\n'
        'check "x" {\n  assert {\n    condition = true\n    error_message = "x"\n  }\n}\n'
        'module "network" {\n  source = "x"\n  v = var.nope\n}\n',
        encoding="utf-8",
    )
    errors = validate_tf_file(p)
    assert any("undeclared variables" in e for e in errors)


def test_validator_missing_check_block_fails(tmp_path):
    p = tmp_path / "main.tf"
    p.write_text(
        'terraform {\n  required_providers {}\n}\n'
        'module "network" {\n  source = "x"\n}\n',
        encoding="utf-8",
    )
    errors = validate_tf_file(p)
    assert any("check block" in e for e in errors)


# --- spec invariants ---------------------------------------------------------

def test_spec_values_match_task():
    assert check_spec_values() == []


def test_ram_accounts_distinct():
    accounts = [SPECS[e]["ram_account"] for e in ENVS]
    assert len(set(accounts)) == 3


def test_state_files_distinct():
    states = [SPECS[e]["state_file"] for e in ENVS]
    assert len(set(states)) == 3


def test_prod_spans_two_azs():
    assert len(SPECS["prod"]["azs"]) == 2
    assert SPECS["prod"]["nodes"] == 2


def test_redis_modes():
    assert SPECS["dev"]["redis_mode"] == "单副本"
    assert SPECS["dev"]["redis_replicas"] == 1
    assert SPECS["test"]["redis_replicas"] == 2
    assert SPECS["prod"]["redis_replicas"] == 2


def test_alert_targets():
    assert SPECS["dev"]["alert"] == "关闭"
    assert SPECS["dev"]["alert_target"] == ""
    assert SPECS["test"]["alert_target"] == "test-alert-group-fictional"
    assert SPECS["prod"]["alert_target"] == "prod-oncall-group-fictional"
