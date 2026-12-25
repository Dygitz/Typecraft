import type { Format, Validation } from './exports'
import { desktop } from './desktop'
import type { Drawing, Glyphs } from './GlyphEditor'
import type { ProviderConfig } from './Provider'

export interface FontDocument {
  family: string
  preset: string
  design: Record<string, number | string>
  decorations?: { op: 'decorate'; target: string; effect: string; size?: number; path?: string }[]
  locks?: Record<string, unknown>
  overrides: { glyph: string; op: 'slant' | 'advance'; value: number }[]
}

export type StudioAction = 'new' | 'open' | 'edit' | 'expand' | 'undo' | 'redo' | 'lock' | 'unlock' | 'export'
export interface Original {
  family: string
  brief: { concept: string; metrics: Record<string, number>; strokes: string; counters: string
    terminals: string; motifs: string[]; constraints: string[] }
  letters: string
  locks: string
  references: string
  glyphs: Record<string, { advance: number; path: string }>
  revision: number
  history: { revision: number; label: string }[]
  canUndo: boolean
  canRedo: boolean
  missing: string
  issues: { code: string; glyphs: string; message: string; severity: 'error' | 'warning' }[]
}
export interface Input {
  id: string
  method: 'studio' | 'drawing' | 'model' | 'credential' | 'state' | 'prompt' | 'undo' | 'redo' | 'export' | 'cancel' | 'shutdown' | 'save' | 'open' | 'reset' | 'restore'
  expectedRevision: number
  action?: StudioAction
  family?: string
  sample?: string
  batches?: number
  letters?: string
  complete?: boolean
  revision?: number
  includeChat?: boolean
  provider?: ProviderConfig
  secret?: string
  glyph?: string
  drawing?: Drawing | null
  prompt?: string
  format?: Format
  targetId?: string
  project?: string
}

export interface Result {
  id: string
  projectId: string
  type: 'result'
  revision: number
  studio?: Original
  document: FontDocument
  history: { revision: number; label: string }[]
  canUndo: boolean
  canRedo: boolean
  glyphs?: Glyphs
  font?: string
  format?: Format
  validation?: Validation
  project?: string
}

type Progress = (stage: string) => void
interface Pending {
  resolve: (result: Result) => void
  reject: (error: Error) => void
  onProgress?: Progress
}

export class WorkerError extends Error {
  constructor(readonly code: string, message: string) { super(message) }
}

export class Client {
  private socket?: WebSocket
  private started?: Promise<boolean>
  private stopped = false
  smoke = false
  private pending = new Map<string, Pending>()

  constructor() {
    if (desktop) {
      const events = new desktop.Channel()
      events.onmessage = frame => {
        if (!frame) this.rejectAll('Engine disconnected. Reload to reconnect.')
        else this.receive(frame)
      }
      this.started = desktop.invoke<boolean>('start_worker', { events })
      return
    }
    const token = document.querySelector<HTMLMetaElement>('meta[name="typecraft-session"]')?.content
    if (!token) throw new Error('Start Typecraft with the local dev server.')
    this.socket = new WebSocket(`ws://${location.host}/__typecraft`, token)
    this.socket.onclose = event => this.rejectAll(event.reason || 'Engine disconnected. Reload to reconnect.')
    this.socket.onmessage = event => this.receive(event.data)
  }

  private receive(frame: string) {
    const reply = JSON.parse(frame)
    const job = this.pending.get(reply.id)
    if (!job || reply.projectId !== 'studio') return
    if (reply.type === 'progress') {
      job.onProgress?.(reply.stage)
      return
    }
    this.pending.delete(reply.id)
    if (reply.type === 'result') job.resolve(reply)
    else job.reject(new WorkerError(reply.code, reply.message || 'The worker could not complete this request.'))
  }

  request(input: Input, onProgress?: Progress): Promise<Result> {
    return new Promise((resolve, reject) => {
      if (this.stopped || (this.socket && this.socket.readyState >= WebSocket.CLOSING)) throw new Error('Engine disconnected. Reload to reconnect.')
      if (this.pending.has(input.id)) throw new Error('This request is already running.')
      const frame = JSON.stringify({ ...input, projectId: 'studio' })
      if (new TextEncoder().encode(frame).length >= 8 * 1024 * 1024) {
        throw new Error('Project exceeds the 8 MiB transport limit.')
      }
      this.pending.set(input.id, { resolve, reject, onProgress })
      const socket = this.socket
      if (socket) {
        const send = () => socket.send(frame)
        if (socket.readyState === WebSocket.OPEN) send()
        else socket.addEventListener('open', send, { once: true })
      } else {
        void this.started!.then(smoke => {
          this.smoke = smoke
          if (!this.stopped) return desktop!.invoke('send_frame', { frame })
        }).catch(reason => this.rejectAll(String(reason)))
      }
    })
  }

  private rejectAll(reason: string) {
    this.stopped = true
    for (const job of this.pending.values()) job.reject(new Error(reason))
    this.pending.clear()
  }

  close() {
    this.rejectAll('Session closed.')
    this.socket?.close()
  }
}
