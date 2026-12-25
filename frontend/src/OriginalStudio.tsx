import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, Check, Download, FolderOpen, LockKeyhole, LockKeyholeOpen,
  Redo2, Save, Sparkles, Undo2, X } from 'lucide-react'
import { desktop } from './desktop'
import { decode, download, readProject, type useSession } from './session'
import { useModel } from './Provider'
import { track } from './Specimen'
import type { Original, Result, StudioAction } from './transport'
import './OriginalStudio.css'

const starters = [
  ['BOO', 'A haunted candy shop sign with heavy rounded strokes and melting drops below the baseline.'],
  ['Velo', 'A vintage cycling jersey with forward-leaning letters and sharp, tapered ends.'],
  ['Orbit', 'A space station console with squared bowls, open counters and precise stencil gaps.'],
]

type Proof = { info: Original; face: FontFace; font: string; project: string }
type Props = { session: ReturnType<typeof useSession>; initial: string }

function Details({ info }: { info: Original }) {
  const [tab, setTab] = useState('Brief')
  const { brief } = info
  return <section className="original-details">
    <div className="tabs">
      {['Brief', 'History', 'Checks'].map(name => <button key={name} aria-pressed={tab === name}
        onClick={() => setTab(name)}>{name}{name === 'Checks' ? ' · ' + info.issues.length : ''}</button>)}
    </div>
    {tab === 'History' ? <ol reversed>{[...info.history].reverse().map(item =>
      <li key={item.revision}><small>Rev {item.revision}</small> {item.label}</li>)}</ol>
    : tab === 'Checks' ? <div>
      <p>{info.missing ? 'Partial proof. Missing characters' : 'All 95 printable ASCII characters are mapped.'}</p>
      {info.missing && <code>{info.missing}</code>}
      {!info.issues.length && <p>No issues detected. Review the letter shapes before exporting.</p>}
      {info.issues.map((item, index) => <p key={index}>
        <b>{item.severity === 'error' ? 'Error' : 'Warning'} {item.glyphs}</b> · {item.message}</p>)}
    </div> : <div>
      <p>{brief.concept}</p>
      <dl>{(['strokes', 'counters', 'terminals'] as const).map(key =>
        <div key={key}><dt>{key}</dt><dd>{brief[key]}</dd></div>)}</dl>
      {[...brief.motifs, ...brief.constraints].map((text, i) => <p key={i}>{text}</p>)}
      <div className="measurements">{Object.entries(brief.metrics).map(([key, value]) =>
        <div key={key}><small>{key.replaceAll('_', ' ')}</small><strong>{value}</strong></div>)}</div>
    </div>}
  </section>
}

export function OriginalStudio({ session, initial }: Props) {
  const { busy, cancel, canCancel, run, error, setError, setOriginal, generatedDirty, setGeneratedDirty } = session
  const [current, setCurrent] = useState<Proof>()
  const [preview, setPreview] = useState<Proof>()
  const [before, setBefore] = useState(false)
  const [mode, setMode] = useState<'edit' | 'expand'>('edit')
  const [family, setFamily] = useState('Untitled')
  const [seed, setSeed] = useState('HOno')
  const [specimen, setSpecimen] = useState('')
  const [prompt, setPrompt] = useState('')
  const [selected, setSelected] = useState('')
  const [size, setSize] = useState(128)
  const [batchLimit, setBatchLimit] = useState(1)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState('')
  const picker = useRef<HTMLInputElement>(null)
  const disabled = !!busy || saving
  const model = useModel(run, disabled)
  const visible = before ? current : preview ?? current
  const info = visible?.info
  const state = current?.info
  const sample = info ? specimen : seed
  const covered = 95 - (info?.missing.length ?? 94)
  const validFamily = /^[A-Za-z0-9][A-Za-z0-9 -]{0,47}$/.test(family.trim())
  const expanding = !!state?.missing && mode === 'expand'
  const maxBatches = Math.ceil((state?.missing.length ?? 0) / 4)
  const batches = Math.min(batchLimit, maxBatches)
  const calls = !state ? 2 : expanding ? batches : 1
  const targets = expanding ? state!.references : selected
  const locked = [...selected].filter(c => state?.locks.includes(c))
  const allLocked = !!selected && locked.length === [...selected].length
  const blocked = disabled || !!preview
  const dirty = generatedDirty || !!preview
  const distinct = [...new Set(sample.replaceAll(' ', ''))].join('')
  const seedCount = new Set(seed.replaceAll(' ', '')).size
  const validSeed = /^[A-Za-z ]{1,32}$/.test(seed) && seedCount >= 1 && seedCount <= 8
  const missing = info && [...distinct].filter(c => !info.letters.includes(c)).join('')
  const canvas = useRef<HTMLElement>(null)
  const ready = !state ? validSeed && validFamily && !!prompt.trim()
    : expanding ? batches > 0 : !!selected && !locked.length && !!prompt.trim()
  useEffect(() => {
    session.setPendingDesign(!!preview)
    return () => session.setPendingDesign(false)
  }, [preview])
  const faces = useRef(new Set<FontFace>())

  useEffect(() => {
    if (initial) void request('open', initial)
    return () => { for (const face of faces.current) document.fonts.delete(face) }
  }, [])
  useEffect(() => {
    for (const face of faces.current) {
      if (face !== current?.face && face !== preview?.face) {
        document.fonts.delete(face)
        faces.current.delete(face)
      }
    }
  }, [current, preview])
  useEffect(() => {
    if (!notice) return
    const timeout = setTimeout(() => setNotice(''), 3500)
    return () => clearTimeout(timeout)
  }, [notice])

  function commit(next: Proof, opened = false) {
    setCurrent(next)
    if (opened) {
      canvas.current?.scrollTo(0, 0)
      setBatchLimit(1)
    }
    setPreview(undefined)
    setBefore(false)
    setGeneratedDirty(!opened)
    if (opened || preview) setPrompt('')
    setError('')
    if (!current || opened) {
      setSelected('')
      if (opened) setSpecimen([...next.info.letters].slice(0, 8).join(''))
    } else setSelected(old => [...old].filter(c => next.info.letters.includes(c)).join(''))
    if (opened || !next.info.missing) setMode('edit')
  }

  async function request(action: StudioAction, archive = current?.project) {
    setNotice('')
    model.setOutcome('')
    const generate = action === 'new' || action === 'edit' || action === 'expand'
    const params = action === 'new' ? { family: family.trim(), sample: seed, prompt: prompt.trim() }
      : action === 'edit' ? { letters: selected, prompt: prompt.trim() }
      : action === 'expand' ? { batches }
      : action === 'lock' || action === 'unlock' ? { letters: selected }
      : action === 'export' ? { complete: !state?.missing } : {}
    await run({ method: 'studio', action, project: archive, ...params,
      provider: generate ? model.provider : undefined }, undefined, async (reply: Result) => {
      if (!reply.font || !reply.studio) throw new Error('Missing design proof.')
      if (action === 'export') {
        if (!current || current.font !== reply.font) throw new Error('Export differs from this preview.')
        const suffix = current.info.missing ? '-Proof' : ''
        const name = current.info.family.slice(0, 48 - suffix.length).trimEnd() + suffix
        if (await download(name + '.ttf', decode(reply.font))) setNotice('TTF exported')
        return
      }
      if (!reply.project) throw new Error('Missing project data.')
      const face = await new FontFace('Original-' + reply.id, decode(reply.font)).load()
      faces.current.add(face)
      document.fonts.add(face)
      const next = { face, info: reply.studio, font: reply.font, project: reply.project }
      if (generate) {
        if (action === 'new') setSpecimen(seed)
        setBefore(false)
        setPreview(next)
        canvas.current?.scrollTo(0, 0)
      } else commit(next, action === 'open')
    })
  }

  function leave() {
    if (dirty && !confirm('Leave this design and discard unsaved changes?')) return
    setError('')
    setGeneratedDirty(false)
    setOriginal(null)
  }

  async function open(file?: File) {
    if (!desktop && !file) return
    if (dirty && !confirm('Replace your unsaved original design?')) return
    try {
      const data = desktop ? await desktop.invoke<string | null>('open_project') : await readProject(file!)
      if (data) await request('open', data)
    } catch (e) { setError(String(e)) }
  }

  async function save() {
    if (!current) return
    setSaving(true)
    try {
      if (await download(current.info.family + '.typecraft', decode(current.project))) {
        setGeneratedDirty(false)
        setNotice('Project saved')
      }
    } catch (e) { setError(String(e)) }
    finally { setSaving(false) }
  }

  return <>
    <header className="original-bar">
      <button disabled={disabled} onClick={leave}><ArrowLeft />Presets</button>
      <strong>{info?.family ?? 'New design'}</strong>
      {state && <>
        <button aria-label="Undo" disabled={blocked || !state.canUndo} onClick={() => request('undo')}><Undo2 /></button>
        <button aria-label="Redo" disabled={blocked || !state.canRedo} onClick={() => request('redo')}><Redo2 /></button>
      </>}
      <div className="actions">
        <input hidden ref={picker} aria-label="Original project file" type="file" accept=".typecraft"
          onChange={e => { void open(e.target.files?.[0]); e.target.value = '' }} />
        <button aria-label="Open original" disabled={blocked} onClick={() => desktop ? void open() : picker.current?.click()}>
          <FolderOpen /><span>Open original</span></button>
        {state && <>
          <button aria-label="Save project" disabled={blocked} onClick={save}><Save /><span>Save project</span></button>
          <button className="primary" disabled={blocked || state.issues.some(i => i.severity === 'error')}
            onClick={() => request('export')}><Download />{state.missing ? 'Export proof TTF' : 'Export TTF'}</button>
        </>}
      </div>
    </header>
    <div className="original-work">
      <aside className="original-form">
        {preview && <div className="decision">
          <small>PREVIEW</small>
          <h2>Keep this design?</h2>
          <p>Check the specimen and diagnostics. Your previous design stays unchanged until you accept.</p>
          {preview.info.issues.some(i => i.severity === 'error') &&
            <p role="alert">This preview failed validation. Review Checks and try again.</p>}
          <button className="primary" disabled={preview.info.issues.some(i => i.severity === 'error')}
            onClick={() => commit(preview)}><Check />Accept preview</button>
          <button onClick={() => { setPreview(undefined); setBefore(false); setError('') }}>Discard preview</button>
        </div>}
        <div className="provider" hidden={!!preview}>
          <fieldset disabled={disabled}>
            {state ? <div className="choices">
              <button aria-pressed={!expanding} onClick={() => setMode('edit')}>Refine letters</button>
              <button disabled={!state.missing} aria-pressed={expanding} onClick={() => setMode('expand')}>Expand set</button>
            </div> : <>
              <h2>Design from a prompt</h2>
              <p>Start with a few letters. Approve the shapes, then grow the character set.</p>
            </>}
            {expanding ? <label>Request budget
              <select value={batches} onChange={e => setBatchLimit(+e.target.value)}>
                {Array.from({ length: maxBatches }, (_, i) =>
                  <option value={i + 1} key={i}>{i + 1} {i ? 'batches' : 'batch'} · {Math.min((i + 1) * 4, state!.missing.length)} characters</option>)}
              </select>
            </label> : <>
              {state && <p>{selected ? 'Selected · ' + selected : 'Select up to 8 letters in the grid.'}
                {locked.length > 0 && ' Unlock selected letters before editing.'}</p>}
              <label>{state ? 'Describe a change' : 'Describe your font'}
                <textarea value={prompt} maxLength={500} rows={3} onChange={e => setPrompt(e.target.value)}
                  placeholder={state ? 'Make the curves softer…' : 'Hand-painted lettering for a haunted carnival…'} />
              </label>
            </>}
            {model.fields}
            {model.outcome && model.outcome !== 'error' && <p role="status">{model.outcome}</p>}
            <div className="outgoing">
              <strong>{model.cloud ? 'Cloud' : 'Local'} · {calls} model {calls > 1 ? 'calls' : 'call'} · up to {2 * calls} attempts</strong>
              <p>{!state ? 'Sends your prompt, then the prompt, design brief and distinct starting letters.'
                : expanding ? 'Sends the brief, reference outlines and requested characters in groups of four.'
                : 'Sends your prompt, the brief and selected outlines.'}
                {' '}Each call includes instructions and the model name. {model.cloud
                  ? 'Your saved key authenticates requests. Charges and data retention may apply.'
                  : 'A local service may forward data.'}</p>
              {state && <details><summary>Review design data</summary><code>{JSON.stringify({
                brief: state.brief, letters: expanding ? state.missing.slice(0, batches * 4) : targets,
                drawings: Object.fromEntries([...targets].map(c => [c, state.glyphs[c]])),
              })}</code></details>}
            </div>
          </fieldset>
          <button className="primary" disabled={!model.ready || !ready || model.hasKeyInput}
            onClick={() => request(!state ? 'new' : expanding ? 'expand' : 'edit')}>
            <Sparkles />{model.cloud ? 'Send to cloud' : 'Send locally'} and preview</button>
        </div>
        {busy && <div className="status" role="status"><i className="working"/><span>{busy}</span>
          {canCancel && <button onClick={cancel}>Cancel</button>}</div>}
        {error && <div className="design-error" role="alert">{error}
          <button aria-label="Dismiss" onClick={() => setError('')}><X /></button></div>}
        {notice && <p role="status">{notice}</p>}
      </aside>
      <main ref={canvas} aria-label="Original lettering" className="original-canvas">
        <div className="row">
          <h2>{info ? (preview ? 'Design preview' : 'Specimen') : 'Sample layout'}</h2>
          {preview && current && <div className="filters">
            <button aria-pressed={before} onClick={() => setBefore(true)}>Before</button>
            <button aria-pressed={!before} onClick={() => setBefore(false)}>After</button>
          </div>}
          <label className="size">{size}px<input type="range" min="32" max="232" aria-label="Specimen size"
            style={track(size, 32, 232)} value={size} onChange={e => setSize(+e.target.value)} /></label>
        </div>
        <div className="original-sheet">
          {!info && <fieldset className="seed-fields" disabled={disabled}>
            <label>Family name<input value={family} maxLength={48} onChange={e => setFamily(e.target.value)} /></label>
            <label>Starting letters<input value={seed} aria-invalid={!validSeed} maxLength={32} spellCheck={false}
              onChange={e => setSeed(e.target.value)} /></label>
            {!validFamily && <p>Start with a letter or digit. Use English letters, digits, spaces and hyphens.</p>}
            <small className={validSeed ? '' : 'absent'}>Use 1–8 different letters from A–Z and a–z. Spaces and repeats are fine.</small>
          </fieldset>}
          <div className="original-line" style={{fontFamily: visible?.face.family ?? session.snapshot?.face.family, fontSize: size}}>
            {info ? [...sample].map((c,i) => c === ' ' || info.letters.includes(c) ? c :
              <span className="absent" key={i} title={'Missing ' + c}>□</span>) : sample || 'HOno'}
          </div>
          {info ? <div className="row"><input aria-label="Sample text" maxLength={64} value={sample} spellCheck={false}
            onChange={e => setSpecimen(e.target.value)} /><small>Revision {info.revision}</small></div>
            : <small>Example in {session.snapshot?.document.family} · Generate a preview to see your design</small>}
          {!!missing && <p>Missing from this font · {missing}</p>}
        </div>
        {!info && <section className="examples">
          <div className="row"><h2>Try a starting point</h2><small>Fills in the letters and prompt</small></div>
          {starters.map(([word, idea]) => <button key={word} disabled={disabled} className="suggest"
            onClick={() => { setSeed(word); setPrompt(idea) }}>
            <b style={{fontFamily: session.snapshot?.face.family}}>{word}</b>{idea}
          </button>)}
        </section>}
        {info && <>
          <div className="row"><b>{info.missing ? 'Partial proof' : 'Complete ASCII'} · {covered}/95 including space</b>
            <small>{info.locks.length} locked</small></div>
          <div className="coverage"><div style={{width: (covered / 95 * 100) + '%'}} /></div>
          <div className="row"><h2>Glyphs</h2>
            <div>
              <button disabled={blocked || !selected} onClick={() => setSelected('')}>Clear selection</button>
              <button disabled={blocked || !selected} onClick={() => request(allLocked ? 'unlock' : 'lock')}>
                {allLocked ? <LockKeyholeOpen /> : <LockKeyhole />}{allLocked ? 'Unlock' : 'Lock'} selection</button>
            </div>
          </div>
          <div className="grid" style={{'--proof': visible?.face.family} as React.CSSProperties}>
            {[...info.letters].map(c => <button key={c} aria-label={'Select ' + c} aria-pressed={selected.includes(c)}
              disabled={blocked || ([...selected].length >= 8 && !selected.includes(c))}
              onClick={() => setSelected(old => old.includes(c) ? old.replace(c, '') : old + c)}>
              {c}<small>{c} {info.locks.includes(c) && <LockKeyhole aria-label="Locked" />}</small></button>)}
          </div>
          <Details info={info} />
        </>}
      </main>
    </div>
  </>
}
