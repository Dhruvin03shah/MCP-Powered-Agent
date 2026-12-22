import { useState, useEffect } from 'react'
import {
  ArrowLeft,
  ChevronRight,
  Mail,
  Pencil,
  Search,
  RefreshCw,
  LoaderCircle,
  Check,
  CircleAlert,
  X,
} from 'lucide-react'
import { api, type Preview } from './api'
import './email.css'

type Account = { connected: boolean; email?: string; connecting?: boolean }
type Message = {
  id: string
  from: string
  subject: string
  date: string
  body?: string
  truncated?: boolean
}
type Outcome = { status: 'sent' | 'rejected' | 'failed'; message: string }
type Fields = Omit<Preview, 'ticket'>

async function tool(name: string, args: Record<string, string>) {
  const reply = await api<{ error: boolean; output: string; preview?: Preview }>('tool', 'POST', {
    name,
    arguments: args,
  })
  if (reply.error) throw new Error(reply.output)
  return reply
}

export function EmailReview({ draft }: { draft?: Preview }) {
  const [current, setCurrent] = useState(draft)
  const [edit, setEdit] = useState(!draft)
  const [fields, setFields] = useState<Fields>({
    to: draft?.to || '',
    subject: draft?.subject || '',
    body: draft?.body || '',
  })
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState<Outcome>()
  async function review() {
    if (working) return
    setWorking(true)
    setError('')
    try {
      const next = current
        ? await api<Preview>('email/revise', 'POST', { ...fields, ticket: current.ticket })
        : (await tool('send_email', fields)).preview
      if (!next) throw new Error('Cannot prepare preview.')
      setCurrent(next)
      setEdit(false)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setWorking(false)
    }
  }
  async function decide(approve: boolean) {
    if (!current || working || result) return
    setWorking(true)
    try {
      setResult(await api<Outcome>('email/decision', 'POST', { ticket: current.ticket, approve }))
    } catch (e) {
      setResult({
        status: 'failed',
        message: (e as Error).message.startsWith('This preview')
          ? (e as Error).message
          : approve
            ? 'Could not confirm delivery. Check Gmail Sent before retrying.'
            : 'Could not confirm rejection. No send was requested.',
      })
    } finally {
      setWorking(false)
    }
  }
  if (edit || !current)
    return (
      <form
        className="mail-edit"
        onSubmit={(e) => {
          e.preventDefault()
          void review()
        }}
      >
        <label className="field">
          To
          <input
            type="email"
            required
            maxLength={254}
            value={fields.to}
            placeholder="Recipient email address"
            onChange={(e) => setFields({ ...fields, to: e.target.value })}
          />
        </label>
        <label className="field">
          Subject
          <input
            required
            maxLength={200}
            value={fields.subject}
            onChange={(e) => setFields({ ...fields, subject: e.target.value })}
          />
        </label>
        <label className="field">
          Message
          <textarea
            rows={7}
            required
            maxLength={6000}
            value={fields.body}
            onChange={(e) => setFields({ ...fields, body: e.target.value })}
          />
        </label>
        {error && (
          <p className="mail-error" role="alert">
            {error}
          </p>
        )}
        <div className="email-buttons">
          {current && (
            <button
              type="button"
              disabled={working}
              className="secondary"
              onClick={() => {
                const { to, subject, body } = current
                setFields({ to, subject, body })
                setError('')
                setEdit(false)
              }}
            >
              Cancel edits
            </button>
          )}
          <button type="submit" className="primary compact" disabled={working}>
            {working ? 'Preparing…' : 'Review email'}
          </button>
        </div>
      </form>
    )
  return (
    <section className="email-review" aria-label="Review email">
      <strong>{result ? 'Email decision' : 'Review email'}</strong>
      <dl>
        <dt>To</dt>
        <dd>{current.to}</dd>
        <dt>Subject</dt>
        <dd>{current.subject}</dd>
      </dl>
      <div className="email-body">{current.body}</div>
      {result ? (
        <p role="status" className={'mail-result ' + result.status}>
          {result.status === 'sent' ? <Check /> : result.status === 'failed' ? <CircleAlert /> : <X />}
          {result.message}
        </p>
      ) : (
        <>
          <p>
            Approval sends this exact message from your connected Gmail account. The preview expires
            after 10 minutes.
          </p>
          <div className="email-buttons">
            <button type="button" className="secondary" disabled={working} onClick={() => setEdit(true)}>
              <Pencil size={14} />
              Edit
            </button>
            <button type="button" className="secondary" disabled={working} onClick={() => decide(false)}>
              Reject
            </button>
            <button
              type="button"
              className="primary compact"
              disabled={working}
              onClick={() => decide(true)}
            >
              {working ? 'Processing…' : 'Approve and send'}
            </button>
          </div>
        </>
      )}
    </section>
  )
}

export function Gmail() {
  const [account, setAccount] = useState<Account>()
  const [query, setQuery] = useState('in:inbox')
  const [hits, setHits] = useState<Message[]>()
  const [selected, setSelected] = useState<Message>()
  const [compose, setCompose] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  async function perform(label: string, action: () => Promise<void>) {
    setPending(label)
    setError('')
    try {
      await action()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setPending('')
    }
  }
  function refresh(action?: 'connect' | 'disconnect') {
    setConfirm(false)
    void perform(
      action === 'connect' ? 'Finish signing in to your test account in Google…' : 'Checking account…',
      async () => {
        const next = action
          ? await api<Account>('gmail/' + action, 'POST', {})
          : await api<Account>('gmail')
        setAccount(next)
        if (action || account?.email !== next.email) {
          setHits(undefined)
          setSelected(undefined)
          setCompose(false)
        }
      },
    )
  }
  useEffect(() => {
    refresh()
  }, [])
  useEffect(() => {
    if (!account?.connecting) return
    const timer = setTimeout(() => refresh(), 2500)
    return () => clearTimeout(timer)
  }, [account])
  function search(value: string) {
    if (!value.trim() || pending) return
    setQuery(value)
    setSelected(undefined)
    setHits(undefined)
    void perform('Searching Gmail…', async () => {
      const { output } = await tool('search_emails', { query: value.trim() })
      setHits(output === 'No matching emails.' ? [] : JSON.parse(output))
    })
  }
  function open(id: string) {
    void perform('Opening email…', async () => {
      const { output } = await tool('read_email', { message_id: id })
      setSelected(JSON.parse(output))
    })
  }
  const busy = !!pending || !!account?.connecting
  return (
    <div className="mailbox">
      <div className="mail-account">
        <span className="mail-logo">
          <Mail />
        </span>
        <div>
          <small>
            {account?.connected
              ? 'Connected'
              : account?.connecting
                ? 'Signing in'
                : account
                  ? 'Disconnected'
                  : 'Gmail account'}
          </small>
          <b>{account?.email || 'Test mailbox'}</b>
        </div>
        <button className="icon" disabled={busy} aria-label="Refresh account" onClick={() => refresh()}>
          <RefreshCw size={15} />
        </button>
        {account?.connected ? (
          <button disabled={busy} className="secondary" onClick={() => setConfirm(!confirm)}>
            Disconnect
          </button>
        ) : (
          (account || error) && (
            <button className="primary compact" disabled={busy} onClick={() => refresh('connect')}>
              Connect Gmail
            </button>
          )
        )}
      </div>
      {confirm && (
        <div className="mail-confirm">
          <p>
            Remove this device’s saved Gmail token and clear pending approvals? Your messages stay in
            Gmail. Google account permissions remain until revoked separately.
          </p>
          <div className="email-buttons">
            <button className="secondary" onClick={() => setConfirm(false)}>
              Cancel
            </button>
            <button className="danger" onClick={() => refresh('disconnect')}>
              Disconnect account
            </button>
          </div>
        </div>
      )}
      {busy && (
        <p role="status" className="mail-result">
          <LoaderCircle className="spin" />
          {pending || 'Complete sign-in in your browser…'}
        </p>
      )}
      {error && (
        <p role="alert" className="mail-error">
          {error}
        </p>
      )}
      {account?.connected && !confirm && (
        <>
          {selected || compose ? (
            <>
              <button
                className="mail-back"
                onClick={() => {
                  setCompose(false)
                  setSelected(undefined)
                  setError('')
                }}
              >
                <ArrowLeft size={16} />
                Back to search
              </button>
              {selected ? (
                <article className="mail-reader">
                  <h3>{selected.subject || '(No subject)'}</h3>
                  <b>{selected.from}</b>
                  <small>{selected.date}</small>
                  <div>{selected.body}</div>
                  {selected.truncated && <p>Showing the first 12,000 characters.</p>}
                </article>
              ) : (
                <EmailReview />
              )}
            </>
          ) : (
            <>
              <form
                className="mail-search"
                onSubmit={(e) => {
                  e.preventDefault()
                  search(query)
                }}
              >
                <label>
                  <Search size={17} />
                  <input
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search by sender, subject or keyword"
                    maxLength={400}
                    aria-label="Search Gmail"
                  />
                </label>
                <button className="primary compact" disabled={busy || !query.trim()}>
                  Search
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() => {
                    setCompose(true)
                    setError('')
                  }}
                >
                  <Pencil size={14} />
                  Compose
                </button>
              </form>
              <div className="mail-filters">
                {[
                  ['Inbox', 'in:inbox'],
                  ['Unread', 'in:inbox is:unread'],
                  ['Last 7 days', 'newer_than:7d'],
                  ['Sent', 'in:sent'],
                ].map(([title, q]) => (
                  <button className="chip" key={q} disabled={busy} onClick={() => search(q)}>
                    {title}
                  </button>
                ))}
              </div>
              {hits === undefined ? (
                !busy &&
                !error && (
                  <div className="mail-empty">
                    <Mail />
                    <b>Search your test mailbox</b>
                    <p>Choose a filter or enter a Gmail query to see up to five messages.</p>
                  </div>
                )
              ) : hits.length === 0 ? (
                <p>No matching emails. Try another search.</p>
              ) : (
                <div className="mail-list">
                  {hits.map((m) => (
                    <button key={m.id} disabled={busy} onClick={() => open(m.id)}>
                      <div>
                        <b>{m.subject || '(No subject)'}</b>
                        <span>{m.from}</span>
                        <small>{m.date}</small>
                      </div>
                      <ChevronRight size={18} />
                    </button>
                  ))}
                </div>
              )}
            </>
          )}
          <p className="mail-note">
            This panel uses Gmail directly through MCP. In chat, your model provider can receive message
            contents.
          </p>
        </>
      )}
      {account && !account.connected && !busy && (
        <p>
          Connect your test Gmail account to search, read and prepare emails. Every send needs your
          approval.
        </p>
      )}
    </div>
  )
}
