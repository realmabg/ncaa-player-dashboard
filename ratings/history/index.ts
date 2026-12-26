// Read-only recovery of accepted 2026–27 basketball inputs for the personal workflow.
import postgres from 'npm:postgres@3.4.8'
import { createRemoteJWKSet, jwtVerify } from 'npm:jose@6'

const issuer = 'https://token.actions.githubusercontent.com'
const keys = createRemoteJWKSet(new URL(issuer + '/.well-known/jwks'))
const repo = 'realmabg/ncaa-player-dashboard'
const db = postgres(Deno.env.get('SUPABASE_DB_URL')!, {
  max: 1, prepare: false, connect_timeout: 5, idle_timeout: 5,
})

Deno.serve(async (req) => {
  if (req.method !== 'POST') return new Response(null, {status: 405})
  const jwt = req.headers.get('Authorization')?.match(/^Bearer (\S+)$/)?.[1]
  if (!jwt) return new Response(null, {status: 401})
  try {
    const {payload: p} = await jwtVerify(jwt, keys, {
      issuer, audience: 'personal-ratings-history', algorithms: ['RS256'],
      requiredClaims: ['exp', 'iat'], maxTokenAge: '5m',
    })
    if (p.repository_id !== '1230357746' || p.repository_owner_id !== '149910120' ||
        p.repository !== repo || p.ref !== 'refs/heads/main' ||
        p.workflow_ref !== repo + '/.github/workflows/daily-ratings.yml@refs/heads/main' ||
        !['workflow_dispatch','schedule'].includes(String(p.event_name))) {
      return new Response(null, {status: 403})
    }
  } catch {
    return new Response(null, {status: 401})
  }
  const games = await req.json().catch(() => null)
  if (!Array.isArray(games) || !games.length || games.length > 20 ||
      !games.every(g => typeof g === 'string' && /^(espn|ncaa):[0-9]{1,15}$/.test(g))) {
    return new Response(null, {status: 400})
  }
  try {
    const rows = await db.begin('read only', async sql => sql`
      select i.game_key, i.metric, i.revision, i.rows, i.accepted_at,
             g.game_date::text, g.home_team_id, g.away_team_id, g.home_score, g.away_score, s.excluded_rows,
             jsonb_strip_nulls(jsonb_build_object(
               'team_rebounds', i.evidence->'team_rebounds',
               'team_rebounds_with_turnovers', i.evidence->'team_rebounds_with_turnovers',
               'minutes_disputes', i.evidence->'minutes_disputes',
               'sportsdataverse_review', i.evidence->'sportsdataverse_review',
               'selected', i.evidence->'selected'
             )) as evidence
      from ratings.accepted_inputs i
      join ratings.games g using(season,game_key)
      join ratings.game_metric_status s using(season,game_key,metric)
      where i.season=2027 and i.game_key in ${sql(games)}
    `)
    return Response.json(rows, {headers: {'Cache-Control': 'no-store'}})
  } catch {
    return new Response('History query failed', {status: 502})
  }
})
