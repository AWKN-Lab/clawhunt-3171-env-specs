"""Environment specs for ClawHunt #3171 (S2-INFRA-016).

Single source of truth for the three environments (dev / test / prod).
All values come from the task description; every name, account and
network segment here is fictional sample data.
"""

from __future__ import annotations

import copy
import ipaddress
import re

PREFIX = "msp"
ENVS = ["dev", "test", "prod"]

# The six items the spec-difference table must cover (AC 2).
SPEC_ITEMS = ["数据库", "Redis", "节点数", "备份", "日志", "告警"]

SPECS = {
    "dev": {
        "vpc_cidr": "10.20.0.0/16",
        "db_mode": "单机基础版",
        "db_instance": "db.fictional-basic",
        "db_ha": False,
        "deletion_protection": True,
        "public_access": False,
        "backup_retention_days": 7,
        "redis_mode": "单副本",
        "redis_replicas": 1,
        "nodes": 1,
        "azs": ["fictional-az-a"],
        "log_retention_days": 7,
        "alert": "关闭",
        "alert_target": "",
        "ram_account": "ram-msp-dev-fictional",
        "state_file": "terraform-dev.tfstate",
    },
    "test": {
        "vpc_cidr": "10.30.0.0/16",
        "db_mode": "主备小规格",
        "db_instance": "db.fictional-small",
        "db_ha": True,
        "deletion_protection": True,
        "public_access": False,
        "backup_retention_days": 7,
        "redis_mode": "主备",
        "redis_replicas": 2,
        "nodes": 1,
        "azs": ["fictional-az-a"],
        "log_retention_days": 30,
        "alert": "发测试群",
        "alert_target": "test-alert-group-fictional",
        "ram_account": "ram-msp-test-fictional",
        "state_file": "terraform-test.tfstate",
    },
    "prod": {
        "vpc_cidr": "10.40.0.0/16",
        "db_mode": "主备高规格",
        "db_instance": "db.fictional-large",
        "db_ha": True,
        "deletion_protection": True,
        "public_access": False,
        "backup_retention_days": 30,
        "redis_mode": "主备",
        "redis_replicas": 2,
        "nodes": 2,
        "azs": ["fictional-az-a", "fictional-az-b"],
        "log_retention_days": 180,
        "alert": "发值班群",
        "alert_target": "prod-oncall-group-fictional",
        "ram_account": "ram-msp-prod-fictional",
        "state_file": "terraform-prod.tfstate",
    },
}

# Resources whose names must follow {prefix}-{env}-{name} (AC 4).
RESOURCE_NAMES = [
    "vpc",
    "postgres",
    "redis",
    "compute",
    "loadbalancer",
    "oss",
    "kms",
    "bastion",
    "security-group",
]

_NAME_RE = re.compile(r"^[a-z0-9]+-(dev|test|prod)-[a-z0-9][a-z0-9-]*$")


def get_spec(env: str) -> dict:
    if env not in SPECS:
        raise ValueError(f"unknown env: {env!r}")
    return copy.deepcopy(SPECS[env])


def spec_diff_rows() -> list[dict]:
    """The six-row spec-difference table (AC 2)."""
    d, t, p = SPECS["dev"], SPECS["test"], SPECS["prod"]
    return [
        {
            "item": "数据库",
            "dev": f"{d['db_mode']}（{d['db_instance']}）",
            "test": f"{t['db_mode']}（{t['db_instance']}）",
            "prod": f"{p['db_mode']}（{p['db_instance']}），删除保护开",
        },
        {
            "item": "Redis",
            "dev": f"{d['redis_mode']}（{d['redis_replicas']} 副本）",
            "test": f"{t['redis_mode']}（{t['redis_replicas']} 副本）",
            "prod": f"{p['redis_mode']}（{p['redis_replicas']} 副本）",
        },
        {
            "item": "节点数",
            "dev": f"{d['nodes']} 台",
            "test": f"{t['nodes']} 台",
            "prod": f"{p['nodes']} 台跨可用区",
        },
        {
            "item": "备份",
            "dev": f"数据库备份保留 {d['backup_retention_days']} 天",
            "test": f"数据库备份保留 {t['backup_retention_days']} 天",
            "prod": f"数据库备份保留 {p['backup_retention_days']} 天",
        },
        {
            "item": "日志",
            "dev": f"日志保留 {d['log_retention_days']} 天",
            "test": f"日志保留 {t['log_retention_days']} 天",
            "prod": f"日志保留 {p['log_retention_days']} 天",
        },
        {
            "item": "告警",
            "dev": f"告警通知{d['alert']}",
            "test": f"告警通知{t['alert']}",
            "prod": f"告警通知{p['alert']}",
        },
    ]


def parse_cidr(cidr: str) -> ipaddress.IPv4Network:
    return ipaddress.ip_network(cidr, strict=True)


def cidr_overlap(a: str, b: str) -> bool:
    return parse_cidr(a).overlaps(parse_cidr(b))


def check_cidr_overlap(specs: dict | None = None) -> list[str]:
    """Return overlapping env pairs; empty list means AC 4 (CIDR part) holds."""
    specs = specs or SPECS
    problems = []
    envs = sorted(specs)
    for i in range(len(envs)):
        for j in range(i + 1, len(envs)):
            a, b = envs[i], envs[j]
            if cidr_overlap(specs[a]["vpc_cidr"], specs[b]["vpc_cidr"]):
                problems.append(
                    f"{a} {specs[a]['vpc_cidr']} overlaps {b} {specs[b]['vpc_cidr']}"
                )
    return problems


def resource_name(env: str, name: str, prefix: str = PREFIX) -> str:
    return f"{prefix}-{env}-{name}"


def check_resource_name(name: str, env: str, prefix: str = PREFIX) -> bool:
    """Name must be {prefix}-{env}-{name} (AC 4)."""
    if not _NAME_RE.match(name):
        return False
    return name.startswith(f"{prefix}-{env}-")


def check_all_resource_names(
    specs: dict | None = None, prefix: str = PREFIX
) -> list[str]:
    specs = specs or SPECS
    problems = []
    for env in ENVS:
        for res in RESOURCE_NAMES:
            name = resource_name(env, res, prefix)
            if not check_resource_name(name, env, prefix):
                problems.append(f"bad resource name: {name}")
    return problems


def validate_prod_rules(spec: dict, env: str = "prod") -> list[str]:
    """prod hard rules: deletion protection on, no public access switch on."""
    problems = []
    if env == "prod":
        if spec.get("deletion_protection") is not True:
            problems.append(
                "prod deletion_protection must be true, got "
                f"{spec.get('deletion_protection')!r}"
            )
        if spec.get("public_access") is not False:
            problems.append(
                "prod public_access must be false, got "
                f"{spec.get('public_access')!r}"
            )
    return problems


def check_spec_values(specs: dict | None = None) -> list[str]:
    """Cross-check every spec value against the task description."""
    specs = specs or SPECS
    problems = []
    expected = {
        "dev": {"backup_retention_days": 7, "log_retention_days": 7, "nodes": 1,
                "redis_replicas": 1, "vpc_cidr": "10.20.0.0/16"},
        "test": {"backup_retention_days": 7, "log_retention_days": 30, "nodes": 1,
                 "redis_replicas": 2, "vpc_cidr": "10.30.0.0/16"},
        "prod": {"backup_retention_days": 30, "log_retention_days": 180, "nodes": 2,
                 "redis_replicas": 2, "vpc_cidr": "10.40.0.0/16"},
    }
    for env, want in expected.items():
        for key, value in want.items():
            if specs[env].get(key) != value:
                problems.append(f"{env} {key}: expected {value!r}, got {specs[env].get(key)!r}")
    if len({specs[e]["ram_account"] for e in ENVS}) != 3:
        problems.append("RAM sub-accounts must differ per env")
    if len({specs[e]["state_file"] for e in ENVS}) != 3:
        problems.append("state files must differ per env")
    if specs["prod"].get("azs") is not None and len(specs["prod"]["azs"]) < 2:
        problems.append("prod nodes must span 2 availability zones")
    # M18: availability zones must be unique per env — a length-only
    # check lets ["fictional-az-a", "fictional-az-a"] pass as 2 zones.
    for env in ENVS:
        azs = specs[env].get("azs")
        if isinstance(azs, list) and len(set(azs)) != len(azs):
            problems.append(f"{env} availability_zones has duplicates: {azs!r}")
    return problems
