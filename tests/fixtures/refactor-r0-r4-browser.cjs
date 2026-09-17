/* Explicit synthetic browser runner; existing Playwright/Chrome, no installs. */
const {chromium} = require('/Users/myloan/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const {spawn,execFileSync} = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const repo = path.resolve(__dirname, '../..');
const {createEvidenceDirectory, recordSources}=require('./evidence-output.cjs');
const out=createEvidenceDirectory(repo, 'r4-positive');
recordSources(repo,out);
const origin = 'http://127.0.0.1:8779';
const key = 'synthetic-personal-os-ux';
fs.mkdirSync(out, {recursive:true});
const readOnly=process.argv.includes('--read-only');
const report = {asset_urls:[],stale_cache_hits:0,contrast:[],keyboard:[],rendering_only:readOnly,mode:process.argv.includes('--work-only')?'work-only':'full',synthetic:true, real_data:0, model:0, external:[], errors:[], console:[], cells:[], screenshots:[], journeys:[], cleanup:[]};
const pause = ms => new Promise(r=>setTimeout(r,ms));
async function screenshot(page,name) { await page.screenshot({path:path.join(out,name+'.png'),fullPage:false,animations:'disabled'});report.screenshots.push(name+'.png'); }
async function connect(page) {
 await page.goto(origin+'/dashboard#profile');
 await page.waitForLoadState('networkidle');
 await page.locator('#apiKey').fill(key);
 await page.locator('#applyApiKeyButton').click();
 await page.waitForFunction(()=>document.querySelector('#status')?.dataset.connectionState==='online',{},{timeout:15000});
}
async function run(profile) {
 let output='';
 const server=spawn(path.join(repo,'.venv/bin/python'),['-m','tests.visual_personal_os_ux_app','--profile',profile,'--port','8779'],{cwd:repo,env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'},stdio:['ignore','pipe','pipe']});
 server.stdout.on('data',d=>output+=d);server.stderr.on('data',d=>output+=d);
 let browser;
 try {
  let ready=false;
  for(let i=0;i<60;i++){ if(server.exitCode!==null) throw Error('synthetic_server_start_failed: '+output);try{if((await fetch(origin+'/health')).ok){ready=true;break;}}catch{} await pause(200); }
  assert(ready,'synthetic health readiness');
  browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
  const context=await browser.newContext({viewport:{width:1440,height:1000},timezoneId:'Asia/Ho_Chi_Minh'});
  await context.route('**/*', async route=>{
    const u=new URL(route.request().url());
    if(u.origin!==origin){report.external.push(u.origin);return route.abort();}
    if(u.pathname.endsWith('.js')) {
      report.asset_urls.push(u.pathname+u.search);
      if(/^20\d{6}-/.test(u.searchParams.get('v')||'')) {
        const old=execFileSync('git',['show','487bea3:src/interfaces'+u.pathname],{cwd:repo,stdio:['ignore','pipe','ignore']});
        report.stale_cache_hits++;
        return route.fulfill({status:200,contentType:'text/javascript',body:old});
      }
    }
    return route.continue();
  });
  const page=await context.newPage();
  page.on('pageerror',e=>report.errors.push(e.message));
  page.on('console',m=>{if(['error','warning'].includes(m.type()))report.console.push({profile,type:m.type(),text:m.text().slice(0,160)});});
  await connect(page);
  if(profile==='local_full') {
   if(!readOnly){
   await page.locator('[data-panel="today"]').click();
   const root=page.locator('#personalOsWorkspace');
   await root.locator('[data-load-sources]').click();
   await root.locator('[name="target_note"] option').filter({hasText:'synthetic.md'}).waitFor({state:'attached'});
   for(const [name,value] of Object.entries({outcome:'Synthetic UX task',acceptance:'Preserve other section',latest:'Synthetic instruction'})) await root.locator(`[name="${name}"]`).fill(value);
   await root.locator('[data-begin] button').click();
   await root.locator('[data-result]').waitFor({state:'visible'});
   for(const [name,value] of Object.entries({deliverable:'Synthetic result',evidence:'Synthetic local check',result_acceptance:'Preserved section',replacement:'UX synthetic replacement\n[[Reference]]\nTiếng Việt <script>inert</script>',next_action:'Review once'}))await root.locator(`[name="${name}"]`).fill(value);
   await root.locator('[data-result] button').click();
   await page.locator('[data-approval-decision="once"]').waitFor();
   await screenshot(page,'local-pending-desktop');
   assert((await page.locator('#approval-list').innerText()).toLocaleLowerCase('vi-VN').includes('chưa kiểm chứng'));
   await page.setViewportSize({width:390,height:844});
   await screenshot(page,'local-pending-mobile');
   await page.locator('[data-approval-decision="once"]').click();
   await root.locator('[role="status"]').filter({hasText:'Đã áp dụng'}).waitFor();
   await root.locator('[data-check-status]').click();
   await root.locator('[role="status"]').filter({hasText:'đã xác minh'}).waitFor();
   await screenshot(page,'local-applied-mobile');
   report.journeys.push('local-human UI source → context → result → diff → approve → status readback');
   await page.locator('[data-panel="todos"]').click();
   assert.equal(await page.locator('[data-todo-empty-action="create"]').count(),0,'no-model CTA');
   }
   // Reset captured business-source focus before the independent rendering matrix.
   await page.reload({waitUntil:'networkidle'});
   await page.waitForFunction(()=>document.querySelector('#status')?.dataset.connectionState==='online');
   const routes=['today','todos','inbox','projects','pomodoro','chat','knowledge-search','calendar','notes','morning-briefings','cloud-handoff','memories','profile'];
   // Existing three themes, all shared navigation routes, desktop/mobile and reflow.
   for(const theme of ['clean','cloudy','focus'])for(const size of [{width:1440,height:1000},{width:390,height:844},{width:720,height:1000}]){
    await page.setViewportSize(size);
    await page.evaluate(theme=>document.documentElement.dataset.appearanceTheme=theme,theme);
    for(const route of routes){
     await page.evaluate(route=>{location.hash=route;},route);
     await page.locator(`#${route}.active`).waitFor();
     const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);
     report.cells.push({theme,width:size.width,route,overflow});assert(!overflow,`overflow ${theme} ${size.width} ${route}`);
    }
    await page.evaluate(()=>{location.hash='today';});
    await screenshot(page,`${theme}-${size.width}-today`);
    const measured = await page.evaluate(() => {
      const rgba = value => (value.match(/[\d.]+/g)||[]).map(Number);
      const over = (a,b) => a.slice(0,3).map((v,i)=>v*(a[3]??1)+b[i]*(1-(a[3]??1)));
      const luminance = rgb => rgb.map(v=>{v/=255;return v<=0.04045?v/12.92:((v+0.055)/1.055)**2.4;}).reduce((sum,v,i)=>sum+v*[0.2126,0.7152,0.0722][i],0);
      return [...document.querySelectorAll('#personalOsWorkspace label, #personalOsWorkspace button, #primaryNavigation button')].filter(e=>e.getClientRects().length&&!e.disabled).map(e=>{
        let bg=[255,255,255];const parents=[];for(let n=e;n;n=n.parentElement)parents.push(n);
        for(const n of parents.reverse())bg=over(rgba(getComputedStyle(n).backgroundColor),bg);
        const fg=over(rgba(getComputedStyle(e).color),bg);const a=luminance(fg),b=luminance(bg);
        return {text:e.textContent.trim().slice(0,60),ratio:(Math.max(a,b)+.05)/(Math.min(a,b)+.05)};
      });
    });
    report.contrast.push({theme,width:size.width,measured});
    assert(measured.every(item=>item.ratio>=4.5), `contrast ${theme} ${size.width}`);
    // Rendering-only negative states: no business requests are made in this matrix.
    for(const state of ['delete','empty','pending','applied','conflict','expired','needs_review','offline','auth_required']) {
     await page.evaluate(async ({state})=>{
      const messages={empty:'Không có hành động chờ duyệt.',pending:'Chờ duyệt · nguồn vừa đọc',applied:'Đã áp dụng · đã xác minh đọc lại',conflict:'Nguồn đã thay đổi. Đọc lại nguồn và dựng diff mới.',expired:'Hết hạn. Giữ bản nháp và đọc lại nguồn.',needs_review:'Cần kiểm tra kết quả ghi. Không gửi lại.',offline:'Mất kết nối. Kết quả chưa rõ; kiểm tra trạng thái.',auth_required:'Nhập mã kết nối trong Cài đặt.'};
      const release=new URL(document.querySelector('script[src*="app.js"]').src).search;
      const {renderApprovalMarkup}=await import('/static/js/approval-view.js'+release);
      const pending={id:'synthetic-render-only',allow_always:false,presentation:{title:'Synthetic note · Proposal',description:'Bằng chứng Work chưa kiểm chứng.',impact:'Chỉ sửa section đã chọn.',can_approve:false,fields:[{label:'Exact diff',format:'diff',value:'--- synthetic.md\n+++ synthetic.md\n@@ -1 +1 @@\n-Cũ\n+Tiếng Việt [[Reference]] <script>inert</script>\n'+Array.from({length:60},(_,i)=>`+Dòng synthetic ${i}\n`).join('')}]}};
      const deletion={id:'synthetic-render-delete',allow_always:false,presentation:{title:'Xóa sự kiện lịch',description:'Synthetic canonical summary · rendering fixture',impact:'Xóa vĩnh viễn sự kiện đã chọn.',can_approve:true,destructive:true,approve_label:'Xóa sự kiện này',fields:[{label:'Tiêu đề',value:'Synthetic calendar UX'},{label:'Bắt đầu',value:'16/09/2026 lúc 09:00 (UTC+07:00)'},{label:'Kết thúc',value:'16/09/2026 lúc 09:30 (UTC+07:00)'},{label:'Địa điểm',value:'Synthetic room'}]}};
      document.querySelector('#approval-list').innerHTML=renderApprovalMarkup(state==='delete'?[deletion]:state==='pending'?[pending]:[]);
      document.querySelector('#actionCenter').hidden=false;
      document.querySelector('#actionCenterStatus').textContent=messages[state];
     },{state});
     const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);assert(!overflow);
     await screenshot(page,`${theme}-${size.width}-${state}`);
     if(state==='delete') {
       const contrast=await page.locator('.approval-button.button-danger').evaluate(e=>{
         const css=getComputedStyle(e);const rgb=v=>v.match(/[\d.]+/g).slice(0,3).map(Number);
         const lum=v=>rgb(v).map(x=>{x/=255;return x<=.04045?x/12.92:((x+.055)/1.055)**2.4;}).reduce((s,x,i)=>s+x*[.2126,.7152,.0722][i],0);
         const a=lum(css.color),b=lum(css.backgroundColor);return(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
       });
       report.contrast.push({theme,width:size.width,measured:[{text:'Xóa sự kiện này',ratio:contrast}]});assert(contrast>=4.5,'destructive CTA contrast');
     }
    }
    await page.locator('#closeActionCenterButton').click();
    await page.locator('#actionCenterButton').focus();await page.keyboard.press('Enter');await page.keyboard.press('Escape');
    const focusOk=await page.locator('#actionCenterButton').evaluate(e=>document.activeElement===e);
    report.keyboard.push({theme,width:size.width,focus_return:focusOk});assert(focusOk,'focus return');
   }
  } else if(readOnly) {
   for(const theme of ['clean','cloudy','focus'])for(const size of [{width:1440,height:1000},{width:390,height:844},{width:720,height:1000}]) {
    await page.setViewportSize(size);await page.evaluate(theme=>document.documentElement.dataset.appearanceTheme=theme,theme);
    for(const route of ['calendar','todos']) {
     await page.evaluate(route=>{location.hash=route;},route);await page.locator(`#${route}.active`).waitFor();
     const form=route==='calendar'?'#remoteCalendarCreateForm':'#remoteTodoCreateForm';await page.locator(form).waitFor({state:'visible'});
     assert.equal(await page.locator(`${form} input, ${form} textarea`).evaluateAll(items=>items.filter(e=>!e.labels?.length).length),0,'field labels');
     const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1);assert(!overflow);
     report.cells.push({theme,width:size.width,route,overflow});await screenshot(page,`${theme}-${size.width}-${route}-form`);
    }
   }
  } else {
   await page.locator('#navMore summary').click();await page.locator('[data-panel="calendar"]').click();
   await page.locator('#remoteCalendarCreateForm').waitFor({state:'visible'});
   const tomorrow=new Date(Date.now()+86400000).toLocaleDateString('en-CA',{timeZone:'Asia/Ho_Chi_Minh'});
   await page.locator('#remoteCalendarTitle').fill('Synthetic calendar UX');
   await page.locator('#remoteCalendarStart').fill(tomorrow+'T09:00');await page.locator('#remoteCalendarEnd').fill(tomorrow+'T09:30');
   await page.locator('#remoteCalendarLocation').fill('Synthetic room');
   await screenshot(page,'calendar-form-desktop');
   await page.locator('#remoteCalendarCreateForm button').click();await page.locator('[data-approval-decision="once"]').waitFor();
   assert((await page.locator('#approval-list').innerText()).includes('09:00'));
   await page.locator('[data-approval-decision="once"]').click();
   await page.locator('#remoteCalendarStatus').filter({hasText:'Đã tạo'}).waitFor();
   await page.locator('[data-resource-action="delete_local_calendar_event"]').click();
   await page.locator('[data-approval-decision="once"]').waitFor();
   assert((await page.locator('#approval-list').innerText()).includes('Synthetic calendar UX'));
   await page.setViewportSize({width:390,height:844});await screenshot(page,'calendar-delete-mobile');
   await page.getByRole('button',{name:'Xóa sự kiện này',exact:true}).click();
   await page.locator('#remoteCalendarStatus').filter({hasText:'Đã xóa'}).waitFor();
   assert.equal(await page.locator('[data-resource-action="delete_local_calendar_event"]').count(),0);
   await screenshot(page,'calendar-deleted-mobile');
   await page.locator('[data-panel="todos"]').click();await page.locator('#remoteTodoCreateForm').waitFor({state:'visible'});
   await page.locator('#remoteTodoCreateTitle').fill('Synthetic todo UX');await page.locator('#remoteTodoCreateForm button').click();
   await page.locator('[data-approval-decision="once"]').click();await page.locator('#remoteTodoCreateStatus').filter({hasText:'Đã tạo'}).waitFor();
   await page.locator('[data-todo-action="complete_todo"]').click();await page.locator('[data-approval-decision="once"]').click();
   await page.locator('#remoteTodoCreateStatus').filter({hasText:'Đã hoàn thành'}).waitFor();
   await screenshot(page,'todo-completed-mobile');
   report.journeys.push('Calendar UI preview → create → delete; Todo UI preview → create → complete; terminal form/list equality');
  }
  const moduleUrls=report.asset_urls.filter(u=>u.includes('?'));
  const identities=new Map();for(const u of moduleUrls){const path=u.split('?')[0];if(identities.has(path))assert.equal(identities.get(path),u,'one module URL per release');else identities.set(path,u);}
  assert.equal(report.stale_cache_hits,0,'new release must not consume cached old modules');
  await context.close();
 } finally {
  let terminal=null;
  try { terminal=await (await fetch(origin+'/health',{headers:{'X-UX-Evidence':key}})).json(); }catch{}
  if(browser)await browser.close();
  if(server.exitCode===null){server.kill('SIGTERM');await new Promise(resolve=>server.once('exit',resolve));}
  const root=output.match(/SYNTHETIC_ROOT (\/private\/tmp\/personal-os-ux-[a-zA-Z0-9_-]+)/)?.[1];
  if(root)fs.rmSync(root,{recursive:true,force:true});
  report.cleanup.push({profile,server_exit:server.exitCode,signal:server.signalCode,temporary_removed:!!root&&!fs.existsSync(root),terminal});
 }
}
(async()=>{try{if(!process.argv.includes('--work-only'))await run('local_full');await run('tailnet_work_write');assert.equal(report.errors.length,0);assert.equal(report.external.length,0);report.status='PASS';}catch(e){report.status='FAIL';report.failure=String(e.stack).slice(0,3000);process.exitCode=1;}finally{fs.writeFileSync(path.join(out,'result.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({status:report.status,failure:report.failure,cells:report.cells.length,screenshots:report.screenshots.length,cleanup:report.cleanup}));}})();
