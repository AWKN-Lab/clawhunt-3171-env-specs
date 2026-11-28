# 规格差异表（ClawHunt #3171，S2-INFRA-016）

三套环境：dev（开发）、test（测试）、prod（生产）。前缀 `msp`，资源名统一为
`{prefix}-{env}-{资源名}`，例如 `msp-prod-postgres`。网段、账号、群名均为虚构示例数据。

| 规格项 | dev | test | prod |
|---|---|---|---|
| 数据库 | 单机基础版（db.fictional-basic） | 主备小规格（db.fictional-small） | 主备高规格（db.fictional-large），删除保护开 |
| Redis | 单副本（1 副本） | 主备（2 副本） | 主备（2 副本） |
| 节点数 | 1 台 | 1 台 | 2 台跨可用区 |
| 备份 | 数据库备份保留 7 天 | 数据库备份保留 7 天 | 数据库备份保留 30 天 |
| 日志 | 日志保留 7 天 | 日志保留 30 天 | 日志保留 180 天 |
| 告警 | 告警通知关闭 | 告警通知发测试群 | 告警通知发值班群 |

## 验收原文（逐字引用）

1. 三个环境分别 terraform validate 通过（附输出）
2. 规格差异表覆盖数据库、Redis、节点数、备份、日志、告警 6 项
3. 把 prod 的 deletion_protection 改为 false 时校验失败（附输出）
4. 三套环境的 VPC 网段互不重叠，资源名均符合 {prefix}-{env}-{资源名}

## 环境对照

| 项目 | dev | test | prod |
|---|---|---|---|
| VPC 网段 | 10.20.0.0/16 | 10.30.0.0/16 | 10.40.0.0/16 |
| RAM 子账号 | ram-msp-dev-fictional | ram-msp-test-fictional | ram-msp-prod-fictional |
| 状态文件 | terraform-dev.tfstate | terraform-test.tfstate | terraform-prod.tfstate |
| deletion_protection | true | true | true（改 false 时校验失败） |
| 公网访问开关 | false | false | false |

## 校验输出

- 真实 `terraform validate` 输出（Terraform v1.5.7，三环境均通过）见
  `data/sample_outputs/terraform-validate-{dev,test,prod}.txt`。
- 等价校验输出见 `data/sample_outputs/validate-dev.txt`、
  `data/sample_outputs/validate-test.txt`、`data/sample_outputs/validate-prod.txt`。
- prod 改 `deletion_protection=false` 的失败输出见
  `data/sample_outputs/validate-prod-deletion-protection-false.txt`。

## 返工说明（M9–M12）

- M9：九个模块的独立模块桩在 `modules/<name>/`（各含 variables.tf、outputs.tf、
  main.tf，真实变量声明与输出，标注为桩）；生产模块尚未接入。真实
  `terraform validate` 已跑通，输出见上。
- M10：硬门禁 `scripts/hard_gate.py`，prod 违规时非零退出；直接读三份真实
  tfvars 与 main.tf 变量默认值、check 块，改 env 名、删 check 块、改变量名
  均绕不过（反例见变异 M9、M10 与测试 test_m10_*）。
- M11：prod 的 availability_zones（2 个）、日志保留 180 天、告警配置已作为
  真实模块输入传入 compute、postgres、redis、loadbalancer 调用；测试
  test_m11_* 断言调用含这些参数且值与本表一致。
- M12：CIDR 与资源命名检查绑定真实 tfvars 与 .tf 配置（check_real_cidrs、
  check_real_names）；改真实 tfvars 的 CIDR 为重叠值、改真实 .tf 的资源名
  前缀为不合规值后检查均失败（测试 test_m12_*）。

| 项目 | dev | test | prod |
|---|---|---|---|
| 可用区 | fictional-az-a（1 个） | fictional-az-a（1 个） | fictional-az-a、fictional-az-b（2 个） |
