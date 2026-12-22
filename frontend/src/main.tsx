import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity,
  BarChart3,
  ClipboardCheck,
  ChevronRight,
  FileText,
  Github,
  Globe2,
  Mail,
  Menu,
  PanelLeft,
  Pencil,
  Plus,
  Search,
  Settings2,
  Trash2,
  Wrench,
  X,
} from 'lucide-react'
import '@fontsource-variable/inter'
import './styles.css'
import { api, emptyTurn, streamChat, type Chat, type Provider, type Status, type Turn } from './api'
import { ChatArea } from './Chat'
import { Analytics, Modal, SearchChats, Timeline, ToolLab } from './Panels'
import { Evaluation } from './Evaluation'
import { Gmail } from './Gmail'

const panels = {
  gmail: 'Gmail',
  tools: 'Tool tester',
  search: 'Search chats',
  analytics: 'Analytics',
  evaluation: 'Evaluation',
  settings: 'Workspace settings',
  rename: 'Rename chat',
  remove: 'Delete chat?',
}
type Panel = keyof typeof panels
const connections = [
  { label: 'GitHub', icon: Github, color: '', name: 'read_github_file' },
  { label: 'Tavily search', icon: Globe2, color: 'blue', name: 'search_web' },
  { label: 'Local notes', icon: FileText, color: 'amber', name: 'search_notes' },
  { label: 'Gmail', icon: Mail, color: '', name: 'search_emails' },
]

function App() {
  const [status, setStatus] = useState<Status | null>(null)
  const [latest, setLatest] = useState('Connecting to local MCP server…')
  const [chats, setChats] = useState<Chat[]>([])
  const [current, setCurrent] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [provider, setProvider] = useState<Provider>('auto')
  const [enabled, setEnabled] = useState<string[]>([])
  const [draftKey, setDraftKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const [progress, setProgress] = useState('')
  const [liveProvider, setLiveProvider] = useState('')
  const [view, setView] = useState<Panel | null>(null)
  const [tool, setTool] = useState('')
  const [sidebar, setSidebar] = useState(window.innerWidth > 860)
  const [activity, setActivity] = useState(false)
  const [selected, setSelected] = useState(-1)
  const [autoShow, setAutoShow] = useState(localStorage.getItem('autoActivity') !== 'false')
  const [target, setTarget] = useState<Chat>()
  const [title, setTitle] = useState('')
  const [error, setError] = useState('')
  const controller = useRef<AbortController | null>(null)
  const readId = useRef(0)
  const activeTitle = chats.find((c) => c.id === current)?.title || turns[0]?.question || 'New chat'
  const index = selected < 0 ? turns.length - 1 : selected

  function load() {
    api<Status>('status')
      .then((s) => {
        setStatus(s)
        setEnabled(s.tools.map((t) => t.name))
        setLatest('')
      })
      .catch(() => {
        setStatus(null)
        setLatest('Server offline. Reopen the launcher, then refresh this tab.')
      })
    api<Chat[]>('chats')
      .then(setChats)
      .catch(() => setError('Could not load chat history.'))
  }
  useEffect(load, [])
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (view) return
      if (e.key === 'Escape') {
        setActivity(false)
        if (window.innerWidth <= 860) setSidebar(false)
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        if (!busy) setView('search')
      }
    }
    function onResize() {
      if (window.innerWidth <= 860) setSidebar(false)
    }
    window.addEventListener('keydown', onKey)
    window.addEventListener('resize', onResize)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', onResize)
    }
  }, [view, busy])

  function reset() {
    readId.current++
    setCurrent('')
    setTurns([])
    setActivity(false)
    setSelected(-1)
    setView(null)
    setError('')
    setDraftKey((k) => k + 1)
    if (window.innerWidth <= 860) setSidebar(false)
    if (status) setEnabled(status.tools.map((t) => t.name))
  }
  async function openChat(c: Chat) {
    if (busy) return
    const request = ++readId.current
    try {
      const history = await api<Turn[]>('chats/' + c.id)
      if (request !== readId.current) return
      reset()
      setCurrent(c.id)
      setTurns(history)
    } catch {
      setError('Could not open this chat.')
    }
  }
  function edit(c: Chat, mode: 'rename' | 'remove') {
    setTarget(c)
    setTitle(c.title)
    setView(mode)
  }
  async function updateChat(remove: boolean) {
    if (!target) return
    try {
      const next = await api<Chat[]>(
        'chats/' + target.id,
        remove ? 'DELETE' : 'PATCH',
        remove ? undefined : { title },
      )
      if (remove && current === target.id) reset()
      setChats(next)
    } catch {
      setError('Could not update that chat.')
    }
    setView(null)
  }
  function lab(name = '') {
    setTool(name)
    setView('tools')
  }
  async function send(question: string) {
    if (controller.current) return
    ++readId.current
    const abort = new AbortController()
    controller.current = abort
    const chat_id = current || crypto.randomUUID()
    setCurrent(chat_id)
    setBusy(true)
    setError('')
    setLiveProvider('')
    setProgress('Starting agent…')
    setSelected(-1)
    if (autoShow && window.innerWidth >= 1160) setActivity(true)
    const past = turns
    let turn = emptyTurn(question)
    const publish = () => setTurns([...past, structuredClone(turn)])
    publish()
    try {
      await streamChat({ chat_id, question, provider, tools: enabled }, abort.signal, (event) => {
        const { kind, data } = event
        switch (kind) {
          case 'turn':
            setProgress('Thinking…')
            turn.answer = ''
            break
          case 'provider':
            setLiveProvider(data)
            turn.answer = ''
            break
          case 'delta':
            turn.answer += data
            setProgress('Writing…')
            break
          case 'step':
            turn.steps.push(data)
            break
          case 'tool':
            turn.answer = ''
            setProgress('Running ' + data.name + '…')
            turn.steps.at(-1)?.calls.push({ ...data, status: 'running', seconds: 0, arguments: {} })
            break
          case 'result': {
            const step = turn.steps.at(-1)
            if (step) step.calls = step.calls.map((c) => (c.id === data.id ? data : c))
            break
          }
          case 'done': {
            const steps = turn.steps
            turn = data
            // Keep tool previews for the current session without storing raw outputs on disk.
            turn.steps.forEach((step, i) =>
              step.calls.forEach((c, j) => {
                c.output = steps[i]?.calls[j]?.output
              }),
            )
            break
          }
        }
        publish()
      })
      setChats(await api<Chat[]>('chats'))
    } catch {
      turn.error = abort.signal.aborted
        ? 'Stopped by you.'
        : 'Could not complete the request. Check the local server and try again.'
      for (const step of turn.steps)
        for (const c of step.calls) if (c.status === 'running') c.status = 'error'
      publish()
    } finally {
      controller.current = null
      setBusy(false)
      setProgress('')
      setLiveProvider('')
    }
  }

  return (
    <div className={'workspace ' + (sidebar ? 'sidebar-on ' : '') + (activity ? 'activity-on' : '')}>
      {sidebar && (
        <>
          <button
            className="shade nav-shade"
            aria-label="Close navigation"
            onClick={() => setSidebar(false)}
          />
          <aside className="sidebar">
            <div className="brand">
              <img width="31" src="/mark.svg" alt="" />
              Weave
              <button
                title="Collapse sidebar"
                aria-label="Collapse sidebar"
                className="icon"
                onClick={() => setSidebar(false)}
              >
                <PanelLeft />
              </button>
            </div>
            <nav>
              <button disabled={busy} className="primary new-chat" onClick={reset}>
                <Plus />
                New chat
                <svg className="threads" viewBox="0 0 120 48" aria-hidden="true">
                  {Array.from({ length: 18 }, (_, i) => (
                    <path
                      key={i}
                      d={`M-6 ${75 - i} C45 ${50 - i * 5} 65 ${-60 + i * 9} 126 ${i * 2 - 4}`}
                    />
                  ))}
                </svg>
              </button>
              <button disabled={busy} className="nav-item find-chat" onClick={() => setView('search')}>
                <Search /> Search chats<kbd>Ctrl K</kbd>
              </button>
              <button className="nav-item" onClick={() => lab()}>
                <Wrench />
                Tool tester
              </button>
              <button className="nav-item" onClick={() => setView('analytics')}>
                <BarChart3 />
                Analytics
              </button>
              <button className="nav-item" onClick={() => setView('evaluation')}>
                <ClipboardCheck />
                Evaluation
              </button>
            </nav>
            <div className="recent">
              <div className="eyebrow">Recent chats</div>
              <div className="chat-list">
                {!chats.length && <div className="no-chats">Your chats will appear here.</div>}
                {chats.map((c) => (
                  <div className={'chat-link ' + (current === c.id ? 'selected' : '')} key={c.id}>
                    <button title={c.title} disabled={busy} onClick={() => openChat(c)}>
                      <i className="stitch" aria-hidden="true" />
                      <span>{c.title}</span>
                    </button>
                    <div className="edit">
                      <button
                        className="icon"
                        disabled={busy}
                        aria-label="Rename chat"
                        onClick={() => edit(c, 'rename')}
                      >
                        <Pencil />
                      </button>
                      <button
                        className="icon"
                        disabled={busy}
                        aria-label="Delete chat"
                        onClick={() => edit(c, 'remove')}
                      >
                        <Trash2 />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
            <div className="connections">
              <div className="eyebrow">Integrations</div>
              {connections.map(({ label, icon: Icon, color, name }) => {
                const available = status?.tools.some((t) => t.name === name)
                return (
                  <button
                    className="integration-link"
                    aria-label={label}
                    title={available ? label : label + ' offline'}
                    key={label}
                    onClick={() => (name === 'search_emails' ? setView('gmail') : lab(name))}
                    disabled={!available}
                  >
                    <Icon className={color} />
                    <span>{label === 'Local notes' ? 'Notes' : label.split(' ')[0]}</span>
                  </button>
                )
              })}
            </div>
            <button className="settings" onClick={() => setView('settings')}>
              <Settings2 />
              Settings
              <ChevronRight />
            </button>
          </aside>
        </>
      )}
      <main>
        <header className="topbar">
          {!sidebar && (
            <button className="icon" aria-label="Open sidebar" onClick={() => setSidebar(true)}>
              <Menu />
            </button>
          )}
          <span className="chat-title" title={activeTitle}>
            {activeTitle}
          </span>
          <div className="right">
            <button className="connected" onClick={() => setView('settings')}>
              <i className={status ? 'dot' : 'dot off'} />
              {status ? 'MCP connected' : latest.startsWith('Server offline') ? 'Offline' : 'Connecting'}
            </button>
            <button
              aria-expanded={activity}
              className="activity-button"
              aria-label="Agent activity"
              onClick={() => {
                setSelected(-1)
                setActivity(!activity)
              }}
            >
              <Activity />
              <span>Activity</span>
            </button>
          </div>
        </header>
        {error && (
          <div className="error banner">
            {error}
            <button className="icon" onClick={() => setError('')}>
              <X />
            </button>
          </div>
        )}
        <ChatArea
          status={status}
          provider={provider}
          selectProvider={setProvider}
          enabled={enabled}
          setEnabled={setEnabled}
          turns={turns}
          busy={busy}
          send={send}
          stop={() => controller.current?.abort()}
          activity={(i) => {
            setSelected(i)
            setActivity(true)
          }}
          latest={latest}
          draftKey={draftKey}
          progress={progress}
        />
      </main>
      {activity && (
        <>
          <button
            className="shade trace-shade"
            aria-label="Dismiss activity"
            onClick={() => setActivity(false)}
          />
          <Timeline
            turn={turns[index]}
            busy={busy && index === turns.length - 1}
            progress={progress}
            provider={liveProvider}
            close={() => setActivity(false)}
          />
        </>
      )}
      {view && (
        <Modal title={panels[view]} close={() => setView(null)}>
          {view === 'gmail' && <Gmail />}
          {view === 'tools' && <ToolLab status={status} initial={tool} />}
          {view === 'analytics' && <Analytics openEvaluation={() => setView('evaluation')} />}
          {view === 'evaluation' && <Evaluation />}
          {view === 'search' && <SearchChats chats={chats} open={openChat} />}
          {view === 'settings' && (
            <>
              <div className="row">
                <b>Local MCP server</b>
                <span>{status ? status.tools.length + ' tools available' : 'Offline'}</span>
              </div>
              {['groq', 'gemini'].map((p) => (
                <div className="row model-name" key={p}>
                  <b>{p}</b>
                  <span>{status?.models[p] || 'Not configured'}</span>
                </div>
              ))}
              <label className="row switch">
                Show activity automatically on desktop
                <input
                  type="checkbox"
                  checked={autoShow}
                  onChange={() => {
                    localStorage.setItem('autoActivity', String(!autoShow))
                    setAutoShow(!autoShow)
                  }}
                />
              </label>
              <p>
                History stays on this computer. For each question, the agent sends up to six previous
                exchanges from this chat and relevant tool results to the selected provider. Use sample
                data only.
              </p>
              <button
                className="secondary"
                onClick={() => {
                  load()
                  setView(null)
                }}
              >
                Refresh connections
              </button>
            </>
          )}
          {view === 'rename' && (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                void updateChat(false)
              }}
            >
              <label className="field">
                Title
                <input
                  autoFocus
                  maxLength={100}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                />
              </label>
              <button className="primary compact" disabled={!title.trim()}>
                Save title
              </button>
            </form>
          )}
          {view === 'remove' && (
            <>
              <p>
                This will permanently remove “{target?.title}” and its saved runs from this computer.
              </p>
              <div className="actions">
                <button className="secondary" onClick={() => setView(null)}>
                  Cancel
                </button>
                <button className="danger" onClick={() => updateChat(true)}>
                  Delete chat
                </button>
              </div>
            </>
          )}
        </Modal>
      )}
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
