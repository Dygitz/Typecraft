import { useRef, useState } from 'react'
import { Sparkles, X } from 'lucide-react'
import type { FontDocument, Input } from './transport'
import './Provider.css'

export interface ProviderConfig {
  kind: 'local' | 'cloud'
  endpoint: string
  model: string
}

type Props = {
  prompt: string
  doc?: FontDocument
  run: (command: Omit<Input, 'id' | 'expectedRevision'>) => Promise<boolean>
  disabled: boolean
  error: string
  onSent: () => void
}

const parameters = ['stem', 'width', 'spacing', 'roundness', 'soften', 'slant', 'contrast', 'a']

export function useModel(run: Props['run'], disabled: boolean) {
  const password = useRef<HTMLInputElement>(null)
  const [kind, setKind] = useState<ProviderConfig['kind']>('local')
  const [services, setServices] = useState({
    local: { endpoint: 'http://127.0.0.1:11434/v1/chat/completions', model: '' },
    cloud: { endpoint: '', model: '' },
  })
  const [hasKeyInput, setHasKeyInput] = useState(false)
  const [outcome, setOutcome] = useState('')
  const provider = { kind, ...services[kind] }
  const cloud = kind === 'cloud'
  const ready = !!(provider.endpoint && provider.model) && !disabled

  function clearKey() {
    if (password.current) password.current.value = ''
    setHasKeyInput(false)
    setOutcome('')
  }

  function update(key: 'model' | 'endpoint', value: string) {
    if (key === 'endpoint') clearKey()
    setServices(old => ({ ...old, [kind]: { ...old[kind], [key]: value } }))
  }

  async function changeKey(remove: boolean) {
    const secret = remove ? '' : password.current?.value
    if (!remove && !secret) return
    if (remove && !confirm('Delete the saved key for this endpoint?')) return
    clearKey()
    const ok = await run({ method: 'credential', provider, secret })
    setOutcome(ok ? (remove ? 'Key deleted.' : 'Key saved in the OS keychain.') : 'error')
  }

  const fields = <>
        <div className="choices">
          {(['local', 'cloud'] as const).map(mode =>
            <button key={mode} aria-pressed={kind === mode} onClick={() => {
              clearKey()
              setKind(mode)
            }}>{mode === 'local' ? 'Local' : 'Cloud'}</button>)}
        </div>
        <label>Chat completions URL
          <input type="url" spellCheck={false} autoComplete="off" value={provider.endpoint}
            maxLength={512} placeholder="https://api.example.com/v1/chat/completions"
            onChange={e => update('endpoint', e.target.value)} />
        </label>
        <label>Model
          <input autoComplete="off" spellCheck={false} maxLength={160} value={provider.model}
            placeholder="Model identifier" onChange={e => update('model', e.target.value)} />
        </label>
        {cloud && <>
          <button className="groq" onClick={() => {
            clearKey()
            setServices(old => ({ ...old, cloud: {
              endpoint: 'https://api.groq.com/openai/v1/chat/completions', model: 'openai/gpt-oss-120b',
            } }))
          }}>Use Groq settings</button>
          <label>API key for this URL
            <input type="password" autoComplete="off" maxLength={1024} ref={password}
              placeholder="Leave blank to use a saved key" onChange={e => setHasKeyInput(!!e.target.value)} />
          </label>
          <div className="key-actions">
            <button disabled={!ready || !hasKeyInput} onClick={() => changeKey(false)}>Save to keychain</button>
            <button disabled={!ready} onClick={() => changeKey(true)}>Delete saved key</button>
          </div>
        </>}
  </>
  return { fields, provider, cloud, ready, hasKeyInput, clearKey, outcome, setOutcome }
}

export function Provider({ prompt, doc, run, disabled, error, onSent }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [draft, setDraft] = useState('')
  const { fields, provider, cloud, ready, hasKeyInput, clearKey, outcome, setOutcome } = useModel(run, disabled)
  const design = Object.fromEntries(Object.entries(doc?.design ?? {}).filter(([k]) => parameters.includes(k)))

  async function send() {
    setOutcome('')
    if (await run({ method: 'model', provider, prompt: draft.trim() })) {
      onSent()
      dialog.current?.close()
    } else setOutcome('error')
  }

  return <>
    <button className="ask-model" disabled={disabled} onClick={() => {
      setDraft(prompt)
      clearKey()
      dialog.current?.showModal()
    }}><Sparkles />Ask a model</button>
    <dialog className="provider" aria-labelledby="provider-title" ref={dialog}
      onClose={() => { clearKey(); setDraft('') }}>
      <div className="row">
        <h2 id="provider-title">Ask a model</h2>
        <button aria-label="Close provider" onClick={() => dialog.current?.close()}><X /></button>
      </div>
      <fieldset disabled={disabled}>
        {fields}
        <label>Prompt to send
          <textarea maxLength={500} rows={3} value={draft} placeholder="Try dripping capitals or cut a star into the I…"
            onChange={e => setDraft(e.target.value)} />
        </label>
        <div className="outgoing">
          <strong>{cloud ? 'Cloud request' : 'Local request'}</strong>
          <p>The endpoint receives your prompt, model name, editing instructions and these settings.
            {cloud ? ' Your saved key authenticates this request. The provider may retain data or charge for usage.'
              : ' Choose a trusted loopback service. It may forward data.'}</p>
          <code>{JSON.stringify({ preset: doc?.preset, design })}</code>
          {!!doc?.decorations?.length && <details>
            <summary>Also sends {doc.decorations.length} decoration {doc.decorations.length === 1 ? 'layer' : 'layers'}</summary>
            <code>{JSON.stringify(doc.decorations)}</code>
          </details>}
          <p>Models can reshape A–Z and a–z. Locked drawings stay fixed. Decorated fonts export as TTF, OTF or WOFF2.</p>
          <p>Typecraft may retry once. Regular chat stays offline.</p>
        </div>
        {outcome && <p role="status">{outcome === 'error' ? error || 'Request failed.' : outcome}</p>}
        <button className="primary" disabled={!ready || !draft.trim() || hasKeyInput}
          onClick={send}>{disabled ? 'Working…' : cloud ? 'Send to cloud and apply' : 'Send locally and apply'}</button>
      </fieldset>
    </dialog>
  </>
}
