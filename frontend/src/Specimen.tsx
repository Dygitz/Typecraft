import { useLayoutEffect, useRef, useState, type CSSProperties } from 'react'
import type { Snapshot } from './session'

const groups = {
  Uppercase: 'ABCDEFGHIJKLMNOPQRSTUVWXYZ',
  Lowercase: 'abcdefghijklmnopqrstuvwxyz',
  Numbers: '0123456789',
  Symbols: '!?.,:;@#$%&*+-=()[]/€£',
}
type Filter = keyof typeof groups | 'All'
const filters = ['All', ...Object.keys(groups)] as Filter[]

export function track(value: number, min: number, max: number) {
  return { '--fill': ((value - min) * 100 / (max - min)) + '%' } as CSSProperties
}

export function Specimen({ snapshot, selected, select }: {
  snapshot: Snapshot | null; selected: string; select: (glyph: string) => void
}) {
  const [manualSize, setSize] = useState<number>()
  const [fit, setFit] = useState(176)
  const word = useRef<HTMLDivElement>(null)
  const baseline = useRef<HTMLSpanElement>(null)
  const [baseY, setBaseY] = useState(0)
  const size = manualSize ?? fit
  const [filter, setFilter] = useState<Filter>('All')
  const [sample, setSample] = useState<string | null>(null)
  const name = snapshot?.document.family ?? 'Orbit'
  const layers = snapshot?.document.decorations
  const family = layers?.some(layer => layer.target === 'uppercase') ? name.toUpperCase() : name
  const font = snapshot?.face.family ?? 'sans-serif'
  const letters = filter === 'All' ? Object.values(groups).join('') : groups[filter]
  const [guides, setGuides] = useState([.7, .5, 0, -.2])

  useLayoutEffect(() => {
    const line = word.current!
    const measure = () => setBaseY(baseline.current!.offsetTop)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(line)
    return () => observer.disconnect()
  }, [size, font])

  useLayoutEffect(() => {
    const ctx = document.createElement('canvas').getContext('2d')
    if (!ctx) return
    ctx.font = '1000px ' + font
    setGuides([ctx.measureText('H').actualBoundingBoxAscent / 1000,
      ctx.measureText('x').actualBoundingBoxAscent / 1000, 0,
      -ctx.measureText('p').actualBoundingBoxDescent / 1000])
    const advance = ctx.measureText(sample ?? family).width / 1000
    const observer = new ResizeObserver(([entry]) => {
      setFit(Math.min(176, Math.max(32, Math.floor((entry.contentRect.width - 12) / advance))))
    })
    observer.observe(word.current!)
    return () => observer.disconnect()
  }, [font, family, sample])

  return <main style={{ '--proof': font } as CSSProperties} aria-label="Font preview">
    <section className="proof">
      <div className="row">
        <h2>Specimen</h2>
        <label className="size">{size}px
          <input type="range" aria-label="Preview size" value={size} min="32" max="256"
            style={track(size, 32, 256)} onChange={e => setSize(+e.target.value)} />
        </label>
      </div>
      <div className="display" style={{ fontSize: size }}>
        {guides.map((pos, i) => <div className="guide" key={i} style={{ top: baseY - pos * size }}>
          <span>{['cap', 'xht', 'base', 'dsc'][i]} {Math.round(pos * 1000)}</span>
        </div>)}
        <div className="word" ref={word}>
          <span ref={baseline} style={{ display: 'inline-block' }} />
          <span role="textbox" aria-label="Display text" contentEditable spellCheck={false}
            suppressContentEditableWarning onKeyDown={e => { if (e.key === 'Enter') e.preventDefault() }}
            onPaste={e => { e.preventDefault(); document.execCommand('insertText', false, e.clipboardData.getData('text/plain').replace(/\s+/g, ' ')) }}
            onBlur={e => {
              const text = e.currentTarget.innerText.trim()
              setSample(text || null)
              e.currentTarget.textContent = text || family
            }}>{sample ?? family}</span>
        </div>
      </div>
      <textarea rows={2} className="sentence" aria-label="Sample sentence" spellCheck={false}
        defaultValue="The quick brown fox jumps over the lazy dog." />
    </section>
    <section className="glyphs">
      <div className="row">
        <h2>Glyphs</h2>
        <div className="filters">{filters.map(group =>
          <button key={group} aria-pressed={filter === group}
            onClick={() => setFilter(group)}>{group}</button>)}</div>
      </div>
      <div className="grid">{[...letters].map(letter =>
        <button key={letter} aria-label={'Select ' + letter} aria-pressed={letter === selected}
          onClick={() => select(letter)}>{letter}
          <small>U+{letter.charCodeAt(0).toString(16).toUpperCase().padStart(4, '0')}</small>
        </button>)}</div>
    </section>
  </main>
}
