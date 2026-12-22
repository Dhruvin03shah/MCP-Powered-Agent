import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Activity,
  ArrowUpRight,
  Check,
  ChevronDown,
  Clock3,
  Cpu,
  FileText,
  Github,
  Globe2,
  Mail,
  LoaderCircle,
  Play,
  Search,
  X,
  Zap,
  CircleAlert,
  Wrench,
  Bot,
  RotateCw,
  ChartNoAxesCombined,
  MessagesSquare,
} from 'lucide-react'
import { api, type Chat, type Turn, type Stats, type Tool, type Status } from './api'
import { CopyButton, EmailReview } from './Chat'
import type { Preview } from './api'
import { useUpload } from './Upload'

export function Modal({
  title,
  close,
  children,
}: {
  title: string
  close: () => void
  children: ReactNode
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = dialog.current!
    d.showModal()
    return () => d.close()
  }, [])
  return (
    <dialog
      ref={dialog}
      onCancel={close}
      aria-label={title}
      onClick={(e) => {
        if (e.target === dialog.current) close()
      }}
    >
      <div className="modal-inner">
        <header>
          <h2>{title}</h2>
          <button className="icon" aria-label="Close" onClick={close}>
            <X />
          </button>
        </header>
        <div className="modal-content">{children}</div>
      </div>
    </dialog>
  )
}

export function ToolLab({ status, initial }: { status: Status | null; initial: string }) {
  const upload = useUpload()
  const [name, setName] = useState(initial || status?.tools[0]?.name)
  const [args, setArgs] = useState<Record<string, string>>({})
  const [result, setResult] = useState<{ output: string; error: boolean; preview?: Preview }>()
  const [busy, setBusy] = useState(false)
  const tool = status?.tools.find((t) => t.name === name)
  function changeInput(key: string, value: string) {
    setResult(undefined)
    setArgs({ ...args, [key]: value })
  }
  async function run(tool: Tool) {
    setBusy(true)
    setResult(undefined)
    try {
      const argumentsToSend = Object.fromEntries(Object.entries(args).filter(([, v]) => v.trim()))
      setResult(await api('tool', 'POST', { name: tool.name, arguments: argumentsToSend }))
    } catch {
      setResult({ output: 'The local MCP server is unavailable.', error: true })
    } finally {
      setBusy(false)
    }
  }
  if (!tool) return <p>No tools available. Check your connection.</p>
  return (
    <>
      <p>Send a request directly to your MCP server. No model tokens are used.</p>
      <div className="tool-list">
        {status!.tools.map((t) => (
          <button
            key={t.name}
            disabled={busy}
            className={t.name === name ? 'selected' : ''}
            onClick={() => {
              setName(t.name)
              setArgs({})
              setResult(undefined)
            }}
          >
            {t.name.includes('repo') || t.name.includes('github') ? (
              <Github />
            ) : t.name.includes('email') ? (
              <Mail />
            ) : t.name.includes('notes') ? (
              <FileText />
            ) : (
              <Globe2 />
            )}
            {t.name}
          </button>
        ))}
      </div>
      <p>{tool.description}</p>
      {name === 'search_notes' && (
        <>
          {upload.button()}
          <p>
            All file types are saved locally. Search supports UTF-8 text, Markdown, CSV, TSV and log
            files. Chat can share matching lines with your model provider.
          </p>
          {upload.status}
        </>
      )}
      <form
        onSubmit={(e) => {
          e.preventDefault()
          if (!busy && !upload.busy) void run(tool)
        }}
      >
        {Object.entries(tool.parameters.properties).map(([key, field]) => {
          const required = tool.parameters.required?.includes(key)
          const example =
            key === 'message_id'
              ? 'ID from search_emails'
              : key === 'to'
                ? 'demo@example.com'
                : key === 'subject'
                  ? 'Workshop update'
                  : key === 'repo'
                    ? 'octocat/Hello-World'
                    : key === 'path'
                      ? 'README'
                      : name === 'search_notes'
                        ? 'launch'
                        : name === 'search_emails'
                          ? 'in:inbox is:unread'
                          : 'Neptune planet'
          return (
            <label className="field" key={key}>
              {key}
              {!required && <small>optional · default {field.default}</small>}
              {key === 'body' ? (
                <textarea
                  disabled={busy}
                  required
                  maxLength={6000}
                  rows={5}
                  value={args[key] || ''}
                  placeholder="Plain text message"
                  onChange={(e) => changeInput(key, e.target.value)}
                />
              ) : (
                <input
                  required={required}
                  disabled={busy}
                  maxLength={key === 'subject' ? 200 : 1500}
                  value={args[key] || ''}
                  placeholder={'e.g. ' + example}
                  onChange={(e) => changeInput(key, e.target.value)}
                />
              )}
            </label>
          )
        })}
        <button className="primary compact" type="submit" disabled={busy || upload.busy}>
          {busy ? <LoaderCircle className="spin" /> : <Play />}
          {busy ? 'Running…' : name === 'send_email' ? 'Preview email' : 'Run tool'}
        </button>
      </form>
      {result?.preview ? (
        <EmailReview key={result.preview.ticket} draft={result.preview} />
      ) : (
        result && (
          <div className={'output ' + (result.error ? 'bad' : '')}>
            <div className="row">
              <b>{result.error ? 'Tool error' : 'Tool output'}</b>
              <CopyButton text={result.output} />
            </div>
            <pre>{result.output}</pre>
          </div>
        )
      )}
    </>
  )
}

export function Timeline({
  turn,
  busy,
  progress,
  provider,
  close,
}: {
  turn?: Turn
  busy: boolean
  progress: string
  provider: string
  close: () => void
}) {
  const calls = turn?.steps.flatMap((s) => s.calls) || []
  return (
    <aside className="timeline">
      <header>
        <Activity className="mint" />
        <b>Agent activity</b>
        <button className="icon" onClick={close} aria-label="Close activity">
          <X />
        </button>
      </header>
      <div className="timeline-content">
        {!turn ? (
          <div className="no-activity">
            <Activity />
            <h3>No activity yet</h3>
            <p>Send a message to follow model requests and tool calls here.</p>
          </div>
        ) : (
          <>
            <div className="eyebrow">Current request</div>
            <p className="question">{turn.question}</p>
            <div className="events">
              {turn.steps.map((step, i) => (
                <div className="step" key={i}>
                  <div className="step-name">
                    <span>{i + 1}</span>
                    <b>{step.provider}</b>
                    <time>{step.model_seconds.toFixed(2)}s</time>
                  </div>
                  <small title={step.model}>
                    {step.model} · {step.total_tokens?.toLocaleString() ?? '—'} tokens
                  </small>
                  {step.calls.map((c) => (
                    <details key={c.id}>
                      <summary>
                        {c.status === 'running' ? (
                          <LoaderCircle className="spin" />
                        ) : c.status === 'ok' ? (
                          <Check className="mint" />
                        ) : c.status === 'reused' ? (
                          <RotateCw />
                        ) : (
                          <CircleAlert className="amber" />
                        )}
                        {c.name}
                        <ChevronDown />
                      </summary>
                      <small>
                        {c.status} · {c.seconds.toFixed(3)}s
                      </small>
                      <pre>{JSON.stringify(c.arguments, null, 2)}</pre>
                      {c.output && <pre>{c.output}</pre>}
                    </details>
                  ))}
                </div>
              ))}
              {busy ? (
                <p className="progress">
                  <LoaderCircle className="spin" />
                  {progress} {provider && '· ' + provider}
                </p>
              ) : (
                <p className="progress">
                  {turn.error ? <CircleAlert className="amber" /> : <Check className="mint" />}
                  {turn.error ? 'Run interrupted' : 'Answer ready'}
                </p>
              )}
            </div>
          </>
        )}
      </div>
      {!!turn && (
        <div className="stats">
          <div>
            <Cpu />
            Tokens<b>{turn.total_tokens?.toLocaleString() ?? '—'}</b>
          </div>
          <div>
            <Clock3 />
            Time<b>{busy ? '…' : turn.seconds.toFixed(2) + 's'}</b>
          </div>
          <div>
            <Wrench />
            Calls<b>{calls.filter((c) => !['reused', 'invalid'].includes(c.status)).length}</b>
          </div>
        </div>
      )}
    </aside>
  )
}

export function SearchChats({ chats, open }: { chats: Chat[]; open: (chat: Chat) => void }) {
  const [query, setQuery] = useState('')
  const filtered = chats.filter((c) => c.title.toLowerCase().includes(query.toLowerCase()))
  return (
    <>
      <label className="search-field">
        <Search />
        <input
          autoFocus
          placeholder="Search chat titles"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </label>
      {filtered.length ? (
        filtered.map((c) => (
          <button key={c.id} className="search-result" onClick={() => open(c)}>
            <MessagesSquare />
            <span>{c.title}</span>
            <ArrowUpRight />
          </button>
        ))
      ) : (
        <p>{chats.length ? 'No chats match that title.' : 'Your conversations will appear here.'}</p>
      )}
    </>
  )
}

function Bars({ title, values }: { title: string; values: Record<string, number> }) {
  const max = Math.max(1, ...Object.values(values))
  return (
    <section className="bars">
      <h3>{title}</h3>
      {Object.entries(values).map(([key, n]) => (
        <div key={key}>
          <div className="row">
            <span>{key}</span>
            <b>{n}</b>
          </div>
          <div className="track">
            <div style={{ width: (n / max) * 100 + '%' }} />
          </div>
        </div>
      ))}
      {!Object.keys(values).length && <p>No activity recorded yet.</p>}
    </section>
  )
}

export function Analytics({ openEvaluation }: { openEvaluation: () => void }) {
  const [data, set] = useState<Stats>()
  const [failed, fail] = useState(false)
  useEffect(() => {
    api<Stats>('analytics')
      .then(set)
      .catch(() => fail(true))
  }, [])
  if (!data) return <p>{failed ? 'Unable to load metrics.' : 'Loading…'}</p>
  const b = data.benchmark
  return (
    <>
      <p>Measured across your saved browser chats. Direct tool tests are excluded.</p>
      <div className="metrics">
        <div>
          <Bot />
          Requests<strong>{data.runs}</strong>
        </div>
        <div>
          <Check />
          Completed<strong>{data.complete}</strong>
        </div>
        <div>
          <Clock3 />
          Avg. time<strong>{data.average === null ? '—' : data.average + 's'}</strong>
        </div>
        <div>
          <Zap />
          Reported tokens<strong>{data.tokens.toLocaleString()}</strong>
        </div>
      </div>
      {!!data.unknown && <p>Usage unavailable for {data.unknown} requests.</p>}
      <Bars title="Tool executions" values={data.tools} />
      <p>
        {data.failed} failed · {data.reused} reused results
      </p>
      <Bars title="Model turns" values={data.providers} />
      <button className="row benchmark" onClick={openEvaluation} style={{ width: '100%' }}>
        <ChartNoAxesCombined />
        Evaluation
        <span>
          {b?.graded
            ? b.correct + ' of ' + b.graded + ' graded answers correct'
            : b?.count
              ? 'Awaiting review'
              : 'Not run yet'}
        </span>
        <ArrowUpRight />
      </button>
    </>
  )
}
