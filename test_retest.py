import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from store import database, preview, import_group, get, edit
from engine import analyze, default_keys
from comparison import comparison


def csv_file(name, rows, upper='≤1.50mA'):
    lines = ['DeviceID: DEMO', 'Date: 2026/1/1 8:00:00', '---------', ', -,DIE=0,VR=10V',
             'No.,P/F,ConTest,IR', ',-,-,' + upper, ',-,-,-', '-----------', '']
    lines.extend('%s,%s,P,%s' % (sid, pf, val) for sid, pf, val in rows)
    return (name, '\r\n'.join(lines).encode('utf-8-sig'))


class Retest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'r.sqlite'
        self.ctx = database(self.path)
        self.db = self.ctx.__enter__()
        static = csv_file('TESTMODEL-10001-静态.csv', [
            ('01', '*F', '1.20mA'), ('01', 'P', '1.00mA'), ('01', 'P', '1.10mA'),
            ('02', '*F', '1.05mA'),
            ('03', '*F', '1.30mA'), ('03', '*P', '1.25mA'),
            ('04', '*P', '1.15mA'), ('04', 'P', '1.05mA'),
            ('05', 'F', '1.01mA'), ('05', 'P', '1.02mA'),
        ])
        hot = csv_file('TESTMODEL-10001-高低温100c.csv', [
            ('01', 'P', '1.01mA'), ('02', 'P', '1.06mA'), ('03', 'P', '1.26mA'),
            ('04', 'P', '1.06mA'), ('05', 'P', '1.03mA'),
        ])
        files = [static, hot]
        parts, errs = preview(self.db, files)
        assert parts and not errs, errs
        cfg = dict(task='TESTMODEL 认证', group='10001', model=parts[0]['info']['model'],
                   batch=parts[0]['info']['batch'], status='已知', origin='合成测试', confirm=True,
                   items=[dict(index=i, sha=p['sha']) for i, p in enumerate(parts)])
        self.g = import_group(self.db, parts, files, cfg)
        self.db.commit()

    def tearDown(self):
        self.ctx.__exit__(None, None, None)
        self.tmp.cleanup()

    def current(self, sample, i=0, param='IR'):
        a = analyze(get(self.db, self.g['id']))
        r = next(x for x in a['comparisons'] if x['i'] == i and x['id'] == sample and x['param'] == param)
        return r['current'], a

    def test_default_prefers_pass_rows(self):
        a = analyze(get(self.db, self.g['id']))
        self.assertEqual(len([t for t in a['attempts'] if t['i'] == 0 and t['id'] == '01']), 3)
        keys = default_keys(self.g['nodes'], a['attempts'])
        by_line = {t['key']: t['line'] for t in a['attempts'] if t['i'] == 0}
        # 01：两行 P，取最前的 P（1.00 mA），不是首行 *F 或后面的 P。
        self.assertEqual(self.current('01')[0], 1.0)
        # 02：没有 P，回退首次（*F 1.05 mA）。
        self.assertEqual(self.current('02')[0], 1.05)
        # 03：*P 优先于 *F。
        self.assertEqual(self.current('03')[0], 1.25)
        # 04：精确 P 优先于 *P。
        self.assertEqual(self.current('04')[0], 1.05)
        # 05：P 优先于 F。
        self.assertEqual(self.current('05')[0], 1.02)
        view = comparison(get(self.db, self.g['id']), a)
        row = next(r for r in view['rows'] if r['id'] == '01')
        self.assertEqual(row['values'][0]['before'], 1.0)
        # 键映射保留全部源行，选中的是 P 行。
        self.assertEqual(by_line[keys[(0, '01')]], min(t['line'] for t in a['attempts']
                                                       if t['i'] == 0 and t['id'] == '01' and t['pf'] == 'P'))

    def test_manual_pick_still_wins(self):
        a = analyze(get(self.db, self.g['id']))
        fail_key = next(t['key'] for t in a['attempts'] if t['i'] == 0 and t['id'] == '01' and t['pf'] == '*F')
        g = edit(self.db, self.g['id'], dict(v=self.g['v'], op='选用重测', node=self.g['nodes'][0]['id'],
                                             sample='01', key=fail_key, reason='测试手动选用'))
        self.db.commit()
        self.assertEqual(self.current('01')[0], 1.2)
        g = edit(self.db, self.g['id'], dict(v=g['v'], op='选用重测', node=self.g['nodes'][0]['id'],
                                             sample='01', key='', reason='恢复默认'))
        self.db.commit()
        self.assertEqual(self.current('01')[0], 1.0)
        self.assertEqual(len(analyze(get(self.db, self.g['id']))['attempts']), 15)


if __name__ == '__main__':
    unittest.main()
