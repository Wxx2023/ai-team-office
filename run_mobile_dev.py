"""Run a loopback-only, fictional mobile development instance; no AI workers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import tempfile


def main():
    parser = argparse.ArgumentParser(description='启动独立虚构数据联调环境，不读取正式企业数据，不启动模型。')
    parser.add_argument('--port', type=int, default=8877)
    parser.add_argument('--workspace', help='全新目录，或由本脚本标记的既有演示目录')
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error('端口必须在 1024—65535 之间')
    root = Path(__file__).resolve().parent
    suffix = hashlib.sha256(str(root).encode()).hexdigest()[:12]
    base = Path(args.workspace).resolve() if args.workspace else Path(tempfile.gettempdir()) / ('ai-office-mobile-dev-' + suffix)
    if base == root or root in base.parents or base in root.parents:
        parser.error('演示目录必须与程序目录独立')
    if base.is_symlink() or (hasattr(base, 'is_junction') and base.is_junction()):
        parser.error('演示目录不可使用链接')
    marker = base / 'fictional-mobile-development.json'
    signature = {'purpose': 'fictional-mobile-development', 'format': 1}
    if base.exists() and any(base.iterdir()):
        if not marker.is_file() or json.loads(marker.read_text('utf-8')) != signature:
            parser.error('已有目录不是本工具的虚构演示目录；未修改其中内容')
    with socket.socket() as probe:
        try:
            probe.bind(('127.0.0.1', args.port))
        except OSError:
            parser.error('端口已占用，请检查现有开发服务或选择其他端口')
    base.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps(signature), encoding='utf-8')
    os.environ['AI_OFFICE_DATA'] = str(base / 'runtime')
    os.environ['AI_OFFICE_PORT'] = str(args.port)
    os.environ['AI_OFFICE_MOBILE_DEV'] = '1'
    import server as app
    app.init()
    with app.connect() as c:
        profile = app.company_profile.public(c, app)
        if not profile['initialized']:
            library = base / 'fictional-library'
            library.mkdir(exist_ok=True)
            app.company_profile.configure(c, app, dict(company_name='示范制造企业（虚构联调）', industry='虚构制造业',
                admin_name='演示老板', source_root=str(base / 'fictional-ledger'), library_root=str(library)))
            app.SOURCE = app.company_profile.source_root(c, app)
            item = app.operations.create(c, app, dict(title='客户到访会前简报（演示）', instruction='根据虚构客户记录整理会前准备。',
                owner='sales', deliverable='一页会前简报', acceptance='区分已知事项和待确认问题', due_at='', priority='normal'))
            task_id = item['task_id']
            result = {'summary': '已整理会前目标与三个待确认问题。本内容为预置演示，不是 AI 实际调用结果。',
                'report': '# 客户到访会前简报（虚构演示）\n\n本页为预置测试材料，不代表真实客户或 AI 实际交付。\n\n目标：确认打样材料、交期和验收方法。\n\n待确认：材料规格、样件数量、验收标准。\n\n建议：由销售负责人记录客户回答后，再形成正式方案。'}
            c.execute("UPDATE tasks SET status='completed',result=? WHERE id=?", (json.dumps(result, ensure_ascii=False), task_id))
            pending = app.new_task(c, '补充打样尺寸（演示）', '等待用户提供虚构样件的尺寸范围。', 'product', source='预置虚构联调')
            c.execute("UPDATE tasks SET status='waiting_input' WHERE id=?", (pending,))
            app.organizer.handle(c, app, 'contact', {'name': '演示客户甲', 'company': '示例制造企业（虚构）', 'notes': '仅供联调，不是真实客户。'})
            app.set_setting(c, 'wechat_app_id', 'wxdce8ba742025413d')
            app.set_setting(c, 'mobile_api_base', 'https://api.xianxiao.wang')
        for name in app.company_profile.AUTOMATION_KEYS:
            app.set_setting(c, name, False)
    print(json.dumps({'development': True, 'fictional_data': True, 'models_started': False,
        'desktop_pairing': f'http://127.0.0.1:{args.port}/mobile-access.html',
        'api_base': f'http://127.0.0.1:{args.port}', 'workspace': str(base)}, ensure_ascii=False), flush=True)
    http = app.ThreadingHTTPServer(('127.0.0.1', args.port), app.Handler)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        http.server_close()


if __name__ == '__main__':
    main()
