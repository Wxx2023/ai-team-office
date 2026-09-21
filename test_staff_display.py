import sqlite3
import unittest
import office_org


class StaffDisplayTests(unittest.TestCase):
    def test_only_approved_staff_display_is_cleaned_and_records_stay_intact(self):
        c=sqlite3.connect(':memory:')
        c.row_factory=sqlite3.Row
        try:
            c.execute('CREATE TABLE ai_staff(id TEXT,department TEXT,name TEXT,job TEXT,created_at TEXT)')
            c.execute("INSERT INTO ai_staff VALUES('s','research','材料研究专员（待批）','研究','2026-09-21')")
            base=[dict(id='research',name='研发主管',color='#fff')]
            rows=office_org.roster(c,base)
            self.assertEqual(rows[1]['name'],'材料研究专员')
            self.assertEqual(c.execute('SELECT name FROM ai_staff').fetchone()[0],'材料研究专员（待批）')
            self.assertEqual(rows[0]['name'],'研发主管')
        finally:
            c.close()

    def test_exact_suffix_only_and_nonempty_fallback(self):
        for source,wanted in [('商务专员 · 待批','商务专员'),('专员[待批准]','专员'),('待批','待批'),
                              ('审批研究专员','审批研究专员'),('待批资料处理专员','待批资料处理专员')]:
            self.assertEqual(office_org.employee_display_name(source),wanted)


if __name__=='__main__':
    unittest.main()
