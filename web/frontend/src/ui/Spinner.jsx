/**
 * Spinner — анимированный индикатор загрузки (CSS-класс analysis-spinner).
 */
export function Spinner({ className = '' }) {
  return (
    <div
      className={['analysis-spinner', className].filter(Boolean).join(' ')}
      aria-hidden="true"
    />
  )
}
