// Offline characterization of the installed n8n implementation, synthetic sink.
// No n8n service, database, credentials or live execution is started.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const root = path.resolve(__dirname, '../../../.n8n-toolchain/node_modules/n8n');
const { ExecutionPersistence } = require(path.join(root, 'dist/executions/execution-persistence.js'));
const version = require(path.join(root, 'package.json')).version;

test('installed n8n creates parent payload before terminal save settings apply', async () => {
  assert.equal(version, '2.37.7', 'requalify installed version drift');
  const writes = [];
  const tx = {
    insert: async (_, entity) => { writes.push({entity}); return {identifiers:[{id:'1'}]}; },
    update: async () => {},
  };
  const receiver = {
    storageConfig:{modeTag:'db'},
    executionRepository:{runInTransaction:async (_, fn) => fn(tx)},
    reclaimTombstone:async () => null,
    trackWrite:async (_, __, fn) => fn(),
    writeData:async (_, __, bundle) => {writes.push({bundle}); return 100;},
    deleteReclaimedTombstoneData:async () => {},
  };
  await ExecutionPersistence.prototype.create.call(receiver, {
    data:{startData:{},resultData:{runData:{synthetic:[{data:{main:[[{json:{marker:'SYNTHETIC_T11'}}]]}}]}}},
    mode:'trigger',finished:false,status:'new',
    workflowData:{id:'synthetic',name:'Synthetic',nodes:[],connections:{},
      settings:{saveDataSuccessExecution:'none',saveDataErrorExecution:'none',
        saveManualExecutions:false,saveExecutionProgress:false}},
  });
  assert.ok(writes.some(x => x.bundle?.data.includes('SYNTHETIC_T11')));
  assert.equal(writes[0].entity.status,'new');
});
