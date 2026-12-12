import { createRealtimeClient } from '@neon/realtime/client'

const url = process.env.NEON_REALTIME_URL
if (!url) throw new Error('NEON_REALTIME_URL is required in .env.local')

const marker = process.argv[2]
if (!marker) throw new Error('Pass the exact test message to wait for.')
const response = await fetch('http://127.0.0.1:8001/sealed')
if (!response.ok) throw new Error('Start "npm run realtime" before this smoke check.')
const sealedQuery = await response.json()
const client = createRealtimeClient({ url })
const subscription = client.subscribe(sealedQuery)
let finished = false

function finish(code) {
  if (finished) return
  finished = true
  clearTimeout(timeout)
  subscription.unsubscribe()
  client.close()
  process.exitCode = code
}

const timeout = setTimeout(() => {
  console.error('Timed out waiting for the SDK subscriber to receive the test row.')
  finish(1)
}, 30_000)

subscription.onChange(snapshot => {
  if (finished) return
  if (snapshot.status === 'live' && !snapshot.data?.some(row => row.message === marker)) {
    console.log('Neon SDK subscriber is live; waiting for the test insert.')
  }
  const row = snapshot.data?.find(item => item.message === marker)
  if (row) {
    console.log(`Neon SDK subscriber received row ${row.id}: ${row.message}`)
    finish(0)
  } else if (snapshot.status === 'error') {
    console.error(`Neon SDK subscription failed: ${snapshot.error.message}`)
    finish(1)
  }
})
