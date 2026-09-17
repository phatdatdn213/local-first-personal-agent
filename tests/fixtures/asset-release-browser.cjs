/* Real Chromium HTTP cache across two releases; no route interception/cache simulation. */
const {chromium}=require('/Users/myloan/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const {spawn}=require('node:child_process');const fs=require('node:fs');const path=require('node:path');const assert=require('node:assert/strict');
const {createEvidenceDirectory,recordSources,writeEvidence}=require('./evidence-output.cjs');
const repo=path.resolve(__dirname,'../..'),out=createEvidenceDirectory(repo,'asset-release');recordSources(repo,out);
const origin='http://127.0.0.1:8784',key='synthetic-personal-os-ux';
const report={synthetic:true,real_data:0,model:0,external:[],errors:[],posts:[],phases:[],screenshots:[]};
const pause=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{let output='',browser;const server=spawn(repo+'/.venv/bin/python',['-m','tests.visual_personal_os_ux_app','--profile','tailnet_work_write','--port','8784','--asset-release-test'],{cwd:repo,env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'},stdio:['ignore','pipe','pipe']});server.stdout.on('data',d=>output+=d);server.stderr.on('data',d=>output+=d);
try {
 let ready=false;for(let i=0;i<60;i++){try{if((await fetch(origin+'/health')).ok){ready=true;break}}catch{}if(server.exitCode!==null)throw Error('fixture_exited');await pause(200)}assert(ready);
 browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
 const context=await browser.newContext({viewport:{width:1440,height:1000}});const page=await context.newPage();
 page.on('pageerror',e=>report.errors.push(e.message));page.on('request',r=>{const u=new URL(r.url());if(u.protocol==='http:'||u.protocol==='https:'){if(u.origin!==origin)report.external.push(u.origin);if(r.method()==='POST')report.posts.push(u.pathname.replace(/[0-9a-f]{32}/g,'ID'));}});
 const cdp=await context.newCDPSession(page);await cdp.send('Network.enable');await cdp.send('Network.setCacheDisabled',{cacheDisabled:false});let responses=[];const memoryCache=new Set();cdp.on('Network.requestServedFromCache',e=>memoryCache.add(e.requestId));
 cdp.on('Network.responseReceived',e=>{const u=new URL(e.response.url);if(u.pathname.startsWith('/static/'))responses.push({url:u.pathname+u.search,disk_cache:!!e.response.fromDiskCache,memory_cache:memoryCache.has(e.requestId),status:e.response.status})});
 async function visit(name,marker){responses=[];await page.goto('about:blank');await page.goto(origin+'/dashboard#profile',{waitUntil:'networkidle'});if(name==='cold-A'){await page.locator('#apiKey').fill(key);await page.locator('#applyApiKeyButton').click()}
 await page.waitForFunction(()=>document.querySelector('#status')?.dataset.connectionState==='online',null,{timeout:10000});
 const probe=await page.evaluate(()=>globalThis.__assetProbe);assert.deepEqual(probe,{loads:1,release:marker});
 const version=await page.locator('script[src*="/app.js"]').getAttribute('src');
 report.phases.push({name,version,probe,responses:[...responses]});return version.split('?v=')[1];}
 const a=await visit('cold-A','A');await visit('warm-A','A');assert(report.phases[1].responses.filter(r=>r.disk_cache||r.memory_cache).length>50,'real warmed HTTP cache must be exercised');
 const switched=await fetch(origin+'/__fixture/release',{method:'POST',headers:{'X-UX-Evidence':key}});assert.equal(switched.status,200);
 const b=await visit('new-B-with-A-cache','B');assert.notEqual(a,b);assert(report.phases[2].responses.every(r=>r.url.endsWith('?v='+b)&&r.status===200));
 const identities=new Map();for(const r of report.phases[2].responses){const p=r.url.split('?')[0];assert(!identities.has(p)||identities.get(p)===r.url);identities.set(p,r.url)}
 const stateShared=await page.evaluate(async v=>{const caps=await import('/static/js/access-capabilities.js?v='+v);const {state}=await import('/static/js/state.js?v='+v);return caps.currentAccessCapabilities()?.profile==='tailnet_work_write'&&!!state.apiKey;},b);assert(stateShared);
 await page.locator('[data-panel="todos"]').click();await page.locator('#remoteTodoCreateTitle').fill('Synthetic cached Todo');await page.locator('#remoteTodoCreateForm button').click();await page.locator('[data-approval-decision="once"]').click();await page.locator('#remoteTodoCreateStatus').filter({hasText:'Đã tạo'}).waitFor();
 const before=report.posts.length;await page.locator('[data-todo-action="complete_todo"]').click();await page.locator('[data-approval-decision="once"]').waitFor();
 assert.deepEqual(report.posts.slice(before),['/todos/proposals']);assert(!report.posts.includes('/chat'));
 const todos=await(await fetch(origin+'/todos',{headers:{'X-API-Key':key}})).json();assert.equal(todos.length,1);assert.equal(todos[0].status,'active');
 await page.screenshot({path:path.join(out,'cached-complete-preview.png')});report.screenshots.push('cached-complete-preview.png');
 report.single_proposal_no_auto_approve=true;report.shared_state=true;report.real_cache=true;assert.deepEqual(report.errors,[]);assert.deepEqual(report.external,[]);report.status='PASS';
}catch(e){report.status='FAIL';report.failure=String(e.stack).slice(0,2400);process.exitCode=1}
finally{if(browser)await browser.close();if(server.exitCode===null){const exited=new Promise(r=>server.once('exit',r));server.kill('SIGTERM');await exited}const root=output.match(/SYNTHETIC_ROOT (\/private\/tmp\/personal-os-ux-[^\s]+)/)?.[1];if(root)fs.rmSync(root,{recursive:true,force:true});report.temporary_removed=!!root&&!fs.existsSync(root);writeEvidence(out,'result.json',report);console.log(JSON.stringify({status:report.status,failure:report.failure,phases:report.phases.map(p=>({name:p.name,assets:p.responses.length,cache_hits:p.responses.filter(r=>r.disk_cache||r.memory_cache).length})),posts:report.posts.length,temporary_removed:report.temporary_removed}));}})();
