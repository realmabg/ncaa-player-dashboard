const repo = 'realmabg/ncaa-player-dashboard'
const workflow = `https://api.github.com/repos/${repo}/actions/workflows/daily-ratings.yml`
const feed = `https://raw.githubusercontent.com/${repo}/ratings-data/player-ratings.csv`
const efficiency = [
  'three', 'two', 'ft', 'ast', 'orb', 'drb', 'tov', 'stl', 'blk', 'foul',
  'personal_tov', 'fga', 'fta', 'share', 'usage', 'three_freq', 'two_freq', 'ftr',
]
const activeStatuses = ['queued', 'in_progress', 'waiting', 'pending', 'requested']
const headers = {
  Accept: 'application/vnd.github+json',
  'X-GitHub-Api-Version': '2026-03-10',
}

export function previousPacificDate(now) {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/Los_Angeles', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(now)
  const date = Object.fromEntries(parts.map(({ type, value }) => [type, value]))
  return new Date(Date.UTC(+date.year, +date.month - 1, +date.day - 1)).toISOString().slice(0, 10)
}

function csvFields(line) {
  return line.split(/,(?=(?:[^"]*"[^"]*")*[^"]*$)/)
    .map((field) => field.replace(/^"|"$/g, '').replaceAll('""', '"'))
}

export async function publishedCutoff(response) {
  if (!response.ok || !response.body) return null
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let prefix = ''
  try {
    while (prefix.length < 65536 && prefix.split('\n', 3).length < 3) {
      const { done, value } = await reader.read()
      if (done) break
      prefix += value
    }
  } finally {
    await reader.cancel().catch(() => {})
  }
  const [header, row] = prefix.split(/\r?\n/, 3)
  if (!header || !row) return null
  const values = csvFields(row)
  const fields = Object.fromEntries(csvFields(header).map((name, index) => [name, values[index]]))
  const isDate = (value) => /^\d{4}-\d{2}-\d{2}$/.test(value ?? '')
  const expected = Number(fields.expected_games)
  if (!Number.isInteger(expected) || expected < 1 ||
      Number(fields.bpm_games_included) !== expected || Number(fields.rapm_games_included) !== expected ||
      !isDate(fields.through_date) || !isDate(fields.efficiency_through_date) ||
      fields.efficiency_through_date !== fields.bpm_through_date ||
      !Number.isFinite(Date.parse(fields.calculated_at)) ||
      !efficiency.every((name) => Object.hasOwn(fields, `actual_${name}`))) return null
  return fields.through_date
}

export async function runBackup({ getToken, fetcher = fetch, now = new Date() }) {
  const expected = previousPacificDate(now)
  const csv = await fetcher(`${feed}?watchdog=${now.getTime()}`, {
    headers: { 'Cache-Control': 'no-cache' },
    signal: AbortSignal.timeout(10000),
  }).catch(() => null)
  const cutoff = csv ? await publishedCutoff(csv).catch(() => null) : null
  if (cutoff && cutoff >= expected) return { result: 'current', expected, cutoff }

  const token = await getToken()
  if (!token) return { result: 'credential_required', expected, cutoff }
  const authenticated = { ...headers, Authorization: `Bearer ${token}` }
  const runs = await Promise.all(activeStatuses.map(async (status) => {
    const response = await fetcher(`${workflow}/runs?branch=main&status=${status}&per_page=100`, {
      headers: authenticated,
      signal: AbortSignal.timeout(10000),
    })
    if (!response.ok) throw new Error(`GitHub run lookup failed with HTTP ${response.status}`)
    return (await response.json()).workflow_runs
  }))
  const active = runs.flat().find((run) => ['schedule', 'workflow_dispatch'].includes(run.event))
  if (active) return { result: 'already_running', expected, cutoff, run_id: active.id }

  const response = await fetcher(`${workflow}/dispatches`, {
    method: 'POST',
    headers: { ...authenticated, 'Content-Type': 'application/json' },
    body: JSON.stringify({ ref: 'main', inputs: { only_if_stale: 'true' } }),
    signal: AbortSignal.timeout(10000),
  })
  if (!response.ok) throw new Error(`GitHub dispatch failed with HTTP ${response.status}`)
  const run = response.status === 204 ? {} : await response.json()
  return { result: 'dispatched', expected, cutoff, run_id: run.workflow_run_id }
}
