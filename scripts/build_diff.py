"""Plan from a complete snapshot. Never save the source workbook."""
import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from openpyxl import load_workbook, Workbook
from openpyxl.utils import get_column_letter
from normalize_rows import text, fallback, row_key, fmt_date, WECOM_COLS

RESERVED = {'汇总', '销售统计', 'summary', '目录', '说明', '模板', '统计'}
REQUIRED = {'销售', '客户全称', '产品名称', '服务结束时间', '序列号'}


MANUAL = {'是否续费', '通知时间', '备注'}


class SalesSheets(dict):
    def __init__(self):
        super().__init__()
        self.errors = {}


def read_sales(ws):
    name = ws.title
    it = ws.iter_rows(values_only=True)
    header = list(map(text, next(it, ())))
    while header and not header[-1]:
        header.pop()
    if not REQUIRED.issubset(header):
        raise ValueError('缺少关键列')
    if not all(header) or len(set(header)) != len(header) or name != name.strip():
        raise ValueError('表头或名称歧义')
    rows = {}
    for i, values in enumerate(it, 2):
        if not any(map(text, values)):
            continue
        if any(map(text, values[len(header):])):
            raise ValueError(f'第{i}行: 无表头数据')
        r = dict(zip(header, values))
        if text(r['销售']) != name or any(text(r[c]).startswith('=') for c in REQUIRED):
            raise ValueError(f'第{i}行: 销售不符或关键列为公式')
        try:
            fallback(r)
        except (ValueError, OverflowError, OSError):
            raise ValueError(f'第{i}行: 结束日期异常') from None
        if not row_key(r):
            raise ValueError(f'第{i}行: 缺少去重依据')
        rows[i] = r
    return header, rows


def snapshot(path):
    wb = load_workbook(path, read_only=True, data_only=False)
    sheets, occupied = SalesSheets(), set()
    try:
        for ws in wb:
            name = ws.title
            key = name.strip().casefold()
            if key in occupied:
                raise ValueError('同名工作表冲突')
            occupied.add(key)
            if key in RESERVED or ws.sheet_state != 'visible':
                continue
            try:
                sheets[name] = read_sales(ws)
            except ValueError as exc:
                sheets.errors[name] = str(exc)
    finally:
        wb.close()
    if not sheets:
        raise ValueError('没有可识别的销售表，拒绝推断为空表')
    return sheets, occupied


def load_source(path):
    from normalize_rows import check_scope
    data = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(data, dict) or not isinstance(data.get('rows'), list):
        raise ValueError('旧版数据缺少范围，请重新采集')
    return data['rows'], check_scope(data.get('scope'), data['rows'])


def build_plan(source, snap, template=None, scope=None):
    sheets, occupied = snap
    if not isinstance(source, list) or not all(isinstance(r, dict) and REQUIRED.issubset(r) for r in source):
        raise ValueError('源数据格式不正确')
    candidates = [n for n,(h,rs) in sheets.items() if (set(WECOM_COLS)-{'是否续费'}).issubset(h) and {'是否续费','备注'}.intersection(h) and (rs or n==template)]
    if template is None:
        template = next(iter(candidates), None)
    elif template not in candidates:
        template = None
    blocked, changes = {}, []
    owners, groups, review, warnings = defaultdict(set), defaultdict(list), [], []
    for n, (_, rows) in sheets.items():
        for r in rows.values():
            owners[row_key(r)].add(n)
    for i, r in enumerate(source, 1):
        n = text(r['销售'])
        if not n or n in ('(未分配)', '未分配', '（未分配）') or n.casefold() in RESERVED or len(n)>31 or re.search(r'[\x00-\x1f:\\/?*\[\]]', n):
            review.append([i,'销售缺失或名称不安全'])
        elif not fallback(r) or any(text(v).startswith(('=', '+', '-', '@')) or any(c in str(v) for c in '\r\n\t') for v in r.values()):
            review.append([i,'业务字段不全或含不安全粘贴内容'])
        else:
            groups[n].append((i,r))
    create, append, existing, duplicate, ranges, headers = [], {}, Counter(), Counter(), {}, {}
    for n, batch in groups.items():
        if n not in sheets and n.casefold() in occupied:
            blocked[n] = sheets.errors.get(n,'已占用或隐藏，禁止新建')
            continue
        if n not in sheets and not template:
            blocked[n] = '缺少合格销售模板'
            continue
        h, old = sheets[n] if n in sheets else (sheets[template][0], {})
        if len({text(r.get('销售邮箱')).lower() for r in [*old.values(), *(v for _,v in batch)] if text(r.get('销售邮箱'))}) > 1:
            blocked[n] = '销售邮箱冲突'
            continue
        keys = defaultdict(set)
        for prior in old.values():
            keys[row_key(prior)].add(fmt_date(prior['服务结束时间']))
        variants = defaultdict(set)
        for _, r in batch:
            if row_key(r) not in keys:
                variants[row_key(r)].add(fallback(r))
        if any(len(v)>1 for v in variants.values()):
            blocked[n] = '批次内同一新序列号对应多个客户、产品或日期'
            continue
        with_sn, without_sn = set(), set()
        for r in [*old.values(), *(v for _,v in batch)]:
            (with_sn if text(r['序列号']) else without_sn).add(fallback(r))
        seen = {}
        for i, r in batch:
            k, f = row_key(r), fallback(r)
            if k in keys:
                if text(r['序列号']) and f[2] not in keys[k]:
                    changes.append(dict(sales=n, source_row=i, serial=k[1], old=sorted(keys[k]), new=f[2]))
                existing[n] += 1
                continue
            if k in seen:
                if seen[k] != f:
                    raise ValueError(f'{n}: 批次内序列号冲突')
                duplicate[n] += 1
                continue
            if f in with_sn and f in without_sn:
                review.append([i,'序列号一边缺失，需复核'])
                continue
            if owners[k] - {n}:
                warnings.append([i,sorted(owners[k]-{n}),n])
            owners[k].add(n)
            seen[k] = f
            out = {c:text(r.get(c)) if c in WECOM_COLS else '' for c in h}
            out['服务结束时间'] = f[2]
            for c in ('是否续费','通知时间','备注'):
                if c in out:
                    out[c] = ''
            append.setdefault(n,[]).append(out)
        if n in append:
            if n not in sheets:
                create.append(n)
                occupied = occupied | {n.casefold()}
            start = max(old,default=1)+1
            ranges[n] = f'A{start}:{get_column_letter(len(h))}{start+len(append[n])-1}'
            headers[n] = h
    return dict(source_total=len(source), sales_total=len(groups), template=template, create_sheets=create,
                append_by_sales=append, append_total=sum(map(len,append.values())), headers=headers, ranges=ranges,
                skipped_existing=dict(existing), batch_duplicates=dict(duplicate), skip_total=sum(existing.values())+sum(duplicate.values()),
                review=review, cross_sales=warnings, blocked=blocked, scope=scope, date_changes=changes,
                blocked_rows={n:len(groups[n]) for n in blocked})


def verify_sheet(plan, old, new, n, adds):
    if n not in new:
        raise ValueError(new.errors.get(n,'工作表缺失或不可见'))
    h, rows = new[n]
    header, prior = old.get(n,(plan['headers'].get(n),{}))
    if h != header or len(rows)!=len(prior)+len(adds):
        raise ValueError('表头或行数变化，禁止重复粘贴')
    changed = 0
    for i,r in prior.items():
        if i not in rows or any(rows[i].get(c)!=r.get(c) for c in h if c not in MANUAL):
            raise ValueError(f'第{i}行非人工列变化')
        changed += sum(rows[i].get(c)!=r.get(c) for c in MANUAL)
    for i,r in enumerate(adds,max(prior,default=1)+1):
        for c in h:
            conv = fmt_date if c=='服务结束时间' else text
            if i not in rows or conv(rows[i].get(c)) != conv(r[c]):
                raise ValueError(f'第{i}行 {c}: 回读不符')
    return changed


def audit(plan,before,after):
    old, names = before
    new, new_names = after
    created = set(plan['create_sheets'])
    if not names <= new_names <= names | {n.casefold() for n in created}:
        raise ValueError('工作表清单不符，检查是否完整导出')
    result = dict(verified={}, failed={}, manual_changes={}, blocked=plan['blocked'])
    for n in sorted(set(old) | created):
        adds = plan['append_by_sales'].get(n,[])
        try:
            changed = verify_sheet(plan,old,new,n,adds)
        except ValueError as exc:
            result['failed'][n]=str(exc)
            continue
        if changed:
            result['manual_changes'][n]=changed
        if adds:
            result['verified'][n]=len(adds)
    return result


def verify(plan,before,after):
    result=audit(plan,before,after)
    if result['failed'] or result['blocked']:
        raise ValueError(result)
    return sum(result['verified'].values())


def main():
    p = argparse.ArgumentParser()
    for opt in ('source','wecom-xlsx','out','out-xlsx','after','check-plan'):
        p.add_argument('--'+opt,type=Path,required=opt in ('source','wecom-xlsx'))
    p.add_argument('--template')
    a=p.parse_args()
    before=snapshot(a.wecom_xlsx)
    source,scope=load_source(a.source)
    plan=build_plan(source,before,a.template,scope)
    if a.check_plan and json.loads(a.check_plan.read_text(encoding='utf-8'))!=plan:
        raise ValueError('计划发生变化，停止并重新预览')
    if a.after:
        if not a.check_plan:
            p.error('回读必须指定原计划 --check-plan')
        after=snapshot(a.after)
        result=audit(plan,before,after)
        retry=build_plan(source,after,a.template,scope)
        result['remaining']={n:len(v) for n,v in retry['append_by_sales'].items()}
        result['blocked_after']=retry['blocked']
        result['rerun_append_total']=retry['append_total']
        result['rerun_create_sheets']=retry['create_sheets']
        result['rerun_review']=retry['review']
        print(json.dumps(result,ensure_ascii=False))
        if any(result[k] for k in ('remaining','failed','blocked','blocked_after','rerun_create_sheets','rerun_review')) or result['rerun_append_total'] != 0:
            raise SystemExit(2)
        return
    if a.out:
        with a.out.open('x',encoding='utf-8') as f:
            json.dump(plan,f,ensure_ascii=False,indent=2)
    if a.out_xlsx and plan['append_total']:
        wb=Workbook()
        wb.remove(wb.active)
        for n,rows in plan['append_by_sales'].items():
            ws=wb.create_sheet(n)
            ws.append(plan['headers'][n])
            for cell in ws[1]:
                cell.data_type='s'
            for r in rows:
                ws.append(list(r.values()))
        with a.out_xlsx.open('xb') as f:
            wb.save(f)
    print('planned=',plan['append_total'],'review=',len(plan['review']),'create=',len(plan['create_sheets']))


if __name__=='__main__':
    main()
