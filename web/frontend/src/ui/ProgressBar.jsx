/**
 * ProgressBar — горизонтальный прогресс-бар.
 * value: число от 0 до 100.
 */
export function ProgressBar({ value = 0 }) {
  const pct = Math.min(100, Math.max(0, value))
  return (
    <div className="analysis-progress">
      <div className="analysis-progress-fill" style={{ width: `${pct}%` }} />
    </div>
  )
}
