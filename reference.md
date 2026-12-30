# Reference

## Targets

| Item | Value |
|------|--------|
| SentLink UI | `https://csm.fit2cloud.cn/service/renewal-management/expired-remind` |
| List API | `GET /api/v1/console/support-info/expired-chat` |
| Default query | `page_size=100&sort_field=support_end_date&sort_type=desc&reminder_scope=pending&expiry_window=expired` |
| WeCom doc | `https://doc.weixin.qq.com/sheet/e3_AV4A3Qb-AKwCNER1gMJZAQOqFQz3r?scode=AFYAQAeUAAwnNjizp1` |
| Doc title | 已过期客户续费统计 |

## Canonical WeCom columns

Clone from a live sales sheet when possible. Expected order:

1. 销售
2. 销售团队
3. 客户全称
4. 客户简称
5. 产品名称
6. 产品分类
7. 服务结束时间
8. 区域
9. 群名称
10. 续费状态
11. 合同号
12. 序列号
13. 售后
14. 分析结论
15. 是否有群
16. 销售邮箱
17. 通知时间
18. 是否续费  ← manual; leave blank on insert; never overwrite

旧表允许用 `备注` 代替 `是否续费`。复制时保留原表头。回读输出 verified 为逐表核验通过的新增数，manual_changes 为历史人工列变化格数，failed 为回读失败，blocked / blocked_after 为前后隔离项，remaining 为重算仍待新增数。退出码 2 表示部分异常，禁止按整批成功汇报。验收时运行 `node scripts/test_fetch.js` 和 `python -B scripts/test_sync.py`。

## API → row mapping

From each list item:

| Column | Source |
|--------|--------|
| 销售 | `subscription.salesUser` or `(未分配)` |
| 销售团队 | `subscription.salesTeam` |
| 客户全称 | `client.name` |
| 客户简称 | `client.abbreviatedName` |
| 产品名称 | `product_name` or `subscription.productService.name` |
| 产品分类 | `category` or `subscription.category` |
| 服务结束时间 | `support_end_date` / `subscription.support_end_date` → `YYYY-MM-DD` |
| 区域 | `region_info.name` or `sales_region_names` |
| 群名称 | `group_chat.name` or `subscription.groupChatName` |
| 续费状态 | `renewal_status` |
| 合同号 | `subscription.contractNumber` |
| 序列号 | `subscription.serialNo` |
| 售后 | `subscription.supportUser` |
| 分析结论 | `renewal_analysis.display_status` or `.status` |
| 是否有群 | `has_group_chat` → `是` / `否` |
| 销售邮箱 | `subscription.salesUserEmail` |
| 通知时间 | 留空，保留历史人工填写内容 |
| 是否续费 | always empty on insert |

## Dedup

1. Primary: trim(`序列号`) non-empty → exact match within that sales sheet.
2. Fallback: `客户全称|产品名称|服务结束时间` when 序列号 empty.
3. Same 序列号 already on another sales sheet: still skip for the target sheet if present on **that** sheet; do not move rows across sheets unless user asks.

## 采集与去重边界

在已登录页面将 [fetch_expired.js](scripts/fetch_expired.js) 整个表达式作为函数 collect 调用 `await collect({pageRegion, pageTotal, requestUrl, regionKey, regionValue})`。pageRegion 为实际选中区域名，pageTotal 为页面总数（整数），requestUrl 为本次列表请求的同源路径和查询参数，禁止携带令牌、Cookie。若页面用查询参数限定东区，必须传真实参数名 regionKey 和对应字符串 regionValue；若由会话限定且请求无此参数，省略二者。沿用页面过滤条件，仅调整分页。页面、API、采集总数必须一致；明细 region_info.name 或 sales_region_names 必须能精确识别东区。若实际字段是省市、子区或多区，先核实映射，不能猜测或绕过。仅支持东区已过期待跟进，其他范围需先重新核实与适配。无需重用旧版无范围元数据的 JSON。

统一按北京时间 YYYY-MM-DD 比较，缺少客户、产品或日期进入复核。一边有序列号、一边无且组合键相同，不盲目新增。跨销售不迁移。复核清单行号从源数据第 1 条算起。脚本只校验导出中可识别的销售表及工作表名称；页面身份、格式、权限、完整性与并发状态需额外核实。新增行中人工列均留空。
