/* Synthetic failure injection at HTTP transport, never production or a model. */
const {chromium}=require('/Users/myloan/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const {spawn}=require('node:child_process');
const fs=require('node:fs');const path=require('node:path');const assert=require('node:assert/strict');
const repo=path.resolve(__dirname,'../..'),origin='http://127.0.0.1:8783',key='synthetic-personal-os-ux';
const {createEvidenceDirectory, recordSources}=require('./evidence-output.cjs');
const out=createEvidenceDirectory(repo, 'r4-negative');
recordSources(repo,out);
const report={synthetic:true,real_data:0,model:0,external:0,errors:[],posts:[],scenarios:[]};
const pause=ms=>new Promise(r=>setTimeout(r,ms));
(async()=>{let browser,output='';const server=spawn(repo+'/.venv/bin/python',['-m','tests.visual_personal_os_ux_app','--profile','tailnet_work_write','--port','8783'],{cwd:repo,env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'},stdio:['ignore','pipe','pipe']});server.stdout.on('data',d=>output+=d);server.stderr.on('data',d=>output+=d);
try {
 let ready=false;for(let i=0;i<60;i++){try{if((await fetch(origin+'/health')).ok){ready=true;break}}catch{}if(server.exitCode!==null)throw Error('fixture_exit');await pause(200)}assert(ready);
 browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
 const context=await browser.newContext({viewport:{width:390,height:844}});let drop=false,expired=false,dropped=0,expiryResponses=0;
 await context.route('**/*',async route=>{
  const req=route.request(),u=new URL(req.url());if(u.origin!==origin){report.external++;return route.abort()}
  if(req.method()==='POST')report.posts.push(u.pathname.replace(/[0-9a-f]{32}/g,'ID'));
  if(drop&&u.pathname==='/todos/proposals'&&req.method()==='POST') {drop=false;const response=await route.fetch();assert.equal(response.status(),200);dropped++;return route.abort('failed')}
  if(expired&&u.pathname==='/approvals'&&req.method()==='GET'){expiryResponses++;return route.fulfill({status:404,contentType:'application/json',body:JSON.stringify({detail:'Phiên không tồn tại.'})})}
  return route.continue();
 });
 const page=await context.newPage();page.on('pageerror',e=>report.errors.push(e.message));
 await page.goto(origin+'/dashboard#profile',{waitUntil:'networkidle'});await page.locator('#apiKey').fill(key);await page.locator('#applyApiKeyButton').click();await page.waitForFunction(()=>document.querySelector('#status')?.dataset.connectionState==='online');
 if(!process.argv.includes('--offline-only')) {
 await page.locator('[data-panel="todos"]').click();await page.locator('#remoteTodoCreateTitle').fill('Synthetic uncertain result');await page.locator('#remoteTodoCreateForm button').click();await page.locator('[data-approval-decision="once"]').click();await page.locator('#remoteTodoCreateStatus').filter({hasText:'Đã tạo'}).waitFor();
 drop=true;await page.locator('[data-todo-action="complete_todo"]').click();await page.locator('#remoteTodoCreateStatus').filter({hasText:'Kiểm tra mục Hành động trước khi gửi lại'}).waitFor();
 assert.equal(dropped,1);assert.equal(report.posts.filter(p=>p==='/todos/proposals').length,2);assert.equal(report.posts.filter(p=>p.endsWith('/approve')).length,1);
 const todos=await(await fetch(origin+'/todos',{headers:{'X-API-Key':key}})).json();assert.equal(todos.length,1);assert.equal(todos[0].status,"active");
 await page.screenshot({path:path.join(out,'uncertain-result-mobile.png')});report.scenarios.push('proposal accepted then response lost: one request, no auto-approve/chat/retry, canonical Todo incomplete');
 // A separate controlled 404 read simulates expiry; no repeat of the lost proposal.
 expired=true;await page.reload({waitUntil:'networkidle'});await page.waitForFunction(()=>!sessionStorage.getItem('tro-li-session-id'));assert(expiryResponses>0);
 assert.equal(report.posts.length,3);report.scenarios.push('expired approval session: GET 404 clears session, no mutation retry');
 }
 expired=false;const postCount=report.posts.length;
 if(await page.locator('#closeActionCenterButton').isVisible())await page.locator('#closeActionCenterButton').click();
 await context.setOffline(true);await page.locator('[data-panel="inbox"]').click();await page.waitForFunction(()=>document.documentElement.dataset.dashboardConnectionState==='offline');
 await page.screenshot({path:path.join(out,'offline-mobile.png')});assert.equal(report.posts.length,postCount);report.scenarios.push('offline navigation: explicit offline state, no mutation');
 assert.equal(report.external,0);assert.deepEqual(report.errors,[]);report.status='PASS';await context.close();
}catch(error){report.status='FAIL';report.failure=String(error.stack).slice(0,2400);process.exitCode=1}
finally {if(browser)await browser.close();if(server.exitCode===null){const exited=new Promise(r=>server.once('exit',r));server.kill('SIGTERM');await exited}const root=output.match(/SYNTHETIC_ROOT (\/private\/tmp\/personal-os-ux-[^\s]+)/)?.[1];if(root)fs.rmSync(root,{recursive:true,force:true});report.temporary_removed=!!root&&!fs.existsSync(root);report.server_stopped=server.exitCode!==null||server.signalCode!==null;fs.mkdirSync(out,{recursive:true});fs.writeFileSync(path.join(out,process.argv.includes('--offline-only')?'offline-result.json':'negative-result.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));}})();
