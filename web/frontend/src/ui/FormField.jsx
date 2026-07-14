/**
 * FormField — обёртка label + children с отступами дизайн-системы.
 * UzSelect  — готовый селект уровня защищённости (Приказ ФСТЭК №21).
 */

export function FormField({ label, htmlFor, children }) {
  return (
    <div className="form-group">
      {label && (
        <label className="form-label" htmlFor={htmlFor}>
          {label}
        </label>
      )}
      {children}
    </div>
  )
}

const UZ_OPTIONS = [
  { value: '',      label: 'Не указан' },
  { value: 'УЗ-1',  label: 'УЗ-1 — высокий' },
  { value: 'УЗ-2',  label: 'УЗ-2' },
  { value: 'УЗ-3',  label: 'УЗ-3' },
  { value: 'УЗ-4',  label: 'УЗ-4 — базовый' },
]

export function UzSelect({ value, onChange }) {
  return (
    <FormField
      label="Уровень защищённости (Приказ ФСТЭК №21)"
      htmlFor="uz-select"
    >
      <select
        id="uz-select"
        className="form-select"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {UZ_OPTIONS.map((opt) => (
          <option key={opt.value} value={opt.value}>
            {opt.label}
          </option>
        ))}
      </select>
    </FormField>
  )
}
