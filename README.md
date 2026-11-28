# clawhunt-3171-env-specs

ClawHunt #3171（S2-INFRA-016）样品仓：会员空间平台开发、测试、生产三套环境的
规格差异与 tfvars 配置。全部数据均为虚构示例。

## 内容

— `envs/dev`、`envs/test`、`envs/prod`：三套环境 main.tf 组合代码（组合 network、
  security_group、postgres、redis、oss、kms、bastion、compute、loadbalancer 九个
  模块）与 `terraform.tfvars.example`。prod 的跨可用区、日志保留、告警配置已
  作为真实模块输入传入 compute、postgres、redis、loadbalancer 四个模块调用。
- `modules/<name>`：九个模块的独立模块桩（每个含 variables.tf、outputs.tf、
  main.tf，真实变量声明与输出，明确标注为桩；生产模块尚未接入）。
- `scripts/hard_gate.py`：硬门禁（M10）。Terraform check 块失败只产生警告，
  本脚本在 prod 规则违规时以非零退出码失败；直接读三份真实 tfvars 与
  main.tf 变量默认值、check 块，改 env 名或改变量名绕不过。M17 再加
  Terraform 原生 precondition：prod 输出块的三条 precondition（环境身份、
  删除保护、公网开关）与 postgres / security_group / loadbalancer 桩资源
  的 lifecycle precondition，硬门禁读 precondition 原文核对；真实
  `terraform plan` 负控见 evidence/terraform-plan-prod-precondition-fail-20261129.log
  （反例 plan 退出码非零，无 apply）。
- `docs/specs-diff.md`：规格差异表（数据库、Redis、节点数、备份、日志、告警 6 项）
  与验收原文逐字引用。
- `src/env_specs.py`：三环境规格唯一事实源（网段、规格、备份、日志、告警、命名规则）。
- `src/validate.py`：terraform validate 等价校验（本机无 terraform 二进制时使用；
  有 terraform 时直接跑 `terraform validate`，命令见下）。
— `scripts/check_envs.py`：守卫检查（网段不重叠、命名、prod 规则、规格值、差异表、
  校验、硬门禁、真实 tfvars 的 CIDR 与命名）。
- `data/sample_outputs/terraform-validate-{dev,test,prod}.txt`：真实
  `terraform validate` 输出（Terraform v1.5.7，三环境均通过）。
- `scripts/mutation_check.py`：变异自证（14 个变异均须被对应检查抓住）。
- `scripts/generate_samples.py`：生成 `data/sample_outputs/` 里的校验输出原文。
- MANIFEST：校验除 setup 输出日志外的全部文件；setup 输出日志（evidence/setup-*.log）
  每次运行都会重写，不列入 MANIFEST，否则重复运行哈希漂移（M19）。
- `tests/test_env_specs.py`：pytest 测试，含 4 条验收标准测试与边界测试。

## 一键复跑

```bash
bash setup.sh
# 预期输出：SELFTEST: PASS
```

## terraform validate（真实输出已有）

真实 `terraform validate` 已跑通（Terraform v1.5.7，本机下载安装后跑
`terraform init -backend=false && terraform validate`）：三环境均输出
`Success! The configuration is valid.`，输出原文见
`data/sample_outputs/terraform-validate-{dev,test,prod}.txt`。复跑命令：

```bash
cd envs/dev  && terraform init -backend=false && terraform validate
cd ../test && terraform init -backend=false && terraform validate
cd ../prod && terraform init -backend=false && terraform validate
# 三环境均应输出：Success! The configuration is valid.
```

等价校验（无 terraform 二进制时使用；本仓同样用此法验证过）：

```bash
python3 -m src.validate envs/dev envs/test envs/prod
```

## prod 删除保护负向验证

把 `envs/prod/terraform.tfvars.example` 里的 `deletion_protection` 改为 `false`
再跑校验，必须失败；失败输出原文见
`data/sample_outputs/validate-prod-deletion-protection-false.txt`。

## 生产接线点

- 九个模块的 `source` 指向本地 `modules/<name>` 模块桩（STUB：最小可用的
  variables.tf、outputs.tf、main.tf，真实变量声明与输出）；生产模块尚未接入，
  接入时用真实模块实现替换桩目录，不改 envs 组合代码的模块调用。
- 校验分三道：main.tf 里的 Terraform check 块 + `scripts/check_envs.py`（CI 脚本）
  + `scripts/hard_gate.py`（硬门禁，prod 违规时非零退出；check 块只产生警告，
  不能单独作为阻断机制）。
- 真实部署时把各 `terraform.tfvars.example` 复制为 `terraform.tfvars`，
  填入真实云账号、实例规格、RAM 子账号与告警群。
- 三套环境状态文件相互隔离（`terraform-{dev,test,prod}.tfstate`），回滚只需回退
  该环境目录的提交并重新 apply。
