import { useRef, useState } from 'react'
import { Lock, PenTool } from 'lucide-react'
import './GlyphEditor.css'

type XY = [number, number]
type Node = { x: number; y: number; smooth: boolean; incoming: XY | null; outgoing: XY | null }
export type Drawing = {
  unicode: string
  master: 'wght=400'
  advance: number
  contours: { role: 'outline' | 'counter'; points: Node[] }[]
}
export type Glyphs = Record<string, {
  current: Drawing; generated?: Drawing; incompatible: boolean; dependents: string[]
}>

type Props = {
  glyph: string
  glyphs?: Glyphs
  disabled: boolean
  run: (request: { method: 'drawing'; glyph: string; drawing: Drawing | null }) => Promise<boolean>
}

// Mirror Fontcel's cubic segment convention, including a missing handle on
// one end of a curve. Consecutive points with neither handle form a line.
function path(drawing: Drawing) {
  return drawing.contours.map(({ points }) => {
    let d = 'M' + points[0].x + ',' + points[0].y
    points.forEach((a, i) => {
      const b = points[(i + 1) % points.length]
      d += a.outgoing || b.incoming
        ? 'C' + (a.outgoing ?? [a.x, a.y]) + ' ' + (b.incoming ?? [b.x, b.y]) + ' '
        : 'L'
      d += b.x + ',' + b.y
    })
    return d + 'Z'
  }).join(' ')
}

function bounds(drawings: Drawing[]) {
  const points = drawings.flatMap(d => d.contours.flatMap(c => c.points))
  const left = Math.min(0, ...points.map(p => p.x)) - 64
  const right = Math.max(...drawings.map(d => d.advance), ...points.map(p => p.x)) + 64
  const bottom = Math.min(-35, ...points.map(p => p.y)) - 64
  const top = Math.max(520, ...points.map(p => p.y)) + 64
  return [left, -top, right - left, top - bottom].join(' ')
}

function move(point: Node, x: number, y: number) {
  for (const handle of [point.incoming, point.outgoing]) {
    if (handle) {
      handle[0] += x - point.x
      handle[1] += y - point.y
    }
  }
  point.x = x
  point.y = y
}

export function GlyphEditor({ glyph, glyphs, disabled, run }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const drag = useRef<{ pointer: number; index: number } | null>(null)
  const [draft, setDraft] = useState<Drawing>()
  const [active, setActive] = useState(0)
  const [failed, setFailed] = useState(false)
  const info = glyphs?.[glyph]
  if (!info) return null

  const { current, generated, incompatible, dependents } = info
  const edited = draft ?? current
  const nodes = edited.contours.flatMap(c => c.points)
  const point = nodes[active]
  const box = bounds(generated ? [current, generated] : [current])
  const others = Object.keys(glyphs!).filter(ch => ch !== glyph && glyphs![ch].incompatible)

  function update(index: number, x: number, y: number) {
    setDraft(previous => {
      // Indices are local to this draft. The parent remounts on every revision.
      const next = structuredClone(previous ?? current)
      move(next.contours.flatMap(c => c.points)[index], x, y)
      return next
    })
  }

  async function submit(drawing: Drawing | null) {
    setFailed(false)
    if (await run({ method: 'drawing', glyph, drawing })) dialog.current?.close()
    else setFailed(true)
  }

  return <div className="drawing-tools">
    <button className="suggest" onClick={() => {
      setFailed(false)
      setDraft(undefined)
      setActive(0)
      dialog.current?.showModal()
    }}><PenTool />Edit outline</button>
    {generated
      ? <p className="drawing-status"><Lock />{incompatible ? 'Locked · Review changed outline' : 'Drawing locked'}</p>
      : <button className="suggest" onClick={() => submit(current)}><Lock />Lock drawing</button>}
    {others.length > 0 && <p className="drawing-status">Changed outlines to review in the grid · {others.join(', ')}</p>}
    <dialog ref={dialog} aria-label={'Edit ' + glyph + ' outline'} className="drawing-window"
      onCancel={event => { if (disabled) event.preventDefault() }}
      onClose={() => { drag.current = null }}>
      <div className="drawing-title">
        <h2>Edit {glyph}</h2>
        <small>{current.unicode} · Regular · {current.master}</small>
      </div>
      <p>Drag a node or use the arrow keys. Hold Shift for ten-unit steps. Saving locks the outline and its advance.</p>
      {incompatible && <p className="drawing-warn">The generated contours changed. Your locked drawing stays in the font until you replace it.</p>}
      <div className="drawing-views">
        <figure>
          <figcaption>{draft ? 'Edited' : generated ? 'Locked' : 'Current'} · {current.advance} units</figcaption>
          <svg viewBox={box} aria-label="Outline canvas" className="drawing-canvas">
            <g transform="scale(1 -1)">
              <line x1={-4096} x2={4096} y1={0} y2={0} className="drawing-baseline" />
              <path d={path(edited)} />
              {nodes.map((p, i) => <circle key={i} r={i === active ? 12 : 9} cx={p.x} cy={p.y}
                className={i === active ? 'chosen' : ''} tabIndex={0} role="button" aria-label={'Node ' + (i + 1)}
                onFocus={() => setActive(i)}
                onPointerDown={event => {
                  if (disabled || !event.isPrimary) return
                  event.currentTarget.focus()
                  event.currentTarget.setPointerCapture(event.pointerId)
                  drag.current = { pointer: event.pointerId, index: i }
                }}
                onLostPointerCapture={() => { drag.current = null }}
                onPointerMove={event => {
                  if (disabled || drag.current?.pointer !== event.pointerId || drag.current.index !== i) return
                  const matrix = event.currentTarget.getScreenCTM()
                  if (!matrix) return
                  const { x, y } = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse())
                  update(i, Math.round(x), Math.round(y))
                }}
                onKeyDown={event => {
                  if (disabled || !event.key.startsWith('Arrow')) return
                  event.preventDefault()
                  const step = event.shiftKey ? 10 : 1
                  update(i, p.x + (event.key === 'ArrowLeft' ? -step : event.key === 'ArrowRight' ? step : 0),
                    p.y + (event.key === 'ArrowDown' ? -step : event.key === 'ArrowUp' ? step : 0))
                }} />)}
            </g>
          </svg>
          <small>Node {active + 1} · X {+point.x.toFixed(2)} · Y {+point.y.toFixed(2)}</small>
        </figure>
        {generated && <figure>
          <figcaption>Generated · {generated.advance} units</figcaption>
          <svg viewBox={box} aria-label="Generated replacement">
            <path d={path(generated)} transform="scale(1 -1)" />
          </svg>
          <small>{generated.contours.length} contours · {generated.contours.flatMap(c => c.points).length} nodes</small>
        </figure>}
      </div>
      {dependents.length > 0 && <p>Updates accented letters · {dependents.join(' ')}</p>}
      {failed && <p role="alert">Could not apply this drawing. The last successful font is unchanged.</p>}
      <div className="drawing-actions">
        <button disabled={disabled} onClick={() => dialog.current?.close()}>{generated ? 'Keep locked drawing' : 'Cancel'}</button>
        {generated && <button disabled={disabled} onClick={() => submit(null)}>Use generated and unlock</button>}
        <button className="primary" disabled={disabled || (!!generated && !draft)} onClick={() => submit(edited)}>
          {disabled ? 'Building…' : 'Save and lock'}
        </button>
      </div>
    </dialog>
  </div>
}
