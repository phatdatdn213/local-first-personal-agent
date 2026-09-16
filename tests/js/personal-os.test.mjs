import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
const source = await readFile(new URL('../../src/interfaces/static/js/personal-os.js', import.meta.url),'utf8');
const {createPersonalOsWorkspace} = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
function fixture({resultError=null}={}) {
 const nodes=new Map();
 function node(selector) {
  if(!nodes.has(selector))nodes.set(selector,{value:'synthetic',textContent:'',hidden:false,events:{},children:[],addEventListener(k,f){this.events[k]=f;},replaceChildren(){this.children=[];},append(v){this.children.push(v);if(v.value)this.value=v.value;},focus(){this.focused=true;}});
  return nodes.get(selector);
 }
 const root={hidden:true,querySelector:node,querySelectorAll:()=>[],replaceChildren(){nodes.clear();}};
 const calls=[];const tracked=[];let clock=0;
 const workspace=createPersonalOsWorkspace({documentRef:{getElementById:()=>root,createElement:()=>({})},now:()=>clock,
  approvalPort:{captureSource(){},trackStatus:(id)=>tracked.push(id),loadPendingApprovals:async()=>{}},
  apiRequest:async(path,options={})=>{
   calls.push({path,options});
   if(path.endsWith('/sources'))return[{target_note:'synthetic.md',section:'Proposal'}];
   if(path.endsWith('/result')){if(resultError)throw resultError;return{action_id:'action-1'};}
   return{work_id:'a'.repeat(32),expires_in_seconds:1800,context:{source_content:'Synthetic original',latest_boss_input:'Bound instruction'}};
  },
 });
 workspace.refresh({runtimeCapabilities:{personalOsLocal:true}});
 const submit=selector=>node(selector).events.submit({preventDefault(){},submitter:{}});
 async function begin(){await node('[data-load-sources]').events.click();await submit('[data-begin]');}
 return{workspace,nodes,node,calls,tracked,begin,submit,setClock(v){clock=v;}};
}
test('local-human form sends advisory once and backend source identity never comes from form',async()=>{
 const f=fixture();await f.begin();await f.submit('[data-result]');await f.submit('[data-result]');
 const results=f.calls.filter(c=>c.path.endsWith('/result'));
 assert.equal(results.length,1);const body=JSON.parse(results[0].options.body);
 assert.equal(body.advisory.latest_boss_input_applied,'Bound instruction');
 for(const forbidden of ['source','request_id','version','target_note','approved'])assert(!(forbidden in body.advisory));
 assert.deepEqual(f.tracked,['action-1']);
});
test('expired context and uncertain transport preserve draft and prevent duplicate submit',async()=>{
 const expired=fixture();await expired.begin();expired.setClock(1800001);await expired.submit('[data-result]');
 assert.equal(expired.calls.filter(c=>c.path.endsWith('/result')).length,0);
 const uncertain=fixture({resultError:new Error('Kết quả chưa rõ')});await uncertain.begin();
 uncertain.node('[name="replacement"]').value='Keep my draft';await uncertain.submit('[data-result]');await uncertain.submit('[data-result]');
 assert.equal(uncertain.node('[name="replacement"]').value,'Keep my draft');
 assert.equal(uncertain.calls.filter(c=>c.path.endsWith('/result')).length,1);
});
test('validation rejection permits correcting draft; clear removes prior work binding',async()=>{
 const error=Object.assign(new Error('Nội dung chưa hợp lệ'),{status:422});const f=fixture({resultError:error});await f.begin();
 await f.submit('[data-result]');await f.submit('[data-result]');assert.equal(f.calls.filter(c=>c.path.endsWith('/result')).length,2);
 f.workspace.clear();f.workspace.refresh({runtimeCapabilities:{personalOsLocal:true}});await f.submit('[data-result]');
 assert.equal(f.calls.filter(c=>c.path.endsWith('/result')).length,2);
});
