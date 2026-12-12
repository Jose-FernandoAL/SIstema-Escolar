import { createServer } from 'node:http'
import { createRealtime, rawSql } from '@neon/realtime/server'

const { DATABASE_URL, NEON_REALTIME_SECRET, NEON_REALTIME_URL } = process.env
const allowedOrigins = (process.env.NEON_REALTIME_CORS_ORIGINS || 'http://localhost:5173,http://127.0.0.1:5173')
  .split(',').map(origin => origin.trim()).filter(Boolean)

if (!DATABASE_URL || !NEON_REALTIME_SECRET || !NEON_REALTIME_URL) {
  throw new Error('DATABASE_URL and Neon Realtime settings are required in .env.local')
}

const database = decodeURIComponent(new URL(DATABASE_URL).pathname.slice(1))
const realtime = createRealtime({ secret: NEON_REALTIME_SECRET, db: database })
const query = rawSql(
  'SELECT id, message, created_at FROM realtime_events ORDER BY created_at DESC LIMIT 50',
)

const server = createServer(async (request, response) => {
  const origin = request.headers.origin
  if (origin && allowedOrigins.includes(origin)) {
    response.setHeader('Access-Control-Allow-Origin', origin)
    response.setHeader('Vary', 'Origin')
  }
  if (request.method === 'OPTIONS') {
    response.writeHead(204, {
      'Access-Control-Allow-Methods': 'GET, OPTIONS',
      'Access-Control-Allow-Headers': 'Accept, Content-Type',
      'Access-Control-Max-Age': '86400',
    })
    response.end()
    return
  }

  if (request.method === 'GET' && request.url === '/sealed') {
    try {
      const sealedQuery = await realtime.seal({ query })
      response.writeHead(200, { 'content-type': 'application/json; charset=utf-8' })
      response.end(JSON.stringify(sealedQuery))
    } catch {
      response.writeHead(503, { 'content-type': 'application/json; charset=utf-8' })
      response.end(JSON.stringify({ error: 'Could not prepare the live query.' }))
    }
    return
  }

  response.writeHead(404)
  response.end()
})

const port = Number(process.env.NEON_REALTIME_PORT || 8001)
const host = process.env.NEON_REALTIME_HOST || '127.0.0.1'
server.listen(port, host, () => {
  console.log(`Neon Realtime query server listening on ${host}:${port}`)
})

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => server.close(() => process.exit(0)))
}
