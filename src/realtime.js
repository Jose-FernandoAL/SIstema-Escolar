import { createRealtimeClient } from '@neon/realtime/client'

const url = import.meta.env.VITE_NEON_REALTIME_URL
const sealedQueryUrl = import.meta.env.VITE_NEON_SEALED_QUERY_URL || '/realtime-live/sealed'

export const realtimeClient = url ? createRealtimeClient({ url }) : null

export async function fetchSealedRealtimeEvents() {
  const response = await fetch(sealedQueryUrl, { headers: { Accept: 'application/json' } })
  if (!response.ok) {
    throw new Error('Não foi possível preparar a consulta em tempo real.')
  }
  if (!(response.headers.get('content-type') || '').toLowerCase().includes('application/json')) {
    throw new Error('O servidor devolveu HTML em vez da consulta ao vivo. Verifique VITE_NEON_SEALED_QUERY_URL e publique novamente.')
  }
  return response.json()
}
