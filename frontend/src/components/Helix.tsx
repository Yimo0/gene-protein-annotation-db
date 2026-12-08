import { useEffect, useRef } from 'react'

// A projected ball-and-stick schematic, rendered at the device's pixel ratio.
export function Helix() {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const canvas = ref.current
    if (!canvas || typeof ResizeObserver === 'undefined') return
    const context = canvas.getContext('2d')
    if (!context) return
    function draw() {
      if (!canvas || !context) return
      const w = canvas.clientWidth,
        h = canvas.clientHeight
      if (!w || !h) return
      const dpi = Math.min(window.devicePixelRatio || 1, 2)
      canvas.width = w * dpi
      canvas.height = h * dpi
      context.setTransform(dpi, 0, 0, dpi, 0, 0)
      const point = (i: number, side: number) => {
        const t = i / 48
        const angle = t * Math.PI * 4.5 + side * Math.PI + 0.4
        const radius = Math.min(42, h * 0.23)
        return {
          x: 0.07 * w + t * w * 0.87 + 0.28 * radius * Math.sin(angle),
          y: h * (0.72 - 0.44 * t) + radius * Math.sin(angle),
          z: Math.cos(angle),
        }
      }
      type Dot = ReturnType<typeof point>
      const line = (a: Dot, b: Dot, color: string, width: number) => {
        context.strokeStyle = color
        context.lineWidth = width
        context.beginPath()
        context.moveTo(a.x, a.y)
        context.lineTo(b.x, b.y)
        context.stroke()
      }
      const dot = (p: Dot, radius: number, color: string) => {
        context.fillStyle = color
        context.beginPath()
        context.arc(p.x, p.y, radius, 0, Math.PI * 2)
        context.fill()
      }
      for (let i = 0; i <= 48; i++) {
        const a = point(i, 0),
          b = point(i, 1)
        if (i % 2 === 0) {
          const middle = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, z: 0 }
          line(a, middle, '#78daae99', 1.3)
          line(middle, b, '#77afc999', 1.3)
          dot(middle, 1.35, '#a9ddd0')
        }
        for (const side of [0, 1]) {
          const p = point(i, side),
            bright = p.z > 0
          const color = side === 0 ? (bright ? '#9deab6' : '#518e75') : bright ? '#8bd1da' : '#467c8a'
          if (i < 48) line(p, point(i + 1, side), color, bright ? 2.2 : 1.3)
          if (i % 2 === 0) dot(p, bright ? 3.0 : 1.8, color)
        }
      }
    }
    const observer = new ResizeObserver(draw)
    observer.observe(canvas)
    draw()
    return () => observer.disconnect()
  }, [])
  return (
    <div className="helix" aria-hidden="true">
      <canvas ref={ref} />
      <span>5′</span>
      <span>3′</span>
    </div>
  )
}
