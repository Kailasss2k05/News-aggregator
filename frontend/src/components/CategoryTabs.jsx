// R2: sticky horizontal tab bar. The `key` values match the backend categories.
const CATEGORIES = [
  { key: 'tech', label: 'Tech' },
  { key: 'finance', label: 'Finance' },
  { key: 'global', label: 'Global' },
  { key: 'sports', label: 'Sports' },
]

export default function CategoryTabs({ active, onChange }) {
  return (
    <nav className="tabs" aria-label="Categories">
      {CATEGORIES.map((c) => (
        <button
          key={c.key}
          className={`tab ${active === c.key ? 'tab-active' : ''}`}
          aria-pressed={active === c.key}
          onClick={() => onChange(c.key)}
        >
          {c.label}
        </button>
      ))}
    </nav>
  )
}
