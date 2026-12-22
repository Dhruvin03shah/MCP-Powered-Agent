export type Provider = 'auto' | 'groq' | 'gemini'
export type Tool = {
  name: string
  description: string
  parameters: { properties: Record<string, { default?: string }>; required?: string[] }
}
export type Status = { tools: Tool[]; models: Record<string, string> }
export type Chat = { id: string; title: string; updated: number }
export type Call = {
  id: string
  name: string
  status: 'running' | 'invalid' | 'error' | 'reused' | 'ok'
  arguments: Record<string, unknown>
  seconds: number
  output?: string
}
export type Step = {
  provider: string
  model: string
  model_seconds: number
  total_tokens: number | null
  input_tokens: number | null
  output_tokens: number | null
  calls: Call[]
}
export type Preview = { ticket: string; to: string; subject: string; body: string }
export type Turn = {
  preview?: Preview
  email_status?: 'sent' | 'rejected' | 'failed'
  question: string
  answer: string
  source_urls?: string[]
  error: string
  steps: Step[]
  total_tokens: number | null
  seconds: number
  providers: string[]
  tools: string[]
}
export type Stats = {
  runs: number
  complete: number
  average: number | null
  failed: number
  reused: number
  providers: Record<string, number>
  tools: Record<string, number>
  tokens: number
  unknown: number
  benchmark?: { count: number; graded: number; correct: number }
}

export const emptyTurn = (question: string): Turn => ({
  question,
  answer: '',
  error: '',
  steps: [],
  total_tokens: null,
  seconds: 0,
  providers: [],
  tools: [],
})

export async function api<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch('/api/' + path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(
      typeof body?.detail === 'string'
        ? body.detail
        : 'Request failed. Check your input and local server.',
    )
  }
  return response.json()
}

type Packet =
  | { kind: 'turn'; data: number }
  | { kind: 'provider' | 'delta' | 'failure'; data: string }
  | { kind: 'step'; data: Step }
  | { kind: 'tool' | 'result'; data: Call }
  | { kind: 'done'; data: Turn }

export async function streamChat(
  body: { chat_id: string; question: string; provider: Provider; tools: string[] },
  signal: AbortSignal,
  update: (event: Packet) => void,
) {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
  if (!response.ok || !response.body) throw new Error('Cannot start chat.')
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  let complete = false
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value
    const packets = buffer.split('\n\n')
    buffer = packets.pop() ?? ''
    for (const packet of packets) {
      if (!packet.startsWith('data: ')) continue
      const event: Packet = JSON.parse(packet.slice(6))
      if (event.kind === 'failure') throw new Error(event.data)
      if (event.kind === 'done') complete = true
      update(event)
    }
  }
  if (!complete) throw new Error('The connection closed early.')
}
