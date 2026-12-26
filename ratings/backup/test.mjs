import assert from 'node:assert/strict'
import {runBackup} from './backup.mjs'
const now = new Date('2026-12-25T16:45:00Z')
const missing = async () => new Response('', {status:503})
assert.equal((await runBackup({now, getToken:async()=>null, fetcher:missing})).result, 'credential_required')
for (const busy of [true,false]) {
  let count = 0
  const fetcher = async (url, options) => {
    assert.ok(url.includes('/realmabg/ncaa-player-dashboard/'))
    if (url.includes('/ratings-data/')) return missing()
    assert.ok(url.includes('/daily-ratings.yml/'))
    if (options.method === 'POST') {
      count++
      assert.deepEqual(JSON.parse(options.body), {ref:'main',inputs:{only_if_stale:'true'}})
      return new Response(null,{status:204})
    }
    return Response.json({workflow_runs:busy?[{event:'schedule',id:1}]:[]})
  }
  const result = await runBackup({now, getToken:async()=>'test', fetcher})
  assert.equal(result.result,busy?'already_running':'dispatched')
  assert.equal(count,busy?0:1)
}
const unreachable = async () => { throw new Error('timeout') }
assert.equal((await runBackup({now, getToken:async()=>null, fetcher:unreachable})).result, 'credential_required')
