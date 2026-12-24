import { useEffect, useRef, useState } from 'react'
import { askAssistant } from '../api'

const SUGGESTIONS = [
  'Show me sports news',
  'Find news about AI',
  'Summarize my bookmarks',
  'What did I read today?',
]

const GREETING = {
  role: 'bot',
  text: "Hi! I'm your News Assistant. Try one of these, or type your own:",
  suggestions: true,
}

// R8: floating chatbot. Commands are understood by intent rules on the backend.
// onSwitchTab changes the feed category; onOpen opens an article in reading mode;
// onSearch shows every result for a query in the main feed.
export default function NewsAssistant({ onSwitchTab, onOpen, onSearch }) {
  const [open, setOpen] = useState(false)
  const [messages, setMessages] = useState([GREETING])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const bottomRef = useRef(null)

  // Keep the newest message in view.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, busy, open])

  async function send(text) {
    const message = text.trim()
    if (!message || busy) return
    setMessages((prev) => [...prev, { role: 'user', text: message }])
    setInput('')
    setBusy(true)
    try {
      const res = await askAssistant(message)
      const searchQuery = res.action?.type === 'search' && res.articles?.length ? res.action.value : null
      setMessages((prev) => [...prev, { role: 'bot', text: res.reply, articles: res.articles, searchQuery }])
      if (res.action?.type === 'switch_tab') onSwitchTab(res.action.value)
    } catch (e) {
      setMessages((prev) => [...prev, { role: 'bot', text: e.message, error: true }])
    } finally {
      setBusy(false)
    }
  }

  if (!open) {
    return (
      <button className="assistant-fab" onClick={() => setOpen(true)} aria-label="Open News Assistant">
        💬
      </button>
    )
  }

  return (
    <section className="assistant-panel" aria-label="News Assistant">
      <header className="assistant-header">
        <strong>News Assistant</strong>
        <button className="assistant-close" onClick={() => setOpen(false)} aria-label="Close">
          ×
        </button>
      </header>

      <div className="assistant-messages">
        {messages.map((m, i) => (
          <div key={i} className={`chat-msg chat-${m.role} ${m.error ? 'chat-error' : ''}`}>
            <p>{m.text}</p>

            {m.suggestions && (
              <div className="chips">
                {SUGGESTIONS.map((s) => (
                  <button key={s} className="chip" onClick={() => send(s)} disabled={busy}>
                    {s}
                  </button>
                ))}
              </div>
            )}

            {m.articles?.length > 0 && (
              <ul className="chat-articles">
                {m.articles.map((a) => (
                  <li key={a.id}>
                    <button onClick={() => onOpen(a)}>
                      {a.title}
                      <span>{a.source}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}

            {m.searchQuery && (
              <button className="chip" onClick={() => onSearch(m.searchQuery)}>
                See all results in the feed →
              </button>
            )}
          </div>
        ))}
        {busy && (
          <div className="chat-msg chat-bot">
            <span className="spinner spinner-small" /> Thinking…
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <form
        className="chat-input"
        onSubmit={(e) => {
          e.preventDefault()
          send(input)
        }}
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask me something…"
          maxLength={500}
          autoFocus
        />
        <button className="btn btn-small" disabled={busy || !input.trim()}>
          Send
        </button>
      </form>
    </section>
  )
}
