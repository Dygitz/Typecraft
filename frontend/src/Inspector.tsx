import { GlyphEditor } from './GlyphEditor'
import type { Snapshot, useSession } from './session'
import { useState } from 'react'
import { RotateCcw } from 'lucide-react'
import { track } from './Specimen'
import type { FontDocument } from './transport'

// Effective defaults of the pinned Punchcutter presets. Explicit edits win.
const presets: Record<string, FontDocument['design']> = {
  geometric: { a: 'single' }, grotesque: { contrast: .06 }, humanist: { contrast: .16 },
  rounded: { a: 'single', spacing: 1.04, soften: .32 }, slab: { contrast: .04, spacing: .9 },
  technical: { width: .98 }, condensed: { width: .72, spacing: 1.2 },
  contrast: { contrast: .55, soften: .04 },
}
const controls = [
  ['stem', 'Stroke', 40, 130, 1, 84],
  ['width', 'Width', .7, 1.3, .01, 1],
  ['spacing', 'Spacing', .7, 1.4, .01, 1],
  ['soften', 'Softness', 0, .32, .01, .07],
  ['contrast', 'Contrast', 0, .55, .01, 0],
  ['slant', 'Slant', 0, 15, .5, 0],
] as const

function Slider({ control, current, send }: {
  control: typeof controls[number]; current: number; send: (text: string) => void
}) {
  const [key, label, min, max, step] = control
  const [draft, setDraft] = useState<number>()
  const value = draft ?? current
  function commit(next: number) {
    setDraft(undefined)
    if (next !== current) send('Set ' + key + ' to ' + next)
  }

  return <label className="parameter">{label}
    <span>
      <input type="range" aria-label={label} min={min} max={max} step={step}
        value={value} style={track(value, min, max)}
        onChange={e => setDraft(+e.target.value)}
        onPointerUp={e => commit(+e.currentTarget.value)}
        onPointerCancel={() => setDraft(undefined)}
        onKeyUp={e => { if (draft !== undefined) commit(+e.currentTarget.value) }}
        onBlur={() => { if (draft !== undefined) commit(draft) }} />
      <output>{key === 'slant' ? value + '°' : ['width', 'spacing'].includes(key)
        ? Math.round(value * 100) + '%' : +value.toFixed(2)}</output>
    </span>
  </label>
}

export function Inspector({ snapshot, run, doc, send, reset, disabled, selected }: {
  snapshot: Snapshot | null
  run: ReturnType<typeof useSession>['run']
  doc?: FontDocument; send: (text: string) => void; reset: () => void; disabled: boolean; selected: string
}) {
  const preset = doc?.preset ?? 'geometric'
  const design = { ...presets[preset], ...doc?.design }
  return <aside className="inspector" aria-label="Design panel">
    <div className="row"><h2>Design</h2>
      <button className="reset" disabled={disabled} onClick={reset}><RotateCcw />Reset</button>
    </div>
    <fieldset disabled={disabled}>
      <label>Preset
        <select value={preset} onChange={e => send('Use ' + e.target.value)}>
          {Object.keys(presets).map(name =>
            <option key={name} value={name}>{name[0].toUpperCase() + name.slice(1)}</option>)}
        </select>
      </label>
      {!!doc?.decorations?.length && <div className="decorations">
        <div className="row"><strong>Decorations</strong>
          <button onClick={() => send('Clear decorations')}>Clear all</button>
        </div>
        {doc.decorations.map(({ effect, target, size }, index) =>
          <div className="layer" key={index}>
            <b>{effect}</b><span>{target}</span>{size && <span>{size} units</span>}
          </div>)}
        {!!Object.keys(doc.locks ?? {}).length && <p>Locked letters keep their drawings.</p>}
        <p>Static export only</p>
      </div>}
      {controls.map(control => <Slider key={control[0]} control={control}
        current={Number(design[control[0]] ?? control[5])} send={send} />)}
      <div className="variant">a (lowercase)
        <div className="choices">{['single', 'double'].map(type =>
          <button key={type} aria-pressed={(design.a ?? 'double') === type}
            onClick={() => send('Make the lowercase a ' + type + '-storey')}>
            <b>{type === 'single' ? 'ɑ' : 'a'}</b>{type === 'single' ? 'Single' : 'Double'}-storey
          </button>)}</div>
      </div>
      {/^[A-Za-z]$/.test(selected) && <div className="variant">
        Selected letter · {selected}
        {snapshot && <GlyphEditor key={selected + ':' + snapshot.revision} glyph={selected}
          glyphs={snapshot.glyphs} disabled={disabled} run={run} />}
        <button className="suggest" onClick={() => send('Tilt the ' + selected + ' by 5 degrees')}>Tilt {selected} by 5°</button>
        <button className="suggest" onClick={() => send('Add 10 units after ' + selected)}>Add 10 units after {selected}</button>
      </div>}
    </fieldset>
  </aside>
}
