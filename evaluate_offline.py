"""Run a fixed synthetic policy/quality regression set. No accounts or model calls.

Usage: python evaluate_offline.py [--output report.json]
This validates deterministic guard behaviour, not the quality of any LLM.
"""
import argparse
import json
from pathlib import Path
import delivery_quality
import model_policy


def run_cases(path=None):
    source = Path(path) if path else Path(__file__).with_name('model_eval_cases.json')
    data = json.loads(source.read_text('utf-8'))
    cases = data.get('cases', [])
    if not isinstance(cases, list) or not cases:
        raise ValueError('评估集不能为空')
    results = []
    for case in cases:
        if case['kind'] == 'quality':
            result = delivery_quality.evaluate(case['result'], case['context'])
            actual = sorted({f['code'] for f in result['findings']})
            expected = sorted(case['expected_findings'])
        elif case['kind'] == 'routing':
            result = model_policy.plan(case['order'], case['task'], case['config'], case['prompt_chars'])
            actual, expected = result['candidates'], case['expected_candidates']
        else:
            raise ValueError('未知评估类型：' + str(case.get('kind')))
        results.append({'id': case['id'], 'passed': actual == expected, 'actual': actual, 'expected': expected})
    return {'version': data['version'], 'passed': all(r['passed'] for r in results),
            'case_count': len(results), 'passed_count': sum(r['passed'] for r in results),
            'network_calls': 0, 'model_calls': 0, 'semantic_verified': False,
            'scope': '固定脱敏案例的确定性规则回归；不能据此宣称模型能够完成复杂业务。', 'cases': results}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = run_cases()
    content = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding='utf-8')
    print(content)
    raise SystemExit(0 if report['passed'] else 1)
