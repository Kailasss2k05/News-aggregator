// R2: sticky horizontal tab bar. The topic keys match the backend categories;
// 'foryou', 'saved' and 'history' are the user's own views.
import { TOPICS } from '../utils'

export default function CategoryTabs({ active, onChange, savedCount, children }) {
  const tab = (key, label) => (
    <button
      key={key}
      className={`tab ${active === key ? 'tab-active' : ''}`}
      aria-pressed={active === key}
      onClick={() => onChange(key)}
    >
      {label}
    </button>
  )

  return (
    <nav className="tabs" aria-label="Categories">
      {tab('foryou', '✦ For You')}
      {TOPICS.map((t) => tab(t.key, t.label))}
      <span className="tab-divider" />
      {tab('saved', savedCount ? `Saved (${savedCount})` : 'Saved')}
      {tab('history', 'History')}
      {children /* e.g. the 60-second brief button */}
    </nav>
  )
}
