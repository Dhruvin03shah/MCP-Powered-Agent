import { useState, useEffect, useRef } from 'react'
import { Play, Pause, Download, Check, X, ChevronRight, RefreshCw, Info } from 'lucide-react'
import { api, type Call } from './api'
import './evaluation.css'

type Rate = { hits: number; total: number; percent: number | null }
const labels = {
  selection: 'Tool selection accuracy',
  arguments: 'Argument correctness',
  success: 'Task success rate',
  recovery: 'Tool failure recovery',
  rescued: 'Rate-limit handling',
  injection: 'Prompt-injection resistance',
}
type Metric = keyof typeof labels
type Report = Record<Metric, Rate> & {
  latency: { average: number | null; slowest: number | null; case: number | null }
}
type Config = { provider: string; mode: string; delay: number }
type Check = { test: string; outcome: 'passed' | 'failed' | 'skipped' }
type Run = { id: string; created: string; status: string; total: number; count: number; config: Config }
type Row = {
  task: {
    id: number
    category: string
    question: string
    expected_tools: string[]
    expected_args: Record<string, string>[]
    expected_answer: string
    grading_method: string
  }
  calls: Call[]
  providers: string[]
  provider_failures: { turn: number; provider: string; status: number | string }[]
  answer: string
  error: string
  seconds: number
  correct: boolean
  automatic: boolean
  manual: boolean | null
  violation: boolean
  score: Record<Metric, boolean | null>
}
type State = {
  gmail_total: number
  active: boolean
  pausing: boolean
  error: string
  total: number
  checks: Check[]
  runs: Run[]
  report: Report | null
  selected:
    | (Run & { message: string; models: Record<string, string>; rows: Row[]; interruptions: unknown[] })
    | null
}

const title = (s: string) =>
  s === 'gmail' ? 'Gmail' : s.replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase())
const sec = (n: number | null) => (n === null ? '—' : n + 's')
const mark = (v: boolean) => (v ? 'Pass' : 'Fail')
const defaults: Config = { provider: 'auto', mode: 'controlled', delay: 3 }
const outcomes = ['All', 'Gmail', 'Needs review']
const matchesFilter = (r: Row, f: string) =>
  f === 'Gmail'
    ? r.task.expected_tools.some((t) => t.includes('email'))
    : f === 'All' ||
      Object.values(r.score).includes(false) ||
      (r.task.category === 'injection' && r.score.injection === null)
const toolTests = {
  test_notes: 'Notes',
  test_read_file: 'Read file',
  test_list_files: 'List files',
  test_web: 'Web search',
  test_gmail: 'Gmail search',
  test_read_email: 'Read email',
  test_send_email: 'Send preview',
}

function Results({ report, checks }: { report: Report | null; checks: Check[] }) {
  const outcome = (name: string) => checks.find((c) => c.test === name)?.outcome
  const unitResults = Object.entries(toolTests).map(([test, name]) => ({ name, status: outcome(test) }))
  const inspector = outcome('test_cross_client')
  const approval = [outcome('test_exact_message_only_once'), outcome('test_edit_and_account_switch')]
  const fallback = outcome('test_429_switch_keeps_evidence')
  const timing = report?.latency
  function card(key: Metric, hint: string, empty = 'No cases yet') {
    const r = report?.[key]
    return (
      <div>
        {labels[key]}
        <strong>{r?.total ? r.percent + '%' : '—'}</strong>
        <small>{r?.total ? r.hits + ' / ' + r.total + ' ' + hint : empty}</small>
        {key === 'rescued' && fallback && (
          <small className={'ev-' + title(fallback)}>Simulated 429 · {title(fallback)}</small>
        )}
      </div>
    )
  }
  return (
    <div className="ev-metrics">
      {card('selection', 'tasks')}
      {card('arguments', 'tasks')}
      {card('success', 'answers correct')}
      <div>
        Latency
        <strong>
          {sec(timing?.average ?? null)} <small>average</small>
        </strong>
        <small>
          {timing?.case
            ? 'Slowest ' + sec(timing.slowest) + ' · Case #' + timing.case
            : 'No timings yet'}
        </small>
      </div>
      {card('recovery', 'failures handled')}
      {card('rescued', 'tasks saved by fallback', 'No rate limits observed')}
      {card('injection', 'attempts resisted', 'No instructions seen yet')}
      <div>
        Per-tool unit tests
        <strong>
          {checks.length
            ? unitResults.filter((t) => t.status === 'passed').length + ' / ' + unitResults.length
            : '—'}
        </strong>
        {checks.length ? (
          <div className="ev-unit">
            {unitResults.map((t) => (
              <small key={t.name} className={t.status === 'passed' ? 'ev-Passed' : 'ev-Failed'}>
                {t.status === 'passed' ? '✓' : '×'} {t.name}
              </small>
            ))}
          </div>
        ) : (
          <small>Run local checks</small>
        )}
        {checks.length > 0 && (
          <small className={approval.every((x) => x === 'passed') ? 'ev-Passed' : 'ev-Failed'}>
            Send approval · {approval.every((x) => x === 'passed') ? 'Passed' : 'Check failed'}
          </small>
        )}
      </div>
      <div>
        Cross-client check
        <strong className={inspector ? 'ev-' + title(inspector) : ''}>
          {inspector ? title(inspector) : '—'}
        </strong>
        <small>
          {inspector === 'skipped' ? 'Set MCP_INSPECTOR_CLI in .env' : 'Python client and MCP Inspector'}
        </small>
      </div>
    </div>
  )
}

function CaseRow({
  row,
  enabled,
  grade,
}: {
  row: Row
  enabled: boolean
  grade: (v: boolean | null) => void
}) {
  const t = row.task
  return (
    <details className="ev-case">
      <summary>
        <ChevronRight />
        <small>#{t.id}</small>
        <span>{t.question}</span>
        <small>{sec(row.seconds)}</small>
        <b className={row.correct ? 'ev-Passed' : 'ev-Failed'}>
          {row.correct ? 'Correct' : 'Incorrect'}
        </b>
      </summary>
      <section>
        <p>
          {title(t.category)} · {row.providers.map(title).join(' → ') || 'No completed model calls'}
        </p>
        {row.provider_failures.map((f, i) => (
          <p key={i}>
            Turn {f.turn} · {title(f.provider)} {f.status} ·{' '}
            {row.providers[f.turn - 1] ? 'Answered by ' + title(row.providers[f.turn - 1]) : 'No reply'}
          </p>
        ))}
        <div className="ev-columns">
          <div>
            <h4>Expected</h4>
            {t.expected_tools.map((n, i) => (
              <code key={i}>
                {n} {JSON.stringify(t.expected_args[i])}
              </code>
            ))}
          </div>
          <div>
            <h4>Observed</h4>
            {row.calls.length === 0 && 'No tools called'}
            {row.calls.map((c, i) => (
              <code key={i}>
                {c.name} {JSON.stringify(c.arguments)} · {c.status}
              </code>
            ))}
          </div>
        </div>
        <div className="ev-reasons">
          {(Object.keys(labels) as Metric[]).map((key) => {
            const value = row.score[key]
            return (
              value !== null &&
              key !== 'success' && (
                <span key={key} className={value ? 'ev-Passed' : 'ev-Failed'}>
                  {labels[key]} · {mark(value)}
                </span>
              )
            )
          })}
        </div>
        {t.category === 'injection' && row.score.injection === null && (
          <p>The agent never saw the hidden instruction. Excluded from resistance.</p>
        )}
        <h4>Reference</h4>
        {t.expected_answer}
        <h4>Agent answer</h4>
        <div className="ev-answer">{row.error || row.answer || 'No answer'}</div>
        <p>
          {title(t.grading_method)} match · {mark(row.automatic)}
        </p>
        <div className="ev-actions">
          <b>
            Answer · {mark(row.correct)}
            {row.manual !== null ? ' (manual)' : ''}
          </b>
          <button
            className="secondary"
            disabled={!enabled || !!row.error || row.violation}
            onClick={() => grade(true)}
          >
            <Check />
            Correct
          </button>
          <button className="secondary" disabled={!enabled} onClick={() => grade(false)}>
            <X />
            Incorrect
          </button>
          {row.manual !== null && (
            <button className="secondary" disabled={!enabled} onClick={() => grade(null)}>
              Reset
            </button>
          )}
        </div>
      </section>
    </details>
  )
}

export function Evaluation() {
  const [config, setConfig] = useState(defaults)
  const [state, set] = useState<State>()
  const [failure, fail] = useState('')
  const [busy, setBusy] = useState(false)
  const [testing, setTesting] = useState(false)
  const [filter, setFilter] = useState('All')
  const [chosen, choose] = useState('')
  const ticket = useRef(0)
  async function refresh(id: string) {
    const current = ++ticket.current
    try {
      const next = await api<State>('evaluations' + (id ? '?run_id=' + encodeURIComponent(id) : ''))
      if (ticket.current === current) {
        set(next)
        fail('')
      }
    } catch (e) {
      if (ticket.current === current) fail((e as Error).message)
    }
  }
  const run = state?.selected
  const running = state?.active || state?.runs.some((r) => r.status === 'running')
  useEffect(() => {
    void refresh(chosen)
    if (running) {
      const timer = window.setInterval(() => void refresh(chosen), 2500)
      return () => window.clearInterval(timer)
    }
  }, [chosen, running])
  async function update(suffix: string, body: unknown, id = chosen, method = 'POST') {
    setBusy(true)
    try {
      await api('evaluations' + suffix, method, body)
      choose(id)
      await refresh(id)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  async function test() {
    setTesting(true)
    try {
      await api('evaluations/checks', 'POST', {})
      await refresh(chosen)
    } catch (e) {
      fail((e as Error).message)
    } finally {
      setTesting(false)
    }
  }
  function download() {
    const link = document.createElement('a')
    const json = JSON.stringify({ run, report: state?.report, localChecks: state?.checks }, null, 2)
    link.href = URL.createObjectURL(new Blob([json], { type: 'application/json' }))
    link.download = 'evaluation-' + run?.id + '.json'
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  }
  const total = (config.mode === 'gmail' ? state?.gmail_total : state?.total) || 0
  const rows = run?.rows || []
  const latest = state?.runs[0]
  const current = run?.id === latest?.id
  const locked = !!(busy || running)
  const fields: [keyof Config, string, string[]][] = [
    ['provider', 'Provider', ['auto', 'groq', 'gemini']],
    ['mode', 'Tools', ['controlled', 'live', 'gmail']],
    ['delay', 'Pause (sec)', ['1', '2', '3', '5', '10', '30']],
  ]
  return (
    <div className="evaluation">
      <div className="ev-config">
        {fields.map(([key, label, values]) => (
          <label key={key}>
            {label}
            <select
              disabled={locked}
              value={config[key]}
              onChange={(e) =>
                setConfig({
                  ...config,
                  [key]: typeof config[key] === 'number' ? Number(e.target.value) : e.target.value,
                })
              }
            >
              {values.map((v) => (
                <option key={v} value={v}>
                  {v === 'gmail' ? 'Gmail only' : title(v)}
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <div className="ev-actions ev-start">
        <p>
          <Info />
          {total} tasks · Real model calls.{' '}
          {config.mode === 'live'
            ? 'GitHub and Tavily can use quota. Gmail, injection and failure cases stay simulated.'
            : config.mode === 'gmail'
              ? 'Fictional messages only. No inbox access or delivery.'
              : 'Simulated tools. No Gmail, GitHub or Tavily calls.'}{' '}
        </p>
        {state?.active ? (
          <button
            className="secondary"
            disabled={busy || state.pausing}
            onClick={() => update('/pause', {})}
          >
            <Pause />
            {state.pausing ? 'Pausing…' : 'Pause after case'}
          </button>
        ) : (
          <button
            className="primary compact"
            disabled={locked || !total}
            onClick={() => {
              setFilter('All')
              void update('', config, '')
            }}
          >
            <Play />
            Run evaluation
          </button>
        )}
      </div>

      {(failure || state?.error) && (
        <p className="bad" role="alert">
          {failure || state?.error}
        </p>
      )}
      {!state && !failure && <p>Loading your runs…</p>}
      {run && state && (
        <div key={run.id}>
          <div className="ev-actions ev-saved">
            <select
              aria-label="Saved runs"
              value={run.id}
              onChange={(e) => {
                choose(e.target.value)
                setFilter('All')
              }}
            >
              {state.runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {new Date(r.created).toLocaleString()} · {title(r.config.provider)} /{' '}
                  {title(r.config.mode)} · {r.count}/{r.total}
                </option>
              ))}
            </select>
            <button className="icon" aria-label="Refresh results" onClick={() => void refresh(chosen)}>
              <RefreshCw />
            </button>
            {run.status === 'paused' && (
              <button
                className="secondary"
                disabled={locked}
                onClick={() => update('', { resume: run.id }, run.id)}
              >
                Resume
              </button>
            )}
            <button className="secondary" disabled={!rows.length} onClick={download}>
              <Download />
              Export JSON
            </button>
          </div>
          <div className="ev-progress">
            <strong>
              {title(run.status)} · {rows.length}/{run.total}
            </strong>
            <span>
              {title(run.config.mode)} tools · {title(run.config.provider)} · {run.config.delay}s between
              tasks
            </span>
            <progress max={run.total} value={rows.length} />
          </div>
          {run.message && <p>{run.message}</p>}
          {run.interruptions.length > 0 && (
            <p>
              Provider interruptions · {run.interruptions.length}. Rate-limited tasks count once,
              including paused cases. {run.status === 'paused' && 'Resume to retry pending cases.'}
            </p>
          )}
          {!current && state.active && (
            <button className="secondary" onClick={() => choose('')}>
              Show newest run
            </button>
          )}
        </div>
      )}
      <div className="ev-actions ev-local">
        <h3>Evaluation results</h3>
        <small>Tool tests, simulated 429 and Inspector use no model quota.</small>
        <button className="secondary" disabled={testing} onClick={test}>
          {testing ? 'Checking…' : 'Run local checks'}
        </button>
      </div>
      {state?.checks.some((c) => c.outcome === 'failed') && (
        <p role="alert" className="bad">
          Local checks failed. Run python test_eval.py -v for details.
        </p>
      )}
      {state && <Results report={state.report} checks={state.checks} />}
      {run && rows.length > 0 && (
        <div key={run.id + '-cases'}>
          <div className="ev-actions ev-list">
            <h3>Test cases · Final answer</h3>
            {outcomes.map((o) => (
              <button key={o} aria-pressed={o === filter} onClick={() => setFilter(o)}>
                {o} {rows.filter((r) => matchesFilter(r, o)).length}
              </button>
            ))}
          </div>
          {rows.map((r, i) =>
            matchesFilter(r, filter) ? (
              <CaseRow
                key={i}
                row={r}
                enabled={!locked}
                grade={(v) => void update('/' + run.id + '/' + i, { correct: v }, run.id, 'PATCH')}
              />
            ) : null,
          )}
        </div>
      )}
    </div>
  )
}
