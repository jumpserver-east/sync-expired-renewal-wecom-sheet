// Evaluate on the authenticated SentLink page. Never return partial results.
(async ({pageRegion, pageTotal, requestUrl, regionKey, regionValue} = {}) => {
  // Pass the observed list URL, never headers/cookies. Preserve the page's filters.
  if (pageRegion !== '东区' || !Number.isSafeInteger(pageTotal) || pageTotal < 0) throw Error('请确认页面为东区并提供页面总数');
  const u = new URL(requestUrl, location.origin);
  if (u.origin !== location.origin || u.pathname !== '/api/v1/console/support-info/expired-chat' || u.username || u.password) throw Error('列表地址不匹配');
  const params = u.searchParams;
  for (const [key,value] of [['expiry_window','expired'],['reminder_scope','pending']]) {
    if (params.getAll(key).length !== 1 || params.get(key) !== value) throw Error('筛选条件不符');
  }
  if (regionKey || regionValue) {
    if (!regionKey || !regionValue || ['page','page_size','expiry_window','reminder_scope'].includes(regionKey) || params.getAll(regionKey).length !== 1 || params.get(regionKey) !== String(regionValue)) throw Error('区域参数不符');
  }
  if (location.origin !== 'https://csm.fit2cloud.cn') throw Error('Wrong SentLink origin');
  const items = [], pages = new Set(), ids = new Set();
  let total;
  for (let page = 1; ; page++) {
    const query = new URLSearchParams(params);
    query.set('page', String(page));
    query.set('page_size','100');
    const r = await fetch('/api/v1/console/support-info/expired-chat?' + query, {credentials:'same-origin', cache:'no-store', redirect:'error', signal:AbortSignal.timeout(30000)});
    if (!r.ok) throw Error(`HTTP ${r.status}, page ${page}`);
    const body = await r.json(), d = body?.data;
    if (body?.success === false || body?.error || !Array.isArray(d?.items) || !/^\d+$/.test(String(d.total))) throw Error(`Check API response/total, page ${page}`);
    total ??= Number(d.total);
    if (!Number.isSafeInteger(total) || total !== Number(d.total) || items.length + d.items.length > total || (!d.items.length && items.length < total)) throw Error('Incomplete or changing source');
    const fingerprint = JSON.stringify(d.items);
    if (pages.has(fingerprint)) throw Error('Repeated page');
    pages.add(fingerprint);
    for (const row of d.items) {
      if (!row?.subscription || !row?.client) throw Error('Invalid item');
      if (row.id != null) {
        if (ids.has(String(row.id))) throw Error('Overlapping pages');
        ids.add(String(row.id));
      }
      items.push(row);
    }
    if (total !== pageTotal) throw Error('页面与接口总数不同');
    if (items.length === total) {
      for (const row of items) {
        const area = row.region_info?.name || row.sales_region_names;
        if (String(area ?? '').trim() !== pageRegion) throw Error('区域字段缺失或不一致');
      }
      return {items, total, pageRegion, pageTotal, expiry_window:'expired', reminder_scope:'pending'};
    }
  }
})
