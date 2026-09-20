// Shared QA configuration. Install dependencies with npm ci before running QA.
const path = require('node:path');

module.exports = {
  python: process.env.AI_OFFICE_PYTHON || 'python',
  browserPath: process.env.AI_OFFICE_BROWSER || (process.platform === 'win32'
    ? path.join(process.env['ProgramFiles(x86)'] || process.env.ProgramFiles || 'C:/Program Files (x86)',
      'Microsoft', 'Edge', 'Application', 'msedge.exe')
    : undefined),
  baseUrl: (process.env.AI_OFFICE_URL || 'http://127.0.0.1:8765').replace(/\/$/, '')
};

if (require.main === module) {
  const command = {
    unit: ['-m', 'unittest', 'discover', '-p', 'test_*.py'],
    roundtrip: ['qa_pilot_roundtrip.py']
  }[process.argv[2]];
  if (!command) throw Error('Use unit or roundtrip');
  const result = require('node:child_process').spawnSync(module.exports.python, [...command, ...process.argv.slice(3)],
    {cwd: __dirname, stdio: 'inherit', windowsHide: true});
  if (result.error) console.error(result.error.message);
  process.exitCode = result.status === null ? 1 : result.status;
}
