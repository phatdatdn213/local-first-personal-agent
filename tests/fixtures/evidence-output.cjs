/* Every invocation owns a fresh evidence directory before any browser/server side effect. */
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

function createEvidenceDirectory(repo, label, argv = process.argv.slice(2)) {
  const root = path.join(repo, 'docs/personal-os/qualification-runs');
  fs.mkdirSync(root, { recursive: true });
  const flag = argv.indexOf('--output-dir');
  let out;
  if (flag >= 0) {
    if (!argv[flag + 1]) throw new Error('evidence_output_argument_missing');
    out = path.resolve(argv[flag + 1]);
    // mkdir without recursive is an exclusive claim; never reuse a prior run.
    fs.mkdirSync(out);
  } else {
    out = fs.mkdtempSync(path.join(root, label + '-'));
  }
  fs.writeFileSync(path.join(out, 'run.json'), JSON.stringify({
    label, created_at: new Date().toISOString(), unique_directory: true,
  }, null, 2) + '\n', { flag: 'wx' });
  console.log('EVIDENCE_DIR ' + out);
  return out;
}
function writeEvidence(out, name, value) {
  if (path.basename(name) !== name) throw new Error('evidence_name_invalid');
  fs.writeFileSync(path.join(out, name), JSON.stringify(value, null, 2) + '\n', { flag: 'wx' });
}
function recordSources(repo, out) {
  const files = [];
  function visit(dir) {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const file = path.join(dir, entry.name);
      if (entry.isSymbolicLink()) throw new Error('source_manifest_symlink');
      if (entry.isDirectory() && entry.name !== '__pycache__') visit(file);
      else if (entry.isFile() && /\.(py|js|mjs|cjs|css|html|svg)$/.test(file)) {
        files.push({ path: path.relative(repo, file), sha256: crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex') });
      }
    }
  }
  visit(path.join(repo, 'src')); visit(path.join(repo, 'tests'));
  files.sort((a, b) => a.path.localeCompare(b.path));
  writeEvidence(out, 'source-manifest.json', { files });
}
module.exports = { createEvidenceDirectory, writeEvidence, recordSources };
