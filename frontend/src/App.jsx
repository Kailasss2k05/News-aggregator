import { useState } from 'react'
import CategoryTabs from './components/CategoryTabs'
import Feed from './components/Feed'
import './App.css'

export default function App() {
  const [category, setCategory] = useState('tech')

  function changeCategory(key) {
    setCategory(key)
    window.scrollTo({ top: 0 })
  }

  return (
    <div className="app">
      <header className="app-header">
        <h1>News Aggregator</h1>
        <p>Top stories from NewsAPI and GNews, in one calm feed.</p>
      </header>

      <CategoryTabs active={category} onChange={changeCategory} />

      <main className="content">
        {/* key={category} remounts Feed on tab change, resetting its pages */}
        <Feed key={category} category={category} />
      </main>
    </div>
  )
}
