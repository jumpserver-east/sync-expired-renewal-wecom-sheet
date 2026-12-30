"""Prepare one exact-range, values-only paste after checking a fresh export."""
import argparse
import json
from pathlib import Path
from build_diff import snapshot, verify_sheet, build_plan, load_source


def stage(plan, before, current, name):
    targets = plan['append_by_sales']
    if name not in targets:
        raise ValueError('本表没有获准追加的记录')
    old, names = before
    now, occupied = current
    allowed = names | {n.casefold() for n in plan['create_sheets']}
    if not names <= occupied <= allowed:
        raise ValueError('文档清单变化或导出不完整，请整批重新预览')
    # Require the target to be exactly at its pre-paste state. Other sheets are independent.
    verify_sheet(plan, old, now, name, [])
    return '\r\n'.join('\t'.join(row[c] for c in plan['headers'][name]) for row in targets[name])


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    for opt in ('source','before','current','plan'):
        p.add_argument('--'+opt,type=Path,required=True)
    p.add_argument('--sales',required=True)
    p.add_argument('--clipboard',action='store_true')
    a=p.parse_args()
    before=snapshot(a.before)
    plan=json.loads(a.plan.read_text(encoding='utf-8'))
    source, scope = load_source(a.source)
    if plan!=build_plan(source,before,plan['template'],scope):
        raise ValueError('计划与原始数据不符')
    value=stage(plan,before,snapshot(a.current),a.sales)
    print(a.sales,plan['ranges'][a.sales],len(plan['append_by_sales'][a.sales]))
    if a.clipboard:
        import subprocess
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                        '[Console]::InputEncoding=[Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())'],
                       input=value.encode('utf-8'),check=True)
        print('Clipboard ready; paste values only once.')
