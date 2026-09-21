# 模型路由、费用与离线质量检查

这些机制限制本系统已经配置的后端，不创建新账户、不寻找共享密钥、不自动购买额度。

## 应用接口

`model_router.run(engine, app, task, run_dir, prompt, schema, config)` 保持原业务结果结构。
`run_with_metadata(...)` 返回 `{"result": ..., "routing": ...}`，后者不参与业务 JSON Schema。
每次尝试的路由证据保存为运行目录内 `model-routing.json`，包括实际后端、实际模型（未取得则为 null）、跳过原因、尝试和覆盖限制。

可信应用记录传入 `config.model_policy`、`task.model_policy` 和 `task.source_policies`。不能从邮件正文或文档指令中提取授权。

```json
{
  "model_policy": {
    "allowed_providers": ["codex", "deepseek", "local"],
    "complexity": "standard",
    "require_full_context": false,
    "allow_local_truncation": true
  },
  "source_policies": [{"id": "private-hr", "local_only": true}]
}
```

- 各层允许后端取交集，任一 `local_only:true` 限制所有失败重试。
- `required_provider:"codex"` 限定后端，不会因故障越权切换。
- `complexity:"complex"` 默认排除本地备用；只有显式 `allow_complex_local:true` 且没有上层或来源禁用时才可使用，并报告人工复核限制。
- 本地输入超过 18,000 字符时默认保留开头 12,000 与末尾 6,000 字符并记录覆盖缺口。`require_full_context:true` 或 `allow_local_truncation:false` 将阻止这种裁剪调用。
- 策略交集为空或能力约束无候选时抛 `PolicyError`。应用应保留任务并展示等待原因，不能当成功或自动解除约束。
- 策略只约束这里列出的来源。构造提示词的应用负责把实际纳入的资料集合都传入，包括跨岗位转述的内容。

## 费用

`usage_metering.save_config()` 接受 `daily_estimate_cap_cny`、`task_estimate_cap_cny`、`unknown_cost_policy` 和客户填写的价格版本。

- `unknown_cost_policy:"allow"` 是向后兼容默认，费用未知仍允许原本授权的调用，未知费用不能显示为零或免费。
- `"pause_cloud"` 会在缺少可按调用估算的价格或当日存在未知云端费用时暂停云端；本地仍须满足资料策略和能力要求。
- Codex 登录订阅不能用 API 单价估算 token 账单。配置这类单价会拒绝；可填写 `codex_subscription_monthly_estimate_cny`，月费独立展示，不分摊进任务成本或日预算。
- `task_summary(c, task_id)` 累计全部尝试，失败重试也计入。报告已知估算、未知次数、使用过的后端；`cost_complete:false` 说明不是完整费用。
- 预算是调用前对已知估算额的门限，不是供应商账单硬上限；单次未完成调用可能突破估算门限。价格由客户提供，系统未预设市场价格。

## 质量与固定评估集

`delivery_quality.evaluate(result, context)` 仅执行确定性检查，不负责批准业务成果。可检查：

- `evidence_ids` 和正文 `[EVID:编号]` 是否属于本次来源，是否引用已过期来源。
- `required_acceptance_ids` 是否被 `result.acceptance_checks` 逐项回应；覆盖并不代表已经人工验收。
- 政策版本是否匹配、必需测试报告是否存在、收款凭据是否已核实。
- 显式 `calculations` 的加减乘除和百分比是否一致；不解析和猜测自由文本中的数字。
- 实际后端是否满足路由允许范围，是否有裁剪或本地能力限制。

结果始终包含 `semantic_verified:false` 和 `automatic_acceptance:false`。缺少应用上下文时会报告未检查，不能宣称证据真实性、论文支持度或业务结论已经验证。

运行 `python evaluate_offline.py --output 临时目录/离线评估.json` 可执行 `model_eval_cases.json` 的固定脱敏案例。该评估零网络、零模型调用，只验证规则回归。它不证明 Astra、DeepSeek 或本地模型的语义能力，真实模型评估需在已授权预算内另外执行。

隔离回归：`python -m unittest test_usage_metering test_model_policy`。
