import postgres from 'npm:postgres@3.4.8'
import { timingSafeEqual } from 'node:crypto'
import { runBackup } from './backup.mjs'

// Store the digest here at deployment. The original secret stays in Vault.
const cronDigest = '__PERSONAL_RATINGS_WATCHDOG_SHA256__'
const encoder = new TextEncoder()
const connectionString = Deno.env.get('SUPABASE_DB_URL')
const db = connectionString
  ? postgres(connectionString, { max: 1, prepare: false, connect_timeout: 5, idle_timeout: 5 })
  : null

Deno.serve(async (request) => {
  if (request.method !== 'POST') return new Response(null, { status: 405 })
  const key = request.headers.get('x-personal-ratings-watchdog-key') ?? ''
  if (!/^[a-f0-9]{64}$/.test(key)) return new Response(null, { status: 401 })
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', encoder.encode(key)))
  const digest = Array.from(hash, (value) => value.toString(16).padStart(2, '0')).join('')
  if (cronDigest.length !== digest.length || !timingSafeEqual(encoder.encode(cronDigest), encoder.encode(digest))) {
    return new Response(null, { status: 401 })
  }

  try {
    const result = await runBackup({
      getToken: async () => {
        if (!db) throw new Error('Database connection is unavailable')
        const [secret] = await db`select decrypted_secret from vault.decrypted_secrets
          where name = 'personal_ratings_watchdog_github_token'`
        return secret?.decrypted_secret
      },
    })
    console.info(JSON.stringify(result))
    return Response.json(result)
  } catch (error) {
    // Publish no connection details or credentials in the response or logs.
    const message = error instanceof Error && /^GitHub (run lookup|dispatch) failed with HTTP \d{3}$/.test(error.message)
      ? error.message
      : 'Unable to check or dispatch the ratings refresh'
    console.error(message)
    return Response.json({ result: 'error', message }, { status: 502 })
  }
})
