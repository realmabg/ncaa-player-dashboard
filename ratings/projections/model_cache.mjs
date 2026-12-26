// Only the authenticated ciphertext is eligible for Actions caching.
import {createCipheriv, createDecipheriv, createHash, randomBytes} from 'node:crypto'
import {readFileSync, writeFileSync} from 'node:fs'
import {join} from 'node:path'

const {RUNNER_TEMP, PROJECTION_CACHE_KEY, WORKSPACE_SHA256} = process.env
if (!/^[a-f0-9]{64}$/.test(PROJECTION_CACHE_KEY ?? '') ||
    !/^[a-f0-9]{64}$/.test(WORKSPACE_SHA256 ?? '')) throw Error('Invalid model cache configuration')
const key = Buffer.from(PROJECTION_CACHE_KEY, 'hex')
const archive = join(RUNNER_TEMP, 'projection-workspace.tar.gz')
const cache = join(RUNNER_TEMP, 'projection-model.enc')
const verify = data => {
  if (createHash('sha256').update(data).digest('hex') !== WORKSPACE_SHA256)
    throw Error('Model checksum mismatch')
}
const command = process.argv[2]
if (command === 'save') {
  const data = readFileSync(archive)
  verify(data)
  const nonce = randomBytes(12)
  const cipher = createCipheriv('aes-256-gcm', key, nonce)
  const encrypted = Buffer.concat([cipher.update(data), cipher.final()])
  writeFileSync(cache, Buffer.concat([nonce, cipher.getAuthTag(), encrypted]), {mode: 0o600})
} else if (command === 'restore') {
  const data = readFileSync(cache)
  const decipher = createDecipheriv('aes-256-gcm', key, data.subarray(0, 12))
  decipher.setAuthTag(data.subarray(12, 28))
  const plain = Buffer.concat([decipher.update(data.subarray(28)), decipher.final()])
  verify(plain)
  writeFileSync(archive, plain, {mode: 0o600, flag: 'wx'})
} else throw Error('Expected save or restore')
