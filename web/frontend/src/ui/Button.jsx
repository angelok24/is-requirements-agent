/**
 * Button — обёртка над <button> с вариантами из дизайн-системы.
 * variant: 'primary' | 'ghost' | 'soft'
 * Все нативные атрибуты <button> пробрасываются через ...props.
 */
export function Button({ variant = 'primary', className = '', children, ...props }) {
  const cls = ['btn', `btn-${variant}`, className].filter(Boolean).join(' ')
  return (
    <button className={cls} {...props}>
      {children}
    </button>
  )
}
