import { formats, type Validation } from './exports'
import { desktop, encode } from './desktop'
import { useEffect, useRef, useState } from 'react'
import { Client, WorkerError, type Input, type Result } from './transport'

declare const __STUDIO_PROOF__: string

type Command = Omit<Input, 'id' | 'expectedRevision'>
export type Snapshot = Omit<Result, 'font' | 'project'> & {
  face: FontFace
  bytes: Uint8Array<ArrayBuffer>
}
export type Turn = { text: string; revision: number; summary: string }

export async function download(name: string, bytes: Uint8Array<ArrayBuffer>) {
  if (desktop) return desktop.invoke<boolean>('save_file', { name, data: encode(bytes) })
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([bytes], { type: 'application/octet-stream' }))
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 30000)
  return true
}

export function decode(data: string) {
  return Uint8Array.from(atob(data), c => c.charCodeAt(0))
}

export async function readProject(file: File) {
  if (file.size > 2 * 1024 * 1024) throw new Error('Projects must be 2 MiB or smaller.')
  return encode(new Uint8Array(await file.arrayBuffer()))
}

export function useSession() {
  const client = useRef<Client | null>(null)
  const active = useRef<string | null>(null)
  const current = useRef<Snapshot | null>(null)
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [busy, setBusy] = useState('Starting engine')
  const [canCancel, setCanCancel] = useState(false)
  const [error, setError] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [original, setOriginal] = useState<string | null>(null)
  const [generatedDirty, setGeneratedDirty] = useState(false)
  const [presetDirty, setDirty] = useState(false)

  const [pendingDesign, setPendingDesign] = useState(false)
  const dirty = presetDirty || generatedDirty || pendingDesign

  // One mutation at a time. Never switch the displayed revision until its
  // complete, validated bytes are available to the browser.
  async function run(command: Command, onExport?: (report: Validation) => void,
                     onStudio?: (result: Result) => Promise<void>) {
    const worker = client.current
    if (!worker || active.current) return false
    const before = current.current
    const expectedRevision = before?.revision ?? 0
    const id = crypto.randomUUID()
    active.current = id
    const valid = () => active.current === id && client.current === worker
    setError('')
    setCanCancel(!['credential', 'save'].includes(command.method))
    setBusy(command.method === 'credential' ? 'Accessing keychain'
      : command.method === 'save' ? 'Saving project' : 'Preparing font')
    try {
      const result = await worker.request({ ...command, id, expectedRevision }, stage => {
        if (valid()) setBusy(stage.replaceAll('_', ' '))
      })
      if (!valid()) return false
      if (command.method === 'credential') return true
      if (command.method === 'studio') {
        if (!onStudio || !result.studio || result.revision !== expectedRevision) {
          throw new Error('Unexpected design response.')
        }
        setCanCancel(false)
        await onStudio(result)
        return true
      }
      const { font, project, ...state } = result
      const name = state.document.family
      if (command.method === 'save') {
        if (!project) throw new Error('The worker returned no project.')
        if (!await download(name + '.typecraft', decode(project))) return false
        setDirty(false)
        return true
      }
      if (!font) throw new Error('Missing compiled font.')
      const bytes = decode(font)
      if (command.method === 'export' && before) {
        if (state.revision !== expectedRevision) throw new Error('The preview changed. Export again.')
        const format = command.format ?? 'ttf'
        if (state.format !== format || state.validation?.format !== format) {
          throw new Error('The validated font did not match the selected format.')
        }
        setCanCancel(false)
        if (!await download(name + formats[format].suffix, bytes)) return false
        if (valid()) onExport?.(state.validation)
        return true
      }
      if (state.revision < expectedRevision && command.method !== 'open') return false
      const face = await new FontFace('Proof-' + id, bytes).load()
      if (!valid()) return false
      document.fonts.add(face)
      const next = { ...state, bytes, face }
      current.current = next
      setSnapshot(next)
      if (before) document.fonts.delete(before.face)
      if (command.method === 'open') {
        setTurns([])
        setDirty(false)
      } else if (before && state.revision !== expectedRevision) {
        setDirty(true)
      }
      if (command.prompt) {
        const summary = state.revision === expectedRevision
          ? 'The design already matches.'
          : [name, state.document.preset, ...new Set(state.document.decorations?.map(d => d.effect))].join(' · ')
        setTurns(old => [...old, { text: command.prompt!, revision: state.revision, summary }])
      }
      return true
    } catch (e) {
      if (valid() && command.method === 'open' && command.project && e instanceof WorkerError &&
          e.code === 'GENERATED_PROJECT') {
        setOriginal(command.project)
      } else if (valid()) setError(e instanceof Error ? e.message : String(e))
      return false
    } finally {
      if (valid()) {
        active.current = null
        setBusy('')
      }
    }
  }

  useEffect(() => {
    try {
      const worker = client.current = new Client()
      void run({ method: 'export', format: 'ttf' }).then(async ready => {
        if (!worker.smoke || !desktop) return
        // In --smoke-test mode exercise the packaged WebView, IPC, native
        // compiler and real FontFace loader without opening file dialogs.
        let success = false
        try {
          if (!ready || !await run({ method: 'prompt', prompt: 'Make it 10% wider' })) return
          const saved = await worker.request({
            method: 'save', id: crypto.randomUUID(), expectedRevision: 1,
          })
          if (!saved.project || !await run({ method: 'reset' })) return
          if (!await run({ method: 'open', project: saved.project })) return
          const proof = current.current
          if (!proof || proof.face.status !== 'loaded' || proof.document.design.width !== 1.1) return
          const check = await worker.request({
            method: 'export', id: crypto.randomUUID(), expectedRevision: 1, format: 'ttf',
          })
          if (check.font !== encode(proof.bytes)) return
          const restored = await worker.request({
            method: 'studio', action: 'open', id: crypto.randomUUID(),
            expectedRevision: 1, project: __STUDIO_PROOF__,
          })
          if (!restored.project || !restored.font || restored.studio?.letters !== 'HO') return
          const face = await new FontFace('GeneratedSmoke', decode(restored.font)).load()
          const exported = await worker.request({
            method: 'studio', action: 'export', complete: false, id: crypto.randomUUID(),
            expectedRevision: 1, project: restored.project,
          })
          if (face.status !== 'loaded' || restored.font !== exported.font) return
          // Exercise the actual editor and its FontFace loader in the packaged WebView.
          setOriginal(restored.project)
          for (let attempt = 0; attempt < 300; attempt++) {
            await new Promise(resolve => setTimeout(resolve, 100))
            const sample = document.querySelector<HTMLInputElement>('.original-sheet input[aria-label="Sample text"]')
            if (sample?.value === 'HO' && document.querySelectorAll('.original-canvas .grid button').length === 2) {
              success = true
              break
            }
          }
        } finally {
          await desktop.invoke('finish_smoke', { success })
        }
      })
    } catch (e) {
      setError(String(e))
      setBusy('')
    }
    return () => {
      active.current = null
      client.current?.close()
      client.current = null
      if (current.current) document.fonts.delete(current.current.face)
    }
  }, [])

  useEffect(() => {
    if (desktop) {
      void desktop.invoke('mark_dirty', { dirty })
      return
    }
    if (!dirty) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = true }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  function cancel() {
    if (!active.current || !current.current) return
    void client.current?.request({
      id: crypto.randomUUID(), targetId: active.current, method: 'cancel',
      expectedRevision: current.current.revision,
    }).catch(e => setError(e.message))
  }

  return { setPendingDesign, original, setOriginal, generatedDirty, setGeneratedDirty, snapshot, busy, error, setError, turns, dirty, run, canCancel, cancel }
}
