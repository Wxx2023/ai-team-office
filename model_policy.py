"""Deterministic routing constraints supplied by trusted application metadata.

Document text cannot grant permission. A task can narrow, never widen, the
application or source policies. No network calls or model discovery happen here.
"""
PROVIDERS = ('deepseek', 'codex', 'local')
LOCAL_INPUT_LIMIT = 18000


class PolicyError(RuntimeError):
    pass


def _policy(value, label):
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PolicyError(label + '必须为对象，已停止调用')
    out = dict(value)
    if 'allowed_providers' in out:
        allowed = out['allowed_providers']
        if not isinstance(allowed, list) or any(p not in PROVIDERS for p in allowed):
            raise PolicyError(label + '包含无效供应商，已停止调用')
    for key in ('local_only', 'require_full_context', 'allow_local_truncation', 'allow_complex_local'):
        if key in out and not isinstance(out[key], bool):
            raise PolicyError(label + '的' + key + '必须为布尔值')
    if 'complexity' in out and out['complexity'] not in ('standard', 'complex'):
        raise PolicyError(label + '的任务复杂度无效')
    if 'required_provider' in out and out['required_provider'] not in PROVIDERS:
        raise PolicyError(label + '的指定后端无效')
    return out


def resolve(task=None, config=None):
    task, config = dict(task or {}), dict(config or {})
    policies = [_policy(config.get('model_policy'), '全局模型策略'),
                _policy(task.get('model_policy'), '任务模型策略')]
    sources = task.get('source_policies', [])
    if not isinstance(sources, list):
        raise PolicyError('资料模型策略必须为数组')
    policies += [_policy(v, '资料模型策略') for v in sources]
    allowed = set(PROVIDERS)
    for p in policies:
        if 'allowed_providers' in p:
            allowed.intersection_update(p['allowed_providers'])
        if p.get('local_only'):
            allowed.intersection_update({'local'})
        if p.get('required_provider'):
            allowed.intersection_update({p['required_provider']})
    # Denial at any level wins; opt-ins must not defeat a source restriction.
    complex_task = any(p.get('complexity') == 'complex' for p in policies)
    complex_values = [p['allow_complex_local'] for p in policies if 'allow_complex_local' in p]
    truncation_values = [p['allow_local_truncation'] for p in policies if 'allow_local_truncation' in p]
    return {'allowed_providers': [p for p in PROVIDERS if p in allowed],
            'local_only': allowed == {'local'},
            'complexity': 'complex' if complex_task else 'standard',
            'allow_complex_local': bool(complex_values) and all(complex_values),
            'require_full_context': any(p.get('require_full_context') for p in policies),
            'allow_local_truncation': all(truncation_values),
            'source_ids': [str(p.get('id'))[:180] for p in policies[2:] if p.get('id') is not None]}


def assess(provider, policy, prompt_chars=0):
    if provider not in policy['allowed_providers']:
        return {'allowed': False, 'reason': '任务和资料授权范围不允许此后端', 'limitations': []}
    limitations = []
    if provider == 'local':
        if policy['complexity'] == 'complex' and not policy['allow_complex_local']:
            return {'allowed': False, 'reason': '复杂任务未批准由本地备用模型完成，等待适合的已授权后端', 'limitations': []}
        if policy['complexity'] == 'complex':
            limitations.append('本地模型承接复杂任务；能力未经本次调用证明，成果需要人工复核')
        if prompt_chars > LOCAL_INPUT_LIMIT:
            if policy['require_full_context'] or not policy['allow_local_truncation']:
                return {'allowed': False, 'reason': '完整资料要求与本地输入上限冲突，未裁剪或发送资料', 'limitations': []}
            limitations.append('本地输入超过18000字符，保留前12000和后6000字符；中段资料未覆盖')
        limitations.append('本地输出长度受限，生成成功不代表业务结论正确')
    return {'allowed': True, 'reason': '', 'limitations': limitations}


def plan(order, task=None, config=None, prompt_chars=0):
    policy = resolve(task, config)
    candidates, skipped = [], []
    for provider in dict.fromkeys(order):
        check = assess(provider, policy, prompt_chars)
        if check['allowed']:
            candidates.append(provider)
        else:
            skipped.append({'provider': provider, 'reason': check['reason']})
    return {'policy': policy, 'candidates': candidates, 'skipped': skipped}
