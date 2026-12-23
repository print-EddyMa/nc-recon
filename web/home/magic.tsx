// Marquee, AnimatedBeam and BorderBeam from Magic UI (magicui.design, MIT),
// rewritten for this page's plain CSS. None of them waits for scrolling.
import { motion, useReducedMotion } from 'motion/react'
import { useEffect, useId, useState, type ReactNode, type RefObject } from 'react'

export function Marquee({ children, seconds, label }: { children: ReactNode; seconds: number; label: string }) {
  return (
    <div className="marquee" style={{ '--drift': `${seconds}s` } as React.CSSProperties} role="group" aria-label={label}>
      <div className="marquee-row">{children}</div>
      <div className="marquee-row" aria-hidden="true" inert>{children}</div>
    </div>
  )
}

export function BorderBeam({ seconds = 9 }: { seconds?: number }) {
  return <span className="border-beam" style={{ '--beam': `${seconds}s` } as React.CSSProperties} aria-hidden="true" />
}

type R = RefObject<HTMLElement | null>
export function AnimatedBeam({ box, from, to, delay = 0, duration = 4, down }: { box: R; from: R; to: R; delay?: number; duration?: number; down?: boolean }) {
  const id = useId()
  const calm = useReducedMotion()
  const [g, setG] = useState({ d: '', w: 0, h: 0 })
  useEffect(() => {
    const el = box.current
    if (!el) return
    const lay = () => {
      if (!from.current || !to.current) return
      const b = el.getBoundingClientRect()
      const p = from.current.getBoundingClientRect()
      const q = to.current.getBoundingClientRect()
      const x0 = (down ? p.left + p.width / 2 : p.right) - b.left
      const y0 = (down ? p.bottom : p.top + p.height / 2) - b.top
      const x1 = (down ? q.left + q.width / 2 : q.left) - b.left
      const y1 = (down ? q.top : q.top + q.height / 2) - b.top
      const d = down
        ? `M${x0},${y0} C${x0},${(y0 + y1) / 2} ${x1},${(y0 + y1) / 2} ${x1},${y1}`
        : `M${x0},${y0} C${(x0 + x1) / 2},${y0} ${(x0 + x1) / 2},${y1} ${x1},${y1}`
      setG({ d, w: b.width, h: b.height })
    }
    const ro = new ResizeObserver(lay)
    ro.observe(el)
    lay()
    return () => ro.disconnect()
  }, [box, from, to, down])
  const go = down
    ? { x1: ['0%', '0%'], x2: ['0%', '0%'], y1: ['-20%', '100%'], y2: ['0%', '120%'] }
    : { x1: ['-20%', '100%'], x2: ['0%', '120%'], y1: ['0%', '0%'], y2: ['0%', '0%'] }
  return (
    <svg className="beam" width={g.w} height={g.h} viewBox={`0 0 ${g.w} ${g.h}`} fill="none" aria-hidden="true">
      <path d={g.d} stroke="currentColor" strokeOpacity=".22" strokeWidth="1.5" />
      {!calm && (
        <>
          <path d={g.d} stroke={`url(#${id})`} strokeWidth="2.5" strokeLinecap="round" />
          <defs>
            <motion.linearGradient id={id} gradientUnits="userSpaceOnUse" initial={{ x1: '0%', x2: '0%', y1: '0%', y2: '0%' }} animate={go} transition={{ delay, duration, repeat: Infinity, ease: [0.4, 0, 0.3, 1], repeatDelay: 0.4 }}>
              <stop stopColor="#FF5A1F" stopOpacity="0" />
              <stop offset=".45" stopColor="#FF5A1F" />
              <stop offset=".7" stopColor="#F2B450" />
              <stop offset="1" stopColor="#F2B450" stopOpacity="0" />
            </motion.linearGradient>
          </defs>
        </>
      )}
    </svg>
  )
}
