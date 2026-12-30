// Offline only. No network or browser required.
const vm = require('node:vm'), fs = require('node:fs'), assert = require('node:assert/strict');
const src = fs.readFileSync(__dirname+'/fetch_expired.js','utf8');
const origin='https://csm.fit2cloud.cn';
const args={pageRegion:'东区',pageTotal:3100,regionKey:'region',regionValue:'east',requestUrl:'/api/v1/console/support-info/expired-chat?region=east&expiry_window=expired&reminder_scope=pending'};
function run(mode, override={}) {
  const fetch = async url=>{
    const q=new URL(url,origin).searchParams, page=Number(q.get('page'));
    assert.equal(q.get('region'),'east');
    const items=Array.from({length:100},(_,i)=>({id:mode==='repeat'?i:page*100+i,subscription:{},client:{},region_info:{name:mode==='west'?'西区':'东区'}}));
    return {ok:!(mode==='http'&&page===2),json:async()=>({data:{total:mode==='change'&&page===2?3099:3100,items}})};
  };
  return vm.runInNewContext(src,{URLSearchParams,URL,AbortSignal,location:{origin},fetch})({...args,...override});
}
(async()=>{
  assert.equal((await run()).items.length,3100);
  for (const mode of ['repeat','change','http','west']) await assert.rejects(run(mode));
  for (const opt of [{pageTotal:3101},{regionValue:'west'},{pageRegion:'西区'},{requestUrl:args.requestUrl.replace('pending','all')}]) await assert.rejects(run('',opt));
  console.log('9 offline collection checks passed');
})();
