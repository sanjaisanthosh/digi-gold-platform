const { spawnSync } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')
const { parseEnv } = require('node:util')

const VALID_MODES = new Set(['local', 'qa', 'prod'])
const [mode, cmd, ...args] = process.argv.slice(2)

if (!mode || !VALID_MODES.has(mode) || !cmd) {
  console.error('Usage: node scripts/with-env.js <local|qa|prod> <command> [...args]')
  process.exit(1)
}

const projectRoot = path.resolve(path.dirname(process.argv[1]), '..')
const envFile = path.join(projectRoot, `.env.${mode}`)
const fallbackFile = path.join(projectRoot, '.env')

const filesToLoad = []
if (mode === 'local' && fs.existsSync(fallbackFile)) {
  filesToLoad.push(fallbackFile)
}
if (fs.existsSync(envFile)) {
  filesToLoad.push(envFile)
} else if (mode !== 'local') {
  console.error(`Missing ${path.basename(envFile)}. Copy .env.example to ${path.basename(envFile)} first.`)
  process.exit(1)
}

const fileVars = {}
for (const file of filesToLoad) {
  const parsed = parseEnv(fs.readFileSync(file, 'utf8'))
  for (const [key, value] of Object.entries(parsed)) {
    const trimmedKey = key.trim()
    if (trimmedKey) {
      fileVars[trimmedKey] = value
    }
  }
}

const childEnv = {
  ...fileVars,
  ...process.env,
  APP_ENV: process.env.APP_ENV || mode,
  // Prevent @expo/env from loading .env.local during qa/prod runs.
  EXPO_NO_DOTENV: '1',
}

if (cmd === 'expo' || cmd === 'node') {
  const execArgs =
    cmd === 'expo'
      ? [require.resolve('expo/bin/cli', { paths: [projectRoot] }), ...args]
      : args
  const result = spawnSync(process.execPath, execArgs, {
    cwd: projectRoot,
    env: childEnv,
    stdio: 'inherit',
  })
  if (result.error) {
    console.error(result.error)
    process.exit(1)
  }
  process.exit(result.status ?? 0)
}

const result = spawnSync(cmd, args, {
  cwd: projectRoot,
  env: childEnv,
  stdio: 'inherit',
  shell: process.platform === 'win32',
})
if (result.error) {
  console.error(result.error)
  process.exit(1)
}
process.exit(result.status ?? 0)
