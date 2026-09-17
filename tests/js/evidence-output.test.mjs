import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createRequire } from 'node:module';
const {createEvidenceDirectory,writeEvidence}=createRequire(import.meta.url)('../fixtures/evidence-output.cjs');
test('evidence runs are unique and cannot overwrite existing directory or result',()=>{
 const repo=fs.mkdtempSync(path.join(os.tmpdir(),'evidence-output-test-'));
 try {
  const a=createEvidenceDirectory(repo,'first',[]),b=createEvidenceDirectory(repo,'first',[]);
  assert.notEqual(a,b);writeEvidence(a,'result.json',{original:true});
  const before=fs.readFileSync(path.join(a,'result.json'));
  assert.throws(()=>createEvidenceDirectory(repo,'collision',['--output-dir',a]),{code:'EEXIST'});
  assert.throws(()=>writeEvidence(a,'result.json',{original:false}),{code:'EEXIST'});
  assert.throws(()=>writeEvidence(a,'../result.json',{}),/evidence_name_invalid/);
  assert.deepEqual(fs.readFileSync(path.join(a,'result.json')),before);
 } finally {fs.rmSync(repo,{recursive:true,force:true});}
});
