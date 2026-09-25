"""Exercise the extracted, dependency-installed release over actual local HTTP."""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import qa_pilot_roundtrip as qa


def run(code, python, work):
    code, python, work = (Path(p).resolve() for p in (code, python, work))
    work.mkdir(exist_ok=False)
    qa.ROOT = code
    original_python = sys.executable
    # Instance launches only this release using its clean virtual environment.
    sys.executable = str(python)
    checks, instances = [], []
    result = dict(passed=False, model_calls=0, business_data='fictional only', checks=checks)
    def check(condition, name):
        qa.check(condition, name, checks)
    try:
        env = dict(os.environ, PYTHONIOENCODING='utf-8')
        pre = subprocess.run([str(python), str(code / 'preflight.py'), '--require-manifest', '--port', str(qa.unused_port())],
                             cwd=code, env=env, capture_output=True, text=True, encoding='utf-8', timeout=30,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        check(pre.returncode == 0, 'clean venv dependencies and release preflight pass')
        result['preflight'] = json.loads(pre.stdout)
        original = qa.Instance(work / 'original-data', work / 'original.log')
        instances.append(original)
        state = original.ready()
        result['version'] = state['product']['version']
        check(not state['settings']['enabled'], 'fresh release starts paused')
        check(not original.request('/api/organizer')['contacts'], 'customer records start empty')
        library = work / 'library'
        library.mkdir()
        original.request('/api/company/profile', dict(action='initialize', company_name='交付包验收虚构企业',
            industry='合成测试', admin_name='测试管理员', source_root=str(work / 'ledger'), library_root=str(library)))
        source = '纯虚构纪要。需要确认样品要求，负责人和期限待确认。'.encode()
        upload = original.request('/api/organizer/upload', dict(name='虚构纪要.txt', data=base64.b64encode(source).decode()))
        # Minimal valid PNG, synthetic avatar only, no external OCR/model request.
        avatar_bytes = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==')
        avatar = original.request('/api/organizer/upload', dict(name='头像.png', purpose='avatar', data=base64.b64encode(avatar_bytes).decode()))
        contact = original.request('/api/organizer/contact', dict(name='虚构客户', company='示例公司', avatar=avatar['id'], card=upload['id']))
        original.request('/api/organizer/interaction', dict(contact_id=contact['id'], body='需要在会前核实资料版本'))
        data = original.request('/api/organizer')
        check(len(data['contacts']) == 1 and len(data['files']) == 2 and len(data['todos']) == 2, 'upload contact interaction and todo state match')
        raw = original.request('/api/export')
        backup = work / 'actual-http-export.zip'
        backup.write_bytes(raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            m = json.loads(z.read('backup-manifest.json'))
            check(m['format_version'] == 3 and m['uploaded_attachment_count'] == 2, 'format 3 has both uploaded originals')
            check(len(json.loads(z.read('portable/office_contacts.json'))) == 1, 'portable contact export matches')
            check(z.read('inbox/' + upload['id'] + '.txt') == source, 'archived original bytes match')
        original.close()
        instances.remove(original)
        # Remove access to the old directory to prove the restore is independent.
        (work / 'original-data').rename(work / 'original-data-offline')
        restored_data = work / 'restored-data'
        restore = subprocess.run([str(python), str(code / 'restore_pilot.py'), str(backup), '--data', str(restored_data)],
                                 cwd=code, env=env, capture_output=True, text=True, encoding='utf-8', timeout=30,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        check(restore.returncode == 0, 'packaged restore command succeeds in new directory')
        result['restore'] = json.loads(restore.stdout)
        check(result['restore']['uploaded_attachments']['complete'], 'restored attachment inventory is complete')
        restored = qa.Instance(restored_data, work / 'restored.log')
        instances.append(restored)
        state = restored.ready()
        check(state['company']['restore_pending'] and not state['settings']['enabled'], 'restored instance remains paused for review')
        check(restored.request('/api/organizer/file?id=' + upload['id']) == source, 'restored document opens over HTTP with old data offline')
        check(restored.request('/api/organizer/file?id=' + avatar['id']) == avatar_bytes, 'restored avatar opens over HTTP with old data offline')
        check(restored.request('/api/organizer')['contacts'][0]['avatar'] == avatar['id'], 'contact avatar link remains valid')
        for name in ('organizer.html','3d/meeting-panel.js','3d/billiard-room.js'):
            served = restored.request('/' + name)
            check(hashlib.sha256(served).digest() == hashlib.sha256((code / 'dist' / name).read_bytes()).digest(), 'packaged runtime asset served: ' + name)
        result['passed'] = True
    finally:
        for instance in reversed(instances):
            instance.close()
        sys.executable = original_python
        (work / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--code', required=True)
    parser.add_argument('--python', required=True)
    parser.add_argument('--work', required=True)
    args = parser.parse_args()
    result = run(args.code, args.python, args.work)
    print(json.dumps(dict(passed=result['passed'], version=result['version'], checks=len(result['checks']), model_calls=0), ensure_ascii=False))
