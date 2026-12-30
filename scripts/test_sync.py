"""Offline regression tests. No real customer data or clipboard."""
import unittest
from io import BytesIO
from datetime import datetime
from openpyxl import Workbook
from build_diff import snapshot, build_plan, verify, WECOM_COLS
from normalize_rows import normalize, fmt_date
from stage_sheet import stage


def row(sales='甲', sn='X', customer='客户'):
    return dict(销售=sales, 序列号=sn, 客户全称=customer, 产品名称='产品', 服务结束时间='2026/1/2')


def export(w):
    f=BytesIO()
    w.save(f)
    f.seek(0)
    return snapshot(f)


class Sync(unittest.TestCase):
    def setUp(self):
        self.w=Workbook()
        s=self.w.active
        s.title='甲'
        s.append(WECOM_COLS)
        r=dict(row(),是否续费='是',通知时间='保留')
        s.append([r.get(c) for c in WECOM_COLS])
        self.b=export(self.w)

    def test_duplicate(self):
        p=build_plan([row(),row(sn='B'),row(sn='B')],self.b)
        self.assertEqual((p['append_total'],p['batch_duplicates']['甲'],p['skipped_existing']['甲']),(1,1,1))

    def test_date(self):
        self.w.active['L2']=None
        self.w.active['G2']=datetime(2026,1,2)
        self.assertEqual(build_plan([row(sn='')],export(self.w))['append_total'],0)
        self.assertEqual(fmt_date('2026-01-01T16:00:00Z'),'2026-01-02')

    def test_review(self):
        p=build_plan([row(''),row(sn=''),row(sn='Y',customer='=1')],self.b)
        self.assertEqual((len(p['review']),p['append_total']),(3,0))

    def test_no_snapshot(self):
        with self.assertRaises(ValueError): export(Workbook())

    def test_source(self):
        with self.assertRaises(ValueError): normalize({'total':2,'items':[]})
        with self.assertRaises(ValueError): normalize({'error':'unauthorized'})

    def test_hidden(self):
        self.w.create_sheet('乙').sheet_state='hidden'
        p=build_plan([row('乙')],export(self.w))
        self.assertIn('乙',p['blocked'])
        self.assertEqual(p['create_sheets'],[])

    def test_history(self):
        p=build_plan([row()],self.b)
        self.w.active['R2']='否'
        self.w.active['Q2']='新通知'
        self.assertEqual(verify(p,self.b,export(self.w)),0)
        self.w.active['C2']='别的客户'
        with self.assertRaises(ValueError): verify(p,self.b,export(self.w))

    def test_changed_expiry(self):
        p=build_plan([dict(row(),服务结束时间='2027-01-02')],self.b)
        self.assertEqual(p['append_total'],0)
        self.assertEqual(p['date_changes'][0]['old'],['2026-01-02'])
        self.assertEqual(p['date_changes'][0]['new'],'2027-01-02')

    def test_legacy(self):
        self.w.active['R1']='备注'
        b=export(self.w)
        p=build_plan([row('乙')],b)
        self.assertEqual(p['headers']['乙'][-1],'备注')
        self.w.active['R2']='人工备注'
        self.w.create_sheet('乙').append(p['headers']['乙'])
        self.assertTrue(stage(p,b,export(self.w),'乙'))

    def test_isolation(self):
        for n in ['乙','丙','丁']:
            self.w.create_sheet(n).append(WECOM_COLS)
        self.w['乙']['A2']='底部备注'
        self.w['丙']['S2']='表头之外'
        self.w['丁']['C2']='缺销售'
        p=build_plan([row(n,'Z') for n in '甲乙丙丁'],export(self.w))
        self.assertEqual(set(p['blocked']),set('乙丙丁'))
        self.assertEqual(list(p['append_by_sales']),['甲'])

    def test_email(self):
        p=build_plan([dict(row(),销售邮箱='a'),dict(row(),销售邮箱='b'),row('乙')],self.b)
        self.assertIn('甲',p['blocked'])
        self.assertEqual(p['append_total'],1)

    def test_collaboration(self):
        from build_diff import audit
        self.w.create_sheet('乙').append(WECOM_COLS)
        b=export(self.w)
        p=build_plan([row('甲','Z'),row('乙','Y')],b)
        self.w.active['L2']='changed'
        with self.assertRaises(ValueError): stage(p,b,export(self.w),'甲')
        self.w['乙'].append(stage(p,b,export(self.w),'乙').split('\t'))
        result=audit(p,b,export(self.w))
        self.assertEqual(result['verified'],{'乙':1})
        self.assertIn('甲',result['failed'])

    def test_scope(self):
        from normalize_rows import check_scope
        d=dict(pageRegion='东区',pageTotal=1,total=1,reminder_scope='pending',expiry_window='expired')
        self.assertEqual(check_scope(d,[{'区域':'东区'}]),d)
        for k,v in [('pageRegion','西区'),('pageTotal',2),('reminder_scope','all')]:
            with self.assertRaises(ValueError): check_scope({**d,k:v},[{'区域':'东区'}])
        with self.assertRaises(ValueError): check_scope(d,[{'区域':'西区'}])

    def test_two_runs(self):
        source=[row(),row('乙'),dict(row(sn='B'),是否续费='是',通知时间='不可导入')]
        p=build_plan(source,self.b)
        self.assertEqual(p['create_sheets'],['乙'])
        self.assertEqual(len(p['cross_sales']),1)
        for n in ['甲','乙']:
            if n=='乙': self.w.create_sheet(n).append(WECOM_COLS)
            data=stage(p,self.b,export(self.w),n).split('\t')
            self.assertEqual(data[-2:],['',''])
            self.w[n].append(data)
            with self.assertRaises(ValueError): stage(p,self.b,export(self.w),n)
        after=export(self.w)
        self.assertEqual(verify(p,self.b,after),2)
        self.assertEqual(build_plan(source,after)['append_total'],0)

    def test_reorder(self):
        self.w.create_sheet('乙').append(list(reversed(WECOM_COLS)))
        b=export(self.w)
        p=build_plan([row('乙')],b)
        self.assertTrue(stage(p,b,b,'乙').endswith('\t乙'))

    def test_partial(self):
        p=build_plan([row(sn='B'),row(sn='C')],self.b)
        self.w.active.append(stage(p,self.b,self.b,'甲').split('\r\n')[0].split('\t'))
        with self.assertRaises(ValueError): stage(p,self.b,export(self.w),'甲')

    def test_full_snapshot_manifest(self):
        import json, tempfile
        from pathlib import Path
        from build_snapshot import rows_from_response
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'x.json'
            p.write_text(json.dumps({'csv_data':'销售,序列号\n甲,X','truncated':False},ensure_ascii=False),encoding='utf-8')
            self.assertEqual(rows_from_response(p)[1],['甲','X'])
            p.write_text(json.dumps({'csv_data':'','truncated':True}),encoding='utf-8')
            with self.assertRaises(ValueError): rows_from_response(p)

    def test_rerun_zero(self):
        from build_diff import build_plan
        source=[row(sn='Z')]
        p=build_plan(source,self.b)
        self.w.active.append([p['append_by_sales']['甲'][0].get(c,'') for c in WECOM_COLS])
        after=export(self.w)
        self.assertEqual(build_plan(source,after)['append_total'],0)


if __name__=='__main__':
    unittest.main(verbosity=2)
