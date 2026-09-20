"""Explicit opt-in, fictional company fixtures; never reuse a live source root."""
import json
import tempfile
from pathlib import Path


class IsolatedCompany:
    def __init__(self, app, candidates=0):
        self.app = app
        self.saved = {key: getattr(app, key) for key in ('DATA', 'DB', 'SOURCE', 'PORT', 'ROLES', 'ROLEMAP')}
        self.temp = tempfile.TemporaryDirectory(prefix='ai-office-fictional-')
        self.root = Path(self.temp.name)
        self.candidate_ids = []
        try:
            app.DATA = self.root / 'runtime'
            app.DATA.mkdir()
            app.DB = app.DATA / 'test.sqlite3'
            library = self.root / 'library'
            library.mkdir()
            app.init()
            with app.connect() as c:
                app.company_profile.configure(c, app, dict(company_name='虚构测试有限公司', industry='合成测试',
                    admin_name='测试管理员', source_root=str(self.root / 'source'), library_root=str(library)))
                app.SOURCE = app.company_profile.source_root(c, app)
            rows = []
            for i in range(candidates):
                ident = 'fictional-candidate-' + str(i + 1)
                self.candidate_ids.append(ident)
                resume = app.SOURCE / '人事' / (ident + '.txt')
                resume.write_text(('虚构测试候选人的合成简历：材料检测、生产记录、团队协作。\n' * (300 if i == 0 else 5)), encoding='utf-8')
                rows.append(dict(id=ident, name='虚构候选人' + str(i + 1), text_file=str(resume)))
            if candidates:
                (app.SOURCE / '人事/候选人台账.json').write_text(json.dumps(dict(candidates=rows, source='纯合成隔离测试数据'), ensure_ascii=False), encoding='utf-8')
                (app.SOURCE / '人事/简历提取核验.json').write_text(json.dumps(dict(source='合成文本，无真实简历', extracted=len(rows)), ensure_ascii=False), encoding='utf-8')
        except Exception:
            self.close()
            raise

    def enable(self, *keys):
        with self.app.connect() as c:
            for key in keys:
                self.app.set_setting(c, key, True)

    def close(self):
        for key, value in self.saved.items():
            setattr(self.app, key, value)
        self.temp.cleanup()
