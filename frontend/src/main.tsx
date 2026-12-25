import { formats, type Format, type Validation } from './exports'
import { desktop } from './desktop'
import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ArrowUp, Check, ChevronDown, Download, FolderOpen, Italic, MoveHorizontal,
  Droplet, Redo2, Save, Sparkle, Square, Undo2, X } from 'lucide-react'
import { OriginalStudio } from './OriginalStudio'
import { Provider } from './Provider'
import { Specimen } from './Specimen'
import { Inspector } from './Inspector'
import { readProject, useSession } from './session'
import './style.css'

const suggestions = [
  ['Make it 10% wider', MoveHorizontal],
  ['Tilt the R by 12 degrees', Italic],
  ['Use rounded', Square],
  ['Make a Halloween font', Droplet],
] as const

function Studio() {
  const session = useSession()
  const { snapshot: s, run, busy, canCancel, cancel, turns, dirty, error, setError } = session
  const [prompt, setPrompt] = useState('')
  const [panel, setPanel] = useState<'chat' | 'history'>('chat')
  const [selected, setSelected] = useState('A')
  const [menu, setMenu] = useState<'save' | 'export' | 'rename' | null>(null)
  const [notice, setNotice] = useState('')
  const [reports, setReports] = useState<Partial<Record<Format, Validation>>>({})
  useEffect(() => { setReports({}) }, [s])
  const picker = useRef<HTMLInputElement>(null)
  const thread = useRef<HTMLDivElement>(null)
  const family = s?.document.family ?? 'Orbit'
  const disabled = Boolean(busy) || !s

  useEffect(() => {
    const close = (e: PointerEvent) => {
      if (!(e.target as Element)?.closest('.dropdown')) setMenu(null)
    }
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') setMenu(null) }
    document.addEventListener('pointerdown', close)
    document.addEventListener('keydown', key)
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', key) }
  }, [])
  useEffect(() => {
    if (thread.current) thread.current.scrollTop = thread.current.scrollHeight
  }, [turns, panel, s])
  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(''), 3000)
    return () => clearTimeout(timer)
  }, [notice])

  async function send(text: string) {
    if (!text.trim() || disabled) return
    setMenu(null)
    setPanel('chat')
    const ok = await run({ method: 'prompt', prompt: text.trim() })
    if (ok) setPrompt(previous => previous === text ? '' : previous)
  }

  async function open(file?: File) {
    if (!desktop && !file) return
    if (dirty && !confirm('Replace unsaved changes with this project?')) return
    try {
      const project = desktop ? await desktop.invoke<string | null>('open_project') : await readProject(file!)
      if (project !== null && await run({ method: 'open', project })) {
        setPanel('history')
        setPrompt('')
        setNotice('Project opened')
      }
    } catch (e) { setError(String(e)) }
  }

  function exportOption(format: Format) {
    const { label } = formats[format]
    const report = reports[format]
    return <div key={format}>
      <button onClick={() => {
        setMenu(null)
        setNotice('')
        void run({ method: 'export', format }, result => {
          setReports(previous => ({ ...previous, [format]: result }))
          setNotice(label + ' · ' + result.checks + ' checks' +
            (result.warnings.length ? ' · Review warnings in Export' : ' · Validated'))
        })
      }}>{label}</button>
      {report && <div className="export-report">
        <small><Check />{report.checks} checks</small>
        {!!report.warnings.length && <details>
          <summary>Warnings ({report.warnings.length})</summary>
          {report.warnings.map((warning, index) => <p key={index}>{warning}</p>)}
        </details>}
      </div>}
    </div>
  }

  const toggle = (key: typeof menu) => setMenu(key === menu ? null : key)
  if (session.original !== null) return <OriginalStudio session={session} initial={session.original} />

  return <>
    <header>
      <h1><svg width="36" height="30" viewBox="0 0 36 30" aria-hidden="true">
        <path d="M4 2h23l-1.3 5.6h-8L13 26H6.6l4.7-18.4H2.7zM17.7 11h18l-1.2 5H29l-3.4 13h-5.8l3.4-13h-6.8z"/>
      </svg>Typecraft</h1>
      <div className="dropdown name">
        <button className="family" disabled={disabled} onClick={() => toggle('rename')}
          aria-label="Rename family" aria-expanded={menu === 'rename'}><span>{family}</span><ChevronDown /></button>
        {menu === 'rename' && <form className="popover" onSubmit={e => {
          e.preventDefault()
          void send('Rename it to ' + new FormData(e.currentTarget).get('name'))
        }}>
          <label>Family name<input autoFocus name="name" required maxLength={48} defaultValue={family} /></label>
          <button className="primary">Rename</button>
        </form>}
      </div>
      <button title="Undo" aria-label="Undo" disabled={disabled || !s?.canUndo} onClick={() => run({ method: 'undo' })}><Undo2 /></button>
      <button title="Redo" aria-label="Redo" disabled={disabled || !s?.canRedo} onClick={() => run({ method: 'redo' })}><Redo2 /></button>
      <div className="actions">
        <button className="start-design" disabled={disabled} aria-label="New design" title="Design from a prompt"
          onClick={() => { setError(''); setMenu(null); session.setOriginal('') }}><Sparkle /><span>New design</span></button>
        <input hidden type="file" ref={picker} accept=".typecraft" aria-label="Project file"
          onChange={e => { void open(e.target.files?.[0]); e.target.value = '' }} />
        <button disabled={disabled} aria-label="Open project" onClick={() => desktop ? void open() : picker.current?.click()}><FolderOpen /><span>Open</span></button>
        <div className="dropdown">
          <button disabled={disabled} aria-label="Save project" onClick={() => toggle('save')} aria-expanded={menu === 'save'}>
            <Save /><span>Save project</span>
          </button>
          {menu === 'save' && <div className="popover">
            {[false, true].map(includeChat => <button key={String(includeChat)} onClick={async () => {
              setMenu(null)
              if (await run({ method: 'save', includeChat })) setNotice(desktop ? 'Project saved' : 'Project downloaded')
            }}>{includeChat ? 'Include prompt text' : 'Save without prompt text'}</button>)}
          </div>}
        </div>
        <div className="dropdown">
          <button className="primary" disabled={disabled} onClick={() => toggle('export')} aria-expanded={menu === 'export'}><Download />Export</button>
          {menu === 'export' && s && <div className="popover export-menu">
            <small>Regular · Revision {s.revision}</small>
            {exportOption('ttf')}
            {exportOption('otf')}
            {exportOption('woff2')}
            {s.document.decorations?.length
              ? <small>Clear decorations for variable export</small>
              : <><small>Variable · 400–700</small>
                {exportOption('vttf')}
                {exportOption('vwoff2')}</>}
          </div>}
        </div>
      </div>
    </header>
    <div className="workspace">
      <aside className="conversation">
        <div className="tabs">{(['chat', 'history'] as const).map(key =>
          <button key={key} aria-pressed={panel === key} onClick={() => setPanel(key)}>{key}</button>)}</div>
        <div className="thread" ref={thread}>
          {panel === 'history' ? s?.history.map(item =>
            <button key={item.revision} className="version" disabled={disabled || item.revision === s.revision}
              onClick={() => run({ method: 'restore', revision: item.revision })}>
              <small>Revision {item.revision} {item.revision === s.revision && <Check />}</small>
              {item.label}
            </button>) : turns.length === 0 ?
            <div className="welcome">
              <h2><Sparkle />What would you like to change?</h2>
              <p>Try a starting point or refine {family}.</p>
              {suggestions.map(([text, Icon]) => <button className="suggest" key={text} disabled={disabled}
                onClick={() => send(text)}><Icon />{text}</button>)}
            </div> : turns.map((turn, i) =>
            <div key={i} className="turn">
              <p>{turn.text}</p><div><Sparkle />{turn.summary}</div><small>Revision {turn.revision}</small>
            </div>)}
        </div>
        <Provider prompt={prompt} doc={s?.document} run={run} disabled={disabled} error={error}
          onSent={() => { setPrompt(''); setPanel('chat') }} />
        <form className="composer" onSubmit={e => { e.preventDefault(); void send(prompt) }}>
          <textarea aria-label="Describe a change" placeholder="Describe a change…" maxLength={500}
            value={prompt} onChange={e => setPrompt(e.target.value)}
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault(); void send(prompt)
              }
            }} />
          <button className="primary" aria-label="Send prompt" disabled={disabled || !prompt.trim()}><ArrowUp /></button>
        </form>
        <div className="status" role="status"><i className={busy ? 'working' : !s ? 'failed' : ''} />
          <span>{busy || (s ? 'Offline mode' : 'Engine unavailable')}</span>
          {busy && s && canCancel ? <button onClick={cancel}>Cancel</button> : s && <small>Rev {s.revision}</small>}
        </div>
      </aside>
      <Specimen snapshot={s} selected={selected} select={setSelected} />
      <Inspector snapshot={s} run={run} disabled={disabled} doc={s?.document} send={send} selected={selected}
        reset={() => run({ method: 'reset' })} />
    </div>
    {(error || notice) && <div className="toast" role={error ? 'alert' : 'status'}>
      {error || notice}
      {error && !s && <button onClick={() => location.reload()}>Retry</button>}
      <button aria-label="Dismiss" onClick={() => { setError(''); setNotice('') }}><X /></button>
    </div>}
  </>
}

createRoot(document.getElementById('root')!).render(<Studio />)
