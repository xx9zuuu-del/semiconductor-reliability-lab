import io, json, unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from docx import Document

from store import database, preview, import_group, listing, get, edit, save, remove_record
from engine import analyze
from qual_report import qual_load, save_draft, generate_report, merge_groups, delete_qual_report


def csv_file(name, values, upper='≤1.50mA'):
    lines = ['DeviceID: DEMO', 'Date: 2026/1/1 8:00:00', '---------', ', -,DIE=0,VR=10V',
             'No.,P/F,ConTest,IR', ',-,-,' + upper, ',-,-,-', '-----------', '']
    lines.extend('%s,P,P,%s' % (sid, v) for sid, v in values)
    return (name, '\r\n'.join(lines).encode('utf-8-sig'))


def ingest(db, files, group, task='TESTMODEL 认证'):
    parts, errs = preview(db, files)
    assert parts and not errs, errs
    cfg = dict(task=task, group=group, model=parts[0]['info']['model'], batch=parts[0]['info']['batch'],
               status='已知', origin='合成测试', confirm=True,
               items=[dict(index=i, sha=p['sha']) for i, p in enumerate(parts)])
    g = import_group(db, parts, files, cfg)
    db.commit()
    return g


class Qual(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.path = Path(self.tmp.name) / 'q.sqlite'
        self.ctx = database(self.path)
        self.db = self.ctx.__enter__()

    def tearDown(self):
        self.ctx.__exit__(None, None, None)
        self.tmp.cleanup()

    def pair(self, batch, base):
        f0 = csv_file('TESTMODEL-%s-静态.csv' % batch,
                      [('01', '%.2fmA' % (base + 0.00)), ('02', '%.2fmA' % (base + 0.10)), ('03', '%.2fmA' % (base + 0.20))])
        f1 = csv_file('TESTMODEL-%s-高低温100c.csv' % batch,
                      [('01', '%.2fmA' % (base + 0.01)), ('02', '%.2fmA' % (base + 0.11)), ('03', '%.2fmA' % (base + 0.21))])
        return ingest(self.db, [f0, f1], batch)

    def test_merge_batches_and_guard(self):
        g1 = self.pair('10001', 1.0)
        g2 = self.pair('10002', 1.2)
        g3 = ingest(self.db, [csv_file('TESTMODEL-10003-静态.csv', [('01', '1.00mA')])], '10003')
        self.db.commit()
        self.assertEqual([g['model'] for g in (g1, g2, g3)], ['TESTMODEL'] * 3)
        m = merge_groups([get(self.db, g1['id']), get(self.db, g2['id'])], detail=True)
        self.assertEqual((m['sample_count'], m['batch_count'], m['failures'], m['anomalies']), (6, 2, 0, 0))
        self.assertEqual([s['label'] for s in m['stages']], ['静态', '高低温100c'])
        self.assertEqual(m['stages'][0]['ids'], 6)
        self.assertEqual(m['conclusion_raw'], '待判定')
        self.assertEqual(len(m['param_stats']), 1)
        row = m['param_stats'][0]['rows'][0]
        self.assertEqual(row['n'], 6)
        self.assertAlmostEqual(row['mean'], (1.0 + 1.1 + 1.2 + 1.2 + 1.3 + 1.4) / 6, places=6)
        self.assertEqual([r['id'] for r in m['detail'][0]['rows']][:3], ['10001-01', '10001-02', '10001-03'])
        self.assertEqual(len(m['detail'][0]['rows']), 6)
        with self.assertRaisesRegex(ValueError, '阶段不一致'):
            merge_groups([get(self.db, g1['id']), get(self.db, g3['id'])], detail=False)

    def test_draft_generate_and_versions(self):
        g1 = self.pair('10001', 1.0)
        g2 = self.pair('10002', 1.2)
        self.db.commit()
        state = qual_load(self.db, 'TESTMODEL')
        self.assertEqual(len(state['sources']), 2)
        draft = state['draft']
        draft['meta']['report_no'] = 'RQ-UNIT-001'
        draft['meta']['supplier'] = '合成供应商'
        draft['meta']['prepared'] = {'name': '测试员', 'date': '2026-12-22'}
        draft['equipment'] = [{'name': '图示仪', 'model': 'DTS-2000', 'serial': 'EQ-01', 'calibrated': '2026-12-01'}]
        draft['modules'] = [{'id': 'm1', 'title': '', 'standard': 'JESD22-A108', 'condition': '', 'remark': '两批合并',
                             'judgement': '', 'include_trend': True, 'include_detail': True,
                             'sources': [{'gid': s['id'], 'v': s['v']} for s in state['sources']]}]
        saved = save_draft(self.db, 'TESTMODEL', draft)
        self.assertEqual(saved['modules'][0]['title'], '高低温100c')
        self.db.commit()
        state = qual_load(self.db, 'TESTMODEL')
        pv = state['previews']['m1']
        self.assertEqual((pv['sample_count'], pv['batch_count'], pv['auto_judgement']), (6, 2, '待判定'))
        self.assertEqual(pv['auto_condition'], '静态 → 高低温100c')

        out = generate_report(self.db, 'TESTMODEL')
        self.db.commit()
        blob = self.db.execute('SELECT content FROM qual_reports WHERE id=?', (out['id'],)).fetchone()[0]
        doc = Document(io.BytesIO(blob))
        text = '\n'.join(p.text for p in doc.paragraphs)
        self.assertIn('可靠性测试报告', text)
        self.assertIn('1、高低温100c', text)
        self.assertIn('数据版本清单', text)
        tables = ['\n'.join(c.text for c in r.cells) for t in doc.tables for r in t.rows]
        self.assertTrue(any('6 颗 / 2 个批次' in t for t in tables))
        self.assertTrue(any('JESD22-A108' in t for t in tables))
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertIn('测试员', '\n'.join(c.text for t in doc.tables for r in t.rows for c in r.cells))

        # 关闭趋势图和明细、人工判定
        draft['modules'][0].update(include_trend=False, include_detail=False, judgement='合格')
        save_draft(self.db, 'TESTMODEL', draft)
        self.db.commit()
        out2 = generate_report(self.db, 'TESTMODEL')
        self.db.commit()
        blob2 = self.db.execute('SELECT content FROM qual_reports WHERE id=?', (out2['id'],)).fetchone()[0]
        doc2 = Document(io.BytesIO(blob2))
        self.assertEqual(len(doc2.inline_shapes), 0)
        self.assertTrue(any('☑ 合格' in c.text for t in doc2.tables for r in t.rows for c in r.cells))

        # 试验组版本更新后阻止生成，刷新后恢复
        g = get(self.db, g1['id'])
        save(self.db, g, '测试', '版本更新')
        self.db.commit()
        state = qual_load(self.db, 'TESTMODEL')
        self.assertEqual(len(state['previews']['m1']['stale']), 1)
        with self.assertRaisesRegex(ValueError, '数据已更新'):
            generate_report(self.db, 'TESTMODEL')
        latest = get(self.db, g1['id'])['v']
        for src in draft['modules'][0]['sources']:
            if src['gid'] == g1['id']:
                src['v'] = latest
        save_draft(self.db, 'TESTMODEL', draft)
        self.db.commit()
        out3 = generate_report(self.db, 'TESTMODEL')
        self.db.commit()
        self.assertTrue(out3['url'].startswith('/qual-report/'))

        # 删除报告
        with self.assertRaisesRegex(ValueError, '请确认'):
            delete_qual_report(self.db, 'TESTMODEL', out3['id'], False)
        r = delete_qual_report(self.db, 'TESTMODEL', out3['id'], True)
        self.db.commit()
        self.assertNotIn(out3['id'], [h['id'] for h in r['history']])

        # 来源试验删除后阻止保存与生成
        g2 = get(self.db, g2['id'])
        remove_record(self.db, g2['id'], {'v': g2['v'], 'target': 'group', 'confirm': True})
        self.db.commit()
        state = qual_load(self.db, 'TESTMODEL')
        self.assertIn(g2['id'], state['previews']['m1']['missing'])
        with self.assertRaisesRegex(ValueError, '已删除'):
            save_draft(self.db, 'TESTMODEL', draft)
        with self.assertRaisesRegex(ValueError, '已删除'):
            generate_report(self.db, 'TESTMODEL')

    def test_merge_failures_and_conclusion(self):
        f0 = csv_file('TESTMODEL-10001-静态.csv', [('01', '1.00mA'), ('02', '2.00mA'), ('03', '1.20mA')])
        f1 = csv_file('TESTMODEL-10001-高低温100c.csv', [('01', '1.01mA'), ('02', '2.01mA'), ('03', '1.21mA')])
        g = ingest(self.db, [f0, f1], '10001')
        pk = next(p['pk'] for p in analyze(get(self.db, g['id']))['params'] if p['param'] == 'IR')
        g = edit(self.db, g['id'], dict(v=g['v'], op='判据', reason='合成', rules=[],
                                         accept={'required': [pk], 'allowed': 0, 'source': '合成', 'missing': '待判定'}, ohm=False))
        self.db.commit()
        nodes = [{'id': n['id'], 'events': dict(n.get('events') or {})} for n in g['nodes']]
        nodes[1]['events']['02'] = '失效'
        g = edit(self.db, g['id'], dict(v=g['v'], op='历程', reason='合成', nodes=nodes))
        self.db.commit()
        m = merge_groups([get(self.db, g['id'])], detail=True)
        self.assertEqual(m['failures'], 1)
        self.assertEqual(m['conclusion_raw'], '不通过')
        self.assertEqual(m['stages'][1]['fail'], 1)
        self.assertEqual(m['stages'][1]['fail_ids'], ['02'])
        self.assertIn('确认失效', m['detail'][0]['rows'][1]['flags'])

    def test_api_qual(self):
        from app import app
        self.pair('10001', 1.0)
        self.db.commit()
        with patch.dict(app.config, DB=self.path, TESTING=True):
            client = app.test_client()
            h = {'X-Lab': '1'}
            r = client.post('/api/qual-load', json={'model': 'TESTMODEL'}, headers=h)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            state = r.get_json()
            draft = state['draft']
            draft['modules'] = [{'id': '', 'title': 'IR 试验', 'standard': '', 'condition': '', 'remark': '',
                                 'judgement': '', 'include_trend': False, 'include_detail': False,
                                 'sources': [{'gid': s['id'], 'v': s['v']} for s in state['sources']]}]
            r = client.post('/api/qual-save', json={'model': 'TESTMODEL', 'draft': draft}, headers=h)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            self.assertEqual(r.get_json()['previews'][r.get_json()['draft']['modules'][0]['id']]['sample_count'], 3)
            r = client.post('/api/qual-generate', json={'model': 'TESTMODEL'}, headers=h)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            out = r.get_json()
            d = client.get(out['url'])
            self.assertEqual(d.status_code, 200)
            self.assertIn('wordprocessingml', d.headers.get('Content-Type', ''))
            self.assertTrue(d.data.startswith(b'PK'))
            r = client.post('/api/qual-delete', json={'model': 'TESTMODEL', 'id': out['id'], 'confirm': True}, headers=h)
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            self.assertEqual(r.get_json()['history'], [])


if __name__ == '__main__':
    unittest.main()
