"""Normalize SentLink and exported dates using the same business timezone."""
import argparse
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

CN = timezone(timedelta(hours=8))
WECOM_COLS = '销售 销售团队 客户全称 客户简称 产品名称 产品分类 服务结束时间 区域 群名称 续费状态 合同号 序列号 售后 分析结论 是否有群 销售邮箱 通知时间 是否续费'.split()


def text(v):
    return '' if v is None else str(v).strip()


def fmt_date(v):
    if not text(v):
        return ''
    if isinstance(v, datetime):
        dt = v
    elif isinstance(v, date):
        return v.isoformat()
    elif isinstance(v, (int, float)) or (text(v).isdigit() and len(text(v)) in (10, 13)):
        n = float(v)
        if not 1e8 <= n < 1e10 and not 1e11 <= n < 1e13:
            raise ValueError('无法判断日期单位')
        dt = datetime.fromtimestamp(n / 1000 if n >= 1e11 else n, CN)
    else:
        s = text(v).replace('/', '-').replace('Z', '+00:00')
        try:
            dt = datetime.fromisoformat(s)
        except ValueError:
            dt = datetime.strptime(s, '%Y-%m-%d')
    return (dt.astimezone(CN) if dt.tzinfo else dt).date().isoformat()


def fallback(r):
    parts = (text(r.get('客户全称')), text(r.get('产品名称')), fmt_date(r.get('服务结束时间')))
    return parts if all(parts) else None


def row_key(r):
    sn = text(r.get('序列号'))
    return ('S', sn) if sn else fallback(r)


def normalize_item(r):
    sub, client = r['subscription'], r['client']
    gc, region, analysis = (r.get(k) or {} for k in ('group_chat', 'region_info', 'renewal_analysis'))
    group = gc.get('name') or sub.get('groupChatName')
    has = r.get('has_group_chat')
    area = region.get('name') or r.get('sales_region_names')
    values = [sub.get('salesUser') or '(未分配)', sub.get('salesTeam'), client.get('name'), client.get('abbreviatedName'),
              r.get('product_name') or (sub.get('productService') or {}).get('name'), r.get('category') or sub.get('category'),
              fmt_date(r.get('support_end_date') or sub.get('support_end_date')), '、'.join(area) if isinstance(area, list) else area,
              group, r.get('renewal_status'), sub.get('contractNumber'), sub.get('serialNo'), sub.get('supportUser'),
              analysis.get('display_status') or analysis.get('status'),
              '是' if (bool(group) if has is None else text(has).lower() in ('true','1','是')) else '否',
              sub.get('salesUserEmail'), '', '']
    if any(isinstance(x, (dict, list)) for x in values):
        raise ValueError('字段类型变化，需核对映射')
    return dict(zip(WECOM_COLS, map(text, values)))


def normalize(payload):
    if isinstance(payload, dict) and 'result' in payload:
        payload = payload['result']['value']
        if isinstance(payload, str):
            payload = json.loads(payload)
    if isinstance(payload, dict):
        if payload.get('error') or payload.get('expiry_window', 'expired') != 'expired':
            raise ValueError('来源或过期筛选异常')
        data = payload.get('data', payload)
        items = data['items']
        if int(data['total']) != len(items):
            raise ValueError('分页不完整')
    else:
        items = payload  # legacy local input only
    if not isinstance(items, list):
        raise ValueError('无效数据')
    return [normalize_item(r) for r in items]


def check_scope(data, rows):
    if not isinstance(data, dict) or data.get('pageRegion') != '东区' or data.get('expiry_window') != 'expired' or data.get('reminder_scope') != 'pending':
        raise ValueError('缺少东区 / 已过期 / 待跟进采集证明')
    if any(type(data.get(k)) is not int or data[k] != len(rows) for k in ('pageTotal','total')):
        raise ValueError('页面、接口和采集数量不符')
    if any(text(r.get('区域')) != '东区' for r in rows):
        raise ValueError('明细区域缺失或不符，先核实实际字段')
    return {k:data[k] for k in ('pageRegion','pageTotal','total','expiry_window','reminder_scope')}


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--in', dest='src', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    a = p.parse_args()
    data = json.loads(a.src.read_text(encoding='utf-8-sig'))
    rows = normalize(data)
    scope = check_scope(data, rows)
    with a.out.open('x', encoding='utf-8') as f:
        json.dump(dict(rows=rows, scope=scope), f, ensure_ascii=False)
    print('normalized=', len(rows))
