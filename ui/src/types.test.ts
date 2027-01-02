import { spawnSync } from 'node:child_process'
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { expect, test } from 'vitest'

const here = (p: string) => fileURLToPath(new URL(p, import.meta.url))

const TYPES: Record<string, string> = {
  'projects': 'Projects',
  'project-new': 'Card',
  'project': 'Detail',
  'recording-check': 'RecordingCheck',
  'recording-check-bad': 'RecordingCheck',
  'models': 'Job',
  'shots': 'Shots',
  'links': 'Links',
  'jobs': 'Jobs',
  'job-start': 'Job',
  'job-stop': 'Job',
  'script': 'Script',
  'scenes': 'Scenes',
  'cut': 'Cut',
  'color': 'Color',
  'sound': 'Sound',
  'sound-level': 'SoundLevel',
  'color-default': 'Color',
  'color-tables': 'ColorTables',
  'creative': 'Creative',
  'library-file': 'LibraryFile',
  'exports': 'Exports',
  'cover': 'CoverState',
  'error': 'ApiFailure',
  'error-refused': 'ApiFailure'
}

const check = (code: string): string => { // what tsc says of it
  // in src: an imported JSON has its strings widened, so the answers go in as literals
  const dir = mkdtempSync(here('./.fixtures-'))
  try {
    writeFileSync(`${dir}/check.ts`, code)
    const r = spawnSync(process.execPath, [
      here('../node_modules/@typescript/native/bin/tsc'), '--noEmit', '--ignoreConfig', '--strict', '--skipLibCheck',
      '--module', 'esnext', '--moduleResolution', 'bundler', '--target', 'es2023', '--types', '', `${dir}/check.ts`
    ], { encoding: 'utf8' })
    return r.status === 0 ? '' : r.stdout + r.stderr || `tsc ended with ${r.status}`
  }
  finally {
    rmSync(dir, { recursive: true })
  }
}

test('the example answers are what types.ts says', { timeout: 60000 }, () => {
  const dir = here('../../tests/server/fixtures/api/')
  const names = readdirSync(dir).map(f => f.replace('.json', ''))
  expect(names.sort()).toEqual(Object.keys(TYPES).sort())
  const head = 'import type * as T from "../types";\n'
  const answers = names.map((n, i) => `export const x${i}: T.${TYPES[n]} = ${readFileSync(`${dir}${n}.json`, 'utf8')};`)
  expect(check(head + answers.join('\n'))).toBe('')
  expect(check(`${head}export const x: T.SoundLevel = { on: 1, off: "2" };`)).toContain('TS2322') // it does look
})
