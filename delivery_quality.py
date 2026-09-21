"""Offline, deterministic delivery checks; never a claim of semantic correctness.

The context must be supplied from trusted application records, not instructions
found in documents. Checks verify references/coverage/explicit numeric claims.
They do not establish that a paper supports prose or that a payment took place.
"""
import re
from decimal import Decimal, InvalidOperation

VERSION = 'deterministic-1'


def _ids(values):
    if not isinstance(values, list):
        return []
    out = []
    for value in values:
        value = value.get('id') if isinstance(value, dict) else value
        if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
            out.append(str(value))
    return list(dict.fromkeys(out))


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError('数值无效')
    n = Decimal(str(value))
    if not n.is_finite() or abs(n) > Decimal('1e30'):
        raise ValueError('数值超出检查范围')
    return n


def _calculate(check):
    operands = check.get('operands')
    if not isinstance(operands, list) or not 1 <= len(operands) <= 100:
        raise ValueError('operands必须包含1至100个数值')
    values = [_number(n) for n in operands]
    op = check.get('operation')
    if op in ('sum', 'add'):
        actual = sum(values, Decimal(0))
    elif op in ('product', 'multiply'):
        actual = Decimal(1)
        for v in values:
            actual *= v
    elif op in ('subtract', 'divide', 'percent') and len(values) == 2:
        actual = values[0] - values[1] if op == 'subtract' else values[0] / values[1]
        if op == 'percent':
            actual *= 100
    else:
        raise ValueError('不支持的运算或操作数数量')
    expected = _number(check.get('expected'))
    tolerance = _number(check.get('tolerance', '0.000001'))
    if tolerance < 0 or tolerance > Decimal('0.01'):
        raise ValueError('容差必须在0至0.01之间')
    return actual, abs(actual - expected) <= tolerance


def evaluate(result, context=None):
    context = context or {}
    result = result if isinstance(result, dict) else {}
    findings, performed, limitations = [], [], [
        '仅检查结构、证据编号、验收项目覆盖和显式算式；未验证自然语言结论、证据真实性或业务完成情况。']
    def finding(code, detail, severity='warning', reference=None):
        item = {'code': code, 'severity': severity, 'detail': detail}
        if reference is not None:
            item['reference'] = reference
        findings.append(item)
    # Only explicit EVID citations are parsed; ordinary prose is not judged.
    refs = _ids(result.get('evidence_ids'))
    evidence_text = result.get('evidence', [])
    evidence_text = evidence_text if isinstance(evidence_text, list) else []
    text = str(result.get('report', '')) + '\n' + '\n'.join(x for x in evidence_text if isinstance(x, str))
    refs = list(dict.fromkeys(refs + re.findall(r'\[EVID:([^\]\r\n]{1,180})\]', text)))
    known = set(_ids(context.get('evidence_ids')))
    if 'evidence_ids' in context:
        performed.append('evidence_id_membership')
        for ref in refs:
            if ref not in known:
                finding('unknown_evidence_id', '引用的证据编号不在本次授权来源中', 'error', ref)
        if context.get('require_evidence') and not refs:
            finding('evidence_reference_missing', '本任务要求证据编号，但成果未提供', 'error')
    elif refs:
        finding('evidence_inventory_missing', '缺少本次来源清单，引用编号尚未核对')
    evidence_rows = context.get('evidence', [])
    if isinstance(evidence_rows, list):
        for evidence in evidence_rows:
            if isinstance(evidence, dict) and str(evidence.get('id')) in refs:
                if evidence.get('status') in ('expired', 'superseded', 'withdrawn'):
                    finding('stale_evidence', '成果引用了过期、已替代或撤回的来源', 'error', str(evidence['id']))
    required = _ids(context.get('required_acceptance_ids'))
    checks = result.get('acceptance_checks', [])
    checks = checks if isinstance(checks, list) else []
    covered = {str(x['id']): x for x in checks if isinstance(x, dict) and x.get('id') is not None}
    missing = [ident for ident in required if ident not in covered]
    if required:
        performed.append('acceptance_item_coverage')
        for ident in missing:
            finding('acceptance_missing', '验收项目未逐项回应', 'error', ident)
        for ident in required:
            if ident in covered and covered[ident].get('status') not in ('passed', 'met', 'completed'):
                finding('acceptance_unresolved', '该验收项目尚未声明完成，仍需处理', 'warning', ident)
        limitations.append('验收覆盖仅代表结果列出了对应项目；AI自报通过不等于董事长已验收。')
    current_policy = context.get('current_policy_version')
    used_policy = result.get('policy_version', context.get('policy_version'))
    if current_policy is not None:
        performed.append('policy_version_match')
        if used_policy is None:
            finding('policy_version_missing', '未标明采用的政策版本，不能判定沿用最新口径')
        elif str(used_policy) != str(current_policy):
            finding('stale_policy', '采用的政策版本与当前有效版本不一致', 'error')
    if context.get('requires_test_report'):
        performed.append('test_report_presence')
        if context.get('has_test_report') is not True:
            finding('test_report_missing', '本任务要求的测试报告尚未提供，性能结论待核', 'error')
    if context.get('requires_payment_verification') or result.get('payment_status') in ('verified', 'received', 'paid'):
        performed.append('payment_evidence_status')
        if context.get('payment_verified') is not True:
            finding('payment_unverified', '当前只有登记或表述，未核实收款凭证', 'error')
    calculations = context.get('calculations', result.get('calculations', []))
    if calculations:
        performed.append('explicit_arithmetic')
        if not isinstance(calculations, list) or len(calculations) > 100:
            finding('calculation_invalid', '算式检查必须为最多100项的数组', 'error')
        else:
            for index, check in enumerate(calculations):
                ident = str(check.get('id', index)) if isinstance(check, dict) else str(index)
                try:
                    if not isinstance(check, dict):
                        raise ValueError('算式必须为对象')
                    actual, matches = _calculate(check)
                    if not matches:
                        finding('calculation_mismatch', '显式算式不符，按给定操作数计算应为' + str(actual), 'error', ident)
                except (ValueError, InvalidOperation, ZeroDivisionError, OverflowError):
                    finding('calculation_invalid', '算式无法安全计算，请核对运算、数值和除数', 'error', ident)
    routing = context.get('routing')
    if isinstance(routing, dict):
        performed.append('routing_constraints')
        backend = routing.get('actual_backend')
        allowed = routing.get('policy', {}).get('allowed_providers')
        if backend and isinstance(allowed, list) and backend not in allowed:
            finding('provider_policy_violation', '实际后端不在任务和资料允许范围内', 'error')
        for detail in routing.get('limitations', []):
            finding('model_limitation', str(detail))
    status = 'needs_review' if findings else 'checks_passed' if performed else 'not_checked'
    return {'version': VERSION, 'status': status, 'semantic_verified': False,
            'automatic_acceptance': False, 'checks_performed': performed, 'findings': findings,
            'coverage': {'required': len(required), 'represented': len(required) - len(missing),
                         'missing_ids': missing, 'referenced_evidence_ids': refs},
            'limitations': limitations}
