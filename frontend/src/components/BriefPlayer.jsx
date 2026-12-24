import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { getBrief } from '../api'

// Extra: "60-second brief". The backend writes a radio-style script for the
// current category; the browser reads it aloud with the built-in Web Speech API.
export default function BriefPlayer({ category }) {
  const [state, setState] = useState('idle') // idle | loading | playing | paused
  const [script, setScript] = useState('')
  const [error, setError] = useState(null)

  // Stop speaking when the tab changes (this component remounts) or unmounts.
  // leftRef also stops a brief that is still being prepared at that moment.
  const leftRef = useRef(false)
  useEffect(() => {
    leftRef.current = false
    return () => {
      leftRef.current = true
      window.speechSynthesis?.cancel()
    }
  }, [])

  async function play() {
    if (!window.speechSynthesis) {
      setError('Your browser does not support speech.')
      return
    }
    setState('loading')
    setError(null)
    try {
      const { script } = await getBrief(category)
      if (leftRef.current) return
      setScript(script)
      const utterance = new SpeechSynthesisUtterance(script)
      utterance.rate = 1.05
      utterance.onend = () => setState('idle')
      window.speechSynthesis.cancel()
      window.speechSynthesis.speak(utterance)
      setState('playing')
    } catch (e) {
      setError(e.message)
      setState('idle')
    }
  }

  function togglePause() {
    if (state === 'playing') {
      window.speechSynthesis.pause()
      setState('paused')
    } else {
      window.speechSynthesis.resume()
      setState('playing')
    }
  }

  function stop() {
    window.speechSynthesis.cancel()
    setState('idle')
  }

  const active = state === 'playing' || state === 'paused'

  return (
    <>
      <button className="tab tab-brief" onClick={active ? stop : play} disabled={state === 'loading'}>
        {state === 'loading' ? 'Preparing…' : active ? '■ Stop brief' : '▶ 60-second brief'}
      </button>
      {/* Portal: render the captions straight into <body>. Inside the tab bar, its
          backdrop-filter would make position:fixed relative to the bar, not the window. */}
      {(active || error) &&
        createPortal(
        <div className="brief-captions" role="status">
          {error ? (
            <p className="modal-error">{error}</p>
          ) : (
            <>
              <p>{script}</p>
              <div className="brief-controls">
                <button className="btn btn-small" onClick={togglePause}>
                  {state === 'paused' ? '▶ Resume' : '❚❚ Pause'}
                </button>
                <button className="btn btn-small" onClick={stop}>
                  ■ Stop
                </button>
              </div>
            </>
          )}
        </div>,
        document.body,
      )}
    </>
  )
}
