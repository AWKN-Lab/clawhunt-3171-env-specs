# clawhunt-3171-env-specs

ClawHunt #3171（S2-INFRA-016）样品仓：会员空间平台开发、测试、生产三套环境的
规格差异与 tfvars 配置。全部数据均为虚构示例。

## 内容

- `envs/dev`、`envs/test`、`envs/prod`：三套环境 main.tf 组合代码（组合 network、
  security_group、postgres、redis、oss、kms、bastion、compute、loadbalancer 九个
  已有模块）与 `terraform.tfvars.example`。
- `docs/specs-diff.md`：规格差异表（数据库、Redis、节点数、备份、日志、告警 6 项）
  与验收原文逐字引用。
- `src/env_specs.py`：三环境规格唯一事实源（网段、规格、备份、日志、告警、命名规则）。
- `src/validate.py`：terraform validate 等价校验（本机无 terraform 二进制时使用；
  有 terraform 时直接跑 `terraform validate`，命令见下）。
- `scripts/check_envs.py`：守卫检查（网段不重叠、命名、prod 规则、规格值、差异表、校验）。
- `scripts/mutation_check.py`：变异自证（8 个变异均须被对应检查抓住）。
- `scripts/generate_samples.py`：生成 `data/sample_outputs/` 里的校验输出原文。
- `tests/test_env_specs.py`：pytest 测试，含 4 条验收标准测试与边界测试。

## 一键复跑

```bash
bash setup.sh
# 预期输出：SELFTEST: PASS
```

## terraform validate（有 terraform 二进制时）

```bash
cd envs/dev  && terraform init -backend=false && terraform validate
cd ../test && terraform init -backend=false && terraform validate
cd ../prod && terraform init -backend=false && terraform validate
# 三环境均应输出：Success! The configuration is valid.
```

等价校验（无 terraform 二进制时，本仓已用此法验证）：

```bash
python3 -m src.validate envs/dev envs/test envs/prod
```

## prod 删除保护负向验证

把 `envs/prod/terraform.tfvars.example` 里的 `deletion_protection` 改为 `false`
再跑校验，必须失败；失败输出原文见
`data/sample_outputs/validate-prod-deletion-protection-false.txt`。

## 生产接线点

- 九个模块的 `source` 指向 `../../modules/<name>`，由核心团队提供真实模块实现；
  本仓只做组合与配置，不改模块内部。
- 真实部署时把各 `terraform.tfvars.example` 复制为 `terraform.tfvars`，
  填入真实云账号、实例规格、RAM 子账号与告警群。
- 三套环境状态文件相互隔离（`terraform-{dev,test,prod}.tfstate`），回滚只需回退
  该环境目录的提交并重新 apply。
- 校验分两道：main.tf 里的 Terraform check 块 + `scripts/check_envs.py`（CI 脚本）。
