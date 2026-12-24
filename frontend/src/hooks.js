import { useEffect, useState } from 'react'

// ---------- view <-> URL hash ----------
// "#/sports", "#/search?q=ai", "#/saved" ... so the back button and shared links work.
export const DEFAULT_VIEW = { name: 'tech', q: '' }

export function parseHash(hash = window.location.hash) {
  const [path, query = ''] = hash.replace(/^#\/?/, '').split('?')
  const q = new URLSearchParams(query).get('q') || ''
  if (!path) return DEFAULT_VIEW
  return { name: path, q }
}

export function toHash({ name, q }) {
  return name === 'search' ? `#/search?${new URLSearchParams({ q })}` : `#/${name}`
}

export function useHashView(validNames) {
  const read = () => {
    const view = parseHash()
    return validNames.includes(view.name) && (view.name !== 'search' || view.q) ? view : DEFAULT_VIEW
  }
  const [view, setView] = useState(read)

  useEffect(() => {
    const onChange = () => setView(read())
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
    // validNames is a constant list, read() only depends on it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  function navigate(next) {
    const hash = toHash(next)
    if (window.location.hash !== hash) window.location.hash = hash // fires hashchange -> setView
    else setView(next)
  }

  return [view, navigate]
}

// ---------- light / dark theme ----------
export function useTheme() {
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem('theme')
    if (saved === 'light' || saved === 'dark') return saved
    return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  })

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  function toggle() {
    const next = theme === 'dark' ? 'light' : 'dark'
    localStorage.setItem('theme', next)
    setTheme(next)
  }

  return [theme, toggle]
}
