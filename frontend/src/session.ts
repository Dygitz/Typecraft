import { useEffect, useRef, useState } from 'react'
import { Client, type Input, type Result } from './transport'

type Command = Omit<Input, 'id' | 'expectedRevision'>
export type Snapshot = Omit<Result, 'font' | 'project'> & {
  face: FontFace
  bytes: Uint8Array<ArrayBuffer>
}
export type Turn = { text: string; revision: number; summary: string }

export function download(name: string, bytes: Uint8Array<ArrayBuffer>) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([bytes], { type: 'application/octet-stream' }))
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 30000)
}

function decode(data: string) {
  return Uint8Array.from(atob(data), c => c.charCodeAt(0))
}

export async function readProject(file: File) {
  if (file.size > 2 * 1024 * 1024) throw new Error('Projects must be 2 MiB or smaller.')
  const bytes = new Uint8Array(await file.arrayBuffer())
  let binary = ''
  for (let i = 0; i < bytes.length; i += 8192) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 8192))
  }
  return btoa(binary)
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
  const [dirty, setDirty] = useState(false)

  // One mutation at a time. Never switch the displayed revision until its
  // complete, validated bytes are available to the browser.
  async function run(command: Command) {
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
      const { font, project, ...state } = result
      const name = state.document.family
      if (command.method === 'save') {
        if (!project) throw new Error('The worker returned no project.')
        download(name + '.typecraft', decode(project))
        setDirty(false)
        return true
      }
      if (!font) throw new Error('Missing compiled font.')
      const bytes = decode(font)
      if (command.method === 'export' && before) {
        if (state.revision !== expectedRevision) throw new Error('The preview changed. Export again.')
        download(name + '.' + command.format, bytes)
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
          : name + ' · ' + state.document.preset
        setTurns(old => [...old, { text: command.prompt!, revision: state.revision, summary }])
      }
      return true
    } catch (e) {
      if (valid()) setError(e instanceof Error ? e.message : 'The request failed.')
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
      client.current = new Client()
      void run({ method: 'export', format: 'ttf' })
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

  return { snapshot, busy, error, setError, turns, dirty, run, canCancel, cancel }
}
