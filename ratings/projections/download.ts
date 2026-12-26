import { createClient } from 'npm:@supabase/supabase-js@2.95.3'
import { timingSafeEqual } from 'node:crypto'

const bucket = 'private-projection-models'
const path = '2027/projection-workspace.tar.gz'
// Deploy with the digest of the read token. Store the token itself in GitHub Secrets.
const downloadDigest = '__PROJECTION_BUNDLE_DOWNLOAD_SHA256__'
const encoder = new TextEncoder()
const projectUrl = Deno.env.get('SUPABASE_URL')!
const storage = createClient(projectUrl, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!, {
  auth: { persistSession: false, autoRefreshToken: false },
}).storage

async function allowed(req: Request, expected: string) {
  const token = req.headers.get('Authorization')?.match(/^Bearer ([a-f0-9]{64})$/)?.[1]
  if (!token || !/^[a-f0-9]{64}$/.test(expected)) return false
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', encoder.encode(token)))
  const bytes = Uint8Array.from(expected.match(/../g)!, (byte) => parseInt(byte, 16))
  return timingSafeEqual(digest, bytes)
}

Deno.serve(async (req) => {
  if (req.method !== 'GET') return new Response(null, { status: 405 })
  if (!await allowed(req, downloadDigest)) return new Response(null, { status: 401 })
  const signed = await storage.from(bucket).createSignedUrl(path, 90)
  if (signed.error) return new Response(null, { status: 502 })
  return new Response(null, {
    status: 302,
    headers: { Location: signed.data.signedUrl, 'Cache-Control': 'private, no-store' },
  })
})
