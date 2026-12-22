import { memo, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  Activity,
  ArrowUp,
  ArrowUpRight,
  Check,
  ChevronDown,
  CircleAlert,
  Copy,
  FileText,
  Github,
  Globe2,
  LoaderCircle,
  RotateCcw,
  SlidersHorizontal,
  Sparkles,
  Square,
  CheckCheck,
  Wrench,
} from 'lucide-react'
import Markdown from 'react-markdown'
import './email.css'
import { useUpload } from './Upload'
import remarkGfm from 'remark-gfm'
import type { Provider, Status, Turn } from './api'
import { EmailReview } from './Gmail'

const samples = [
  {
    name: 'GitHub',
    icon: Github,
    color: 'lilac',
    tool: 'list_repo_files',
    prompt: 'Explore pallets/flask on GitHub and summarize its README.',
  },
  {
    name: 'Web search',
    icon: Globe2,
    color: 'blue',
    tool: 'search_web',
    prompt: 'Search the web for beginner guides to MCP.',
  },
  {
    name: 'Local notes',
    icon: FileText,
    color: 'amber',
    tool: 'search_notes',
    prompt: 'Use only my notes to find the launch codename.',
  },
]

// A fixed field of flowing contour lines, drawn once and scaled with the composer.
const Wave = memo(function Wave() {
  const lines = Array.from({ length: 58 }, (_, i) => {
    const t = i / 57
    const curve =
      'M0 ' +
      (90 + 25 * t) +
      ' C160 ' +
      (75 + 110 * t) +
      ',210 ' +
      (7 + 120 * t) +
      ',340 ' +
      (68 + 44 * t) +
      ' S500 ' +
      (190 - 210 * t) +
      ',625 ' +
      (86 - 30 * t) +
      ' S815 ' +
      (38 + 100 * t) +
      ',1000 ' +
      (108 - 40 * t)
    return <path key={i} d={curve} strokeOpacity={0.22 + Math.pow(t, 4) * 0.62} />
  })
  return (
    <svg className="wave" viewBox="0 0 1000 180" aria-hidden="true" preserveAspectRatio="none">
      <defs>
        <linearGradient id="ribbon">
          <stop stopColor="#7281ff" stopOpacity="0" />
          <stop offset=".19" stopColor="#8597ff" stopOpacity=".65" />
          <stop offset=".40" stopColor="#6ad9fa" />
          <stop offset=".61" stopColor="#74ffcb" />
          <stop offset=".79" stopColor="#63eac7" stopOpacity=".64" />
          <stop offset="1" stopColor="#40c4be" stopOpacity="0" />
        </linearGradient>
      </defs>
      <g fill="none" stroke="url(#ribbon)" strokeWidth="0.85">
        {lines}
      </g>
    </svg>
  )
})

export function CopyButton({ text }: { text: string | (() => string) }) {
  const [copied, setCopied] = useState(false)
  return (
    <button
      className="icon"
      title={copied ? 'Copied' : 'Copy'}
      aria-label="Copy"
      onClick={async () => {
        await navigator.clipboard.writeText(typeof text === 'string' ? text : text())
        setCopied(true)
        setTimeout(() => setCopied(false), 1500)
      }}
    >
      {copied ? <CheckCheck /> : <Copy />}
    </button>
  )
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const ref = useRef<HTMLElement>(null)
  return (
    <section className="code" ref={ref}>
      <CopyButton text={() => ref.current?.querySelector('code')?.textContent ?? ''} />
      <pre>{children}</pre>
    </section>
  )
}

export { EmailReview } from './Gmail'

function Answer({ turn }: { turn: Turn }) {
  // In research replies only activate links returned by tools for this question.
  const sources = turn.tools.length ? turn.source_urls : undefined
  return (
    <div className="markdown">
      <Markdown
        remarkPlugins={[remarkGfm]}
        skipHtml
        components={{
          a: ({ href, children }) =>
            href && /^https?:\/\//i.test(href) && (!sources || sources.includes(href)) ? (
              <a
                href={href}
                target="_blank"
                rel="noreferrer"
                title={href}
                className={sources ? 'source-link' : undefined}
              >
                {children}
                {sources && <ArrowUpRight size={13} aria-hidden="true" />}
              </a>
            ) : (
              <>{children}</>
            ),
          img: ({ alt }) => <>{alt}</>,
          pre: CodeBlock,
          table: ({ children }) => (
            <div className="table-wrap">
              <table>{children}</table>
            </div>
          ),
        }}
      >
        {turn.answer}
      </Markdown>
    </div>
  )
}

type Props = {
  status: Status | null
  provider: Provider
  selectProvider: (v: Provider) => void
  enabled: string[]
  setEnabled: (v: string[]) => void
  turns: Turn[]
  busy: boolean
  progress: string
  send: (q: string) => void
  stop: () => void
  activity: (i: number) => void
  latest: string
  draftKey: number
}

export function ChatArea(p: Props) {
  const upload = useUpload()
  const [query, setQuery] = useState('')
  const [picker, setPicker] = useState<'tools' | 'model' | 'upload' | null>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const scroll = useRef<HTMLDivElement>(null)
  const follow = useRef(true)
  const controls = useRef<HTMLDivElement>(null)
  const empty = !p.turns.length
  const providers = p.status?.models || {}
  const offline = !p.status || !Object.keys(providers).length
  const tools = p.status?.tools || []
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (
        !e.ctrlKey ||
        e.shiftKey ||
        e.altKey ||
        e.key.toLowerCase() !== 'u' ||
        document.querySelector('dialog[open]')
      )
        return
      e.preventDefault()
      if (!e.repeat && !upload.busy) {
        setPicker(null)
        upload.input.current?.click()
      }
    }
    document.addEventListener('keydown', shortcut)
    return () => document.removeEventListener('keydown', shortcut)
  }, [upload.busy, upload.input])
  useEffect(() => {
    if (!picker) return
    const close = (e: PointerEvent) => {
      if (!controls.current?.contains(e.target as Node)) setPicker(null)
    }
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setPicker(null)
    }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', close)
      document.removeEventListener('keydown', key)
    }
  }, [picker])
  useEffect(() => {
    const el = input.current
    if (el) {
      el.style.height = 'auto'
      el.style.height = Math.min(el.scrollHeight, 170) + 'px'
    }
  }, [query])
  useEffect(() => {
    follow.current = true
    setQuery('')
    setPicker(null)
    if (window.innerWidth > 700) input.current?.focus({ preventScroll: true })
  }, [p.draftKey])
  useEffect(() => {
    if (scroll.current && follow.current) scroll.current.scrollTop = scroll.current.scrollHeight
  }, [p.turns, p.progress])
  function submit() {
    if (!p.busy && !upload.busy && query.trim() && !offline) {
      follow.current = true
      p.send(query.trim())
      setQuery('')
      setPicker(null)
    }
  }
  return (
    <div className={'chat-body ' + (empty ? 'empty' : '')}>
      {!empty && (
        <div
          className="messages"
          ref={scroll}
          onScroll={(e) => {
            const el = e.currentTarget
            follow.current = el.scrollHeight - el.offsetHeight - el.scrollTop < 110
          }}
        >
          <div className="measure">
            {p.turns.map((turn, i) => {
              const live = p.busy && i === p.turns.length - 1
              return (
                <article className="exchange" key={i}>
                  <div className="user-msg">{turn.question}</div>
                  <div className="author">
                    <img src="/mark.svg" alt="" width="22" /> MCP Agent
                    {live && <LoaderCircle className="spin" />}
                  </div>
                  {live && !turn.answer && (
                    <div className="thinking" role="status">
                      {p.progress}
                    </div>
                  )}
                  {turn.email_status ? (
                    <p className={'mail-result ' + turn.email_status}>{turn.answer}</p>
                  ) : (
                    turn.answer && <Answer turn={turn} />
                  )}
                  {turn.preview && <EmailReview key={turn.preview.ticket} draft={turn.preview} />}
                  {turn.error && (
                    <div className="error">
                      <CircleAlert />
                      {turn.error}
                    </div>
                  )}
                  {!live && (
                    <div className="response-actions">
                      {turn.answer && <CopyButton text={turn.answer} />}
                      <button
                        className="icon"
                        title="Run again"
                        aria-label="Run again"
                        disabled={p.busy}
                        onClick={() => {
                          follow.current = true
                          p.send(turn.question)
                        }}
                      >
                        <RotateCcw />
                      </button>
                      {turn.steps.length > 0 && (
                        <button className="linkrow" onClick={() => p.activity(i)}>
                          <Activity />
                          {turn.tools.length} tool request{turn.tools.length === 1 ? '' : 's'} ·{' '}
                          {turn.seconds.toFixed(2)}s
                        </button>
                      )}
                    </div>
                  )}
                </article>
              )
            })}
          </div>
        </div>
      )}
      <div className="compose-wrap">
        {empty && (
          <div className="intro">
            <Wave />
            <h1>What can I help you with?</h1>
          </div>
        )}
        <div className="measure">
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault()
              submit()
            }}
          >
            {upload.status}
            <textarea
              ref={input}
              rows={1}
              maxLength={6000}
              aria-label="Message MCP Agent"
              placeholder={
                p.busy
                  ? 'Write a follow-up…'
                  : empty
                    ? 'Ask anything or try a suggestion below…'
                    : 'Message MCP Agent…'
              }
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault()
                  submit()
                }
              }}
            />
            <div className="controls" ref={controls}>
              {upload.button({
                open: picker === 'upload',
                toggle: () => setPicker(picker === 'upload' ? null : 'upload'),
              })}
              <button
                type="button"
                className="chip"
                aria-expanded={picker === 'model'}
                onClick={() => setPicker(picker === 'model' ? null : 'model')}
              >
                <Sparkles className="mint" />
                {p.provider === 'auto' ? 'Auto' : p.provider === 'groq' ? 'Groq' : 'Gemini'}
                <ChevronDown />
              </button>
              <button
                type="button"
                className="chip"
                aria-expanded={picker === 'tools'}
                onClick={() => setPicker(picker === 'tools' ? null : 'tools')}
              >
                <SlidersHorizontal />
                Tools <span>{p.enabled.length}</span>
                <ChevronDown />
              </button>
              {picker === 'model' && (
                <div className="popup">
                  <small>Model provider</small>
                  {(['auto', 'groq', 'gemini'] as const).map((model) => (
                    <button
                      key={model}
                      type="button"
                      disabled={model !== 'auto' && !providers[model]}
                      onClick={() => {
                        p.selectProvider(model)
                        setPicker(null)
                      }}
                    >
                      <div>
                        <b>{model === 'auto' ? 'Auto' : model === 'groq' ? 'Groq' : 'Gemini'}</b>
                        <p>
                          {model === 'auto'
                            ? 'Automatic routing and fallback'
                            : providers[model] || 'Not configured'}
                        </p>
                      </div>
                      {model === p.provider && <Check className="mint" />}
                    </button>
                  ))}
                </div>
              )}
              {picker === 'tools' && (
                <div className="popup">
                  <small>Allow tools for this chat</small>
                  {tools.map((tool) => (
                    <button
                      key={tool.name}
                      type="button"
                      aria-pressed={p.enabled.includes(tool.name)}
                      onClick={() =>
                        p.setEnabled(
                          p.enabled.includes(tool.name)
                            ? p.enabled.filter((x) => x !== tool.name)
                            : [...p.enabled, tool.name],
                        )
                      }
                    >
                      <Wrench />
                      {tool.name}
                      {p.enabled.includes(tool.name) && <Check className="mint" />}
                    </button>
                  ))}
                  <p>Changes apply to the next message.</p>
                </div>
              )}
              {p.busy ? (
                <button className="send" type="button" onClick={p.stop} title="Stop" aria-label="Stop">
                  <Square size={14} fill="currentColor" />
                </button>
              ) : (
                <button
                  className="send"
                  type="submit"
                  disabled={!query.trim() || offline || upload.busy}
                  title="Send message"
                  aria-label="Send message"
                >
                  <ArrowUp />
                </button>
              )}
            </div>
          </form>
          {offline && (
            <div className="notice">
              {p.status ? 'No provider configured. You can still run tools directly.' : p.latest}
            </div>
          )}
          {empty && (
            <div className="samples">
              {samples.map(({ name, icon: Icon, color, prompt, tool }) => (
                <button
                  key={name}
                  onClick={() => {
                    setQuery(prompt)
                    input.current?.focus()
                  }}
                  disabled={!!p.status && !tools.some((t) => t.name === tool)}
                >
                  <span className="card-title">
                    <Icon className={color} />
                    {name}
                    <ArrowUpRight className="go" />
                  </span>
                  <span>{prompt}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
      <div className="disclaimer">
        Use sample data only. Messages and tool results may be sent to your provider.
      </div>
    </div>
  )
}
