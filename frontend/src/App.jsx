import React, { useState, useRef, useEffect, useCallback } from 'react'
import './App.css'

const FRAME_INTERVAL_MS = 2000
const CANVAS_MAX_WIDTH = 1280
const JPEG_QUALITY = 0.80
const AUDIO_WAIT_MS = 15000 // wait for ElevenLabs (or server) audio; only then fall back to browser TTS

function getLiveWsUrl() {
  const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
  return `${proto}://${window.location.host}/api/stream/ws/live`
}

function getMediaCapabilities() {
  const hasScreen = !!(navigator.mediaDevices?.getDisplayMedia)
  const hasCamera = !!(navigator.mediaDevices?.getUserMedia)
  return { hasScreen, hasCamera }
}

export default function App() {
  const [status, setStatus] = useState('idle')
  const [error, setError] = useState(null)
  const [narration, setNarration] = useState('')
  const [narrationStreaming, setNarrationStreaming] = useState('')
  const [narrationHistory, setNarrationHistory] = useState([])
  const [soundscapePrompt, setSoundscapePrompt] = useState('')
  const [soundscapeCues, setSoundscapeCues] = useState([])
  const [contextCardImage, setContextCardImage] = useState(null)
  const [contextCardSpec, setContextCardSpec] = useState('')
  const [ttsEnabled, setTtsEnabled] = useState(true)
  const [soundscapeEnabled, setSoundscapeEnabled] = useState(true)
  const [soundscapeVol, setSoundscapeVol] = useState(0.6)
  const [frameCount, setFrameCount] = useState(0)
  const [theme, setTheme] = useState('')
  const { hasScreen, hasCamera } = getMediaCapabilities()
  const streamingBufRef = useRef('')

  const videoRef = useRef(null)
  const canvasRef = useRef(null)
  const wsRef = useRef(null)
  const streamRef = useRef(null)
  const intervalRef = useRef(null)
  const frameIndexRef = useRef(0)
  const historyEndRef = useRef(null)
  const audioCtxRef = useRef(null)
  const soundscapeVolRef = useRef(0.6)
  const lyriaCtxRef = useRef(null)
  const lyriaGainRef = useRef(null)
  const lyriaNextStartRef = useRef(0)
  const lyriaActiveRef = useRef(false)

  // ── Narration queue: strict serial playback ────────────────────────────
  // Each entry: { id, text, audioB64: null|string, resolved: bool }
  // The queue waits for server audio (ElevenLabs preferred), then plays it. Falls back to browser TTS only after timeout.
  const narrationQueueRef = useRef([])
  const narrationPlayingRef = useRef(false)

  // Soundscape: Lyria only (no pre-defined sounds). Volume/mute for Lyria gain.
  useEffect(() => {
    soundscapeVolRef.current = soundscapeVol
    if (lyriaGainRef.current) lyriaGainRef.current.gain.value = soundscapeEnabled ? soundscapeVol : 0
  }, [soundscapeVol, soundscapeEnabled])

  // ── Audio helpers ──────────────────────────────────────────────────────

  const ensureAudioCtx = useCallback(() => {
    if (!audioCtxRef.current) {
      audioCtxRef.current = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 24000 })
    }
    if (audioCtxRef.current.state === 'suspended') audioCtxRef.current.resume()
    return audioCtxRef.current
  }, [])

  const playPcmBase64 = useCallback((pcmB64) => {
    return new Promise((resolve) => {
      try {
        const ctx = ensureAudioCtx()
        const raw = atob(pcmB64)
        const bytes = new Uint8Array(raw.length)
        for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i)
        const int16 = new Int16Array(bytes.buffer)
        const float32 = new Float32Array(int16.length)
        for (let i = 0; i < int16.length; i++) float32[i] = int16[i] / 32768

        const buffer = ctx.createBuffer(1, float32.length, 24000)
        buffer.getChannelData(0).set(float32)
        const source = ctx.createBufferSource()
        source.buffer = buffer
        source.connect(ctx.destination)
        const durationSec = buffer.length / 24000
        const timeoutMs = Math.min(60000, Math.max(3000, durationSec * 1000 + 2000))
        const timeoutId = setTimeout(resolve, timeoutMs)
        source.onended = () => {
          clearTimeout(timeoutId)
          resolve()
        }
        source.start()
      } catch (_) {
        resolve()
      }
    })
  }, [ensureAudioCtx])

  // Lyria RealTime soundscape: 48 kHz stereo 16-bit PCM chunks, gapless queue
  const playLyriaSoundscapeChunk = useCallback((audioBase64, sampleRate = 48000, channels = 2) => {
    if (!audioBase64) return
    try {
      let ctx = lyriaCtxRef.current
      if (!ctx) {
        ctx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 48000 })
        lyriaCtxRef.current = ctx
        const gain = ctx.createGain()
        gain.gain.value = soundscapeVolRef.current
        gain.connect(ctx.destination)
        lyriaGainRef.current = gain
      }
      if (ctx.state === 'suspended') ctx.resume()
      if (!lyriaActiveRef.current) {
        lyriaActiveRef.current = true
        lyriaNextStartRef.current = ctx.currentTime
      }
      const raw = atob(audioBase64)
      const bytes = new Uint8Array(raw.length)
      for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i)
      const int16 = new Int16Array(bytes.buffer)
      const numSamples = int16.length / channels
      const left = new Float32Array(numSamples)
      const right = new Float32Array(numSamples)
      for (let i = 0; i < numSamples; i++) {
        left[i] = int16[i * 2] / 32768
        right[i] = int16[i * 2 + 1] / 32768
      }
      const buffer = ctx.createBuffer(2, numSamples, sampleRate)
      buffer.getChannelData(0).set(left)
      buffer.getChannelData(1).set(right)
      const source = ctx.createBufferSource()
      source.buffer = buffer
      source.connect(lyriaGainRef.current)
      const when = lyriaNextStartRef.current
      lyriaNextStartRef.current += buffer.duration
      source.start(when)
    } catch (_) {}
  }, [])

  const playBrowserTts = useCallback((text) => {
    return new Promise((resolve) => {
      const synth = window.speechSynthesis
      if (!synth) { resolve(); return }
      synth.cancel()
      const u = new SpeechSynthesisUtterance(text)
      u.rate = 1.0
      u.onend = resolve
      u.onerror = resolve
      synth.speak(u)
    })
  }, [])

  // ── Narration queue processor ──────────────────────────────────────────
  // Strictly serial: play one narration at a time, wait for it to finish.

  const processNarrationQueue = useCallback(async () => {
    if (narrationPlayingRef.current) return
    const q = narrationQueueRef.current
    if (q.length === 0) return

    narrationPlayingRef.current = true
    try {
      while (q.length > 0) {
        const entry = q[0]

        // Wait for server audio to arrive (with timeout)
        if (!entry.audioB64 && !entry.timedOut) {
          const waitStart = Date.now()
          while (!entry.audioB64 && Date.now() - waitStart < AUDIO_WAIT_MS) {
            await new Promise(r => setTimeout(r, 200))
          }
          if (!entry.audioB64) entry.timedOut = true
        }

        // If queue grew while waiting, drop stale entries (keep max 2 ahead)
        while (q.length > 3) q.shift()
        // Re-check if this entry is still at the front
        if (q[0] !== entry) continue

        // Play audio
        if (ttsEnabled) {
          try {
            if (entry.audioB64) {
              await playPcmBase64(entry.audioB64)
            } else if (entry.text) {
              await playBrowserTts(entry.text)
            }
          } catch (_) {
            // One failed play shouldn't stop the queue
          }
        }

        q.shift()
      }
    } finally {
      narrationPlayingRef.current = false
    }
  }, [ttsEnabled, playPcmBase64, playBrowserTts])

  const enqueueNarration = useCallback((id, text) => {
    const q = narrationQueueRef.current
    q.push({ id, text, audioB64: null, timedOut: false })
    // Keep queue bounded
    while (q.length > 4) q.shift()
    processNarrationQueue()
  }, [processNarrationQueue])

  const attachAudioToNarration = useCallback((narrationId, audioB64) => {
    const q = narrationQueueRef.current
    const entry = q.find(e => e.id === narrationId)
    if (entry) {
      entry.audioB64 = audioB64
    } else {
      // Audio arrived for a narration that's already been played or dropped.
      // Play it immediately if nothing is currently playing.
      if (!narrationPlayingRef.current && ttsEnabled) {
        narrationPlayingRef.current = true
        playPcmBase64(audioB64).then(() => {
          narrationPlayingRef.current = false
          processNarrationQueue()
        })
      }
    }
  }, [ttsEnabled, playPcmBase64, processNarrationQueue])

  // ── Frame capture ──────────────────────────────────────────────────────

  const captureFrame = useCallback(() => {
    const video = videoRef.current
    const canvas = canvasRef.current
    if (!video || !canvas || video.readyState < 2) return null
    const w = video.videoWidth || video.clientWidth || 1280
    const h = video.videoHeight || video.clientHeight || 720
    const scale = w > CANVAS_MAX_WIDTH ? CANVAS_MAX_WIDTH / w : 1
    canvas.width = Math.round(w * scale)
    canvas.height = Math.round(h * scale)
    const ctx = canvas.getContext('2d')
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height)
    const dataUrl = canvas.toDataURL('image/jpeg', JPEG_QUALITY)
    return dataUrl.split(',')[1]
  }, [])

  const sendFrame = useCallback(() => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return
    const b64 = captureFrame()
    if (!b64) return
    const fi = frameIndexRef.current++
    wsRef.current.send(JSON.stringify({
      image_base64: b64,
      frame_index: fi,
      timestamp: fi * (FRAME_INTERVAL_MS / 1000),
    }))
    setFrameCount(fi + 1)
  }, [captureFrame])

  const stopCapture = useCallback(() => {
    clearInterval(intervalRef.current)
    intervalRef.current = null
    if (wsRef.current) {
      try { wsRef.current.send(JSON.stringify({ type: 'stop' })) } catch (_) {}
      wsRef.current.close()
      wsRef.current = null
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(t => t.stop())
      streamRef.current = null
    }
    if (videoRef.current) videoRef.current.srcObject = null
    narrationQueueRef.current = []
    narrationPlayingRef.current = false
    window.speechSynthesis?.cancel()
    setStatus('done')
  }, [])

  const startCapture = useCallback(async (mode) => {
    // mode is 'camera' or 'screen' — chosen by which button was clicked, so Start camera never does screen
    setError(null)
    setNarration('')
    setNarrationHistory([])
    setSoundscapePrompt('')
    setSoundscapeCues([])
    setContextCardImage(null)
    setContextCardSpec('')
    setFrameCount(0)
    setTheme('')
    frameIndexRef.current = 0
    narrationQueueRef.current = []
    narrationPlayingRef.current = false
    window.speechSynthesis?.cancel()

    const useCamera = mode === 'camera'
    let stream
    try {
      if (useCamera) {
        if (!hasCamera) {
          setError('Camera is not available. Open http://localhost:5173 in Chrome or Firefox directly.')
          return
        }
        stream = await navigator.mediaDevices.getUserMedia({
          video: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 15 } },
          audio: false,
        })
      } else {
        if (!hasScreen) {
          setError('Screen capture is not available. Open http://localhost:5173 in Chrome or Firefox directly.')
          return
        }
        stream = await navigator.mediaDevices.getDisplayMedia({
          video: { frameRate: { ideal: 15 }, width: { ideal: 1920 } },
          audio: false,
        })
      }
    } catch (e) {
      const msg = e.message || String(e)
      if (useCamera) {
        setError('Camera denied or unavailable: ' + msg)
      } else {
        if (msg.toLowerCase().includes('not supported') || msg.toLowerCase().includes('not allowed')) {
          setError('Screen capture isn\'t available here. Open http://localhost:5173 in Chrome or Firefox directly.')
        } else {
          setError('Screen capture cancelled or denied: ' + msg)
        }
      }
      return
    }
    streamRef.current = stream
    if (videoRef.current) {
      videoRef.current.srcObject = stream
      videoRef.current.play().catch(() => {})
    }
    stream.getVideoTracks()[0].addEventListener('ended', () => stopCapture())

    setStatus('capturing')

    const ws = new WebSocket(getLiveWsUrl())
    wsRef.current = ws
    ws.onmessage = (ev) => {
      try {
        const p = JSON.parse(ev.data)
        if (p.error) { setError(p.error); return }

        if (p.type === 'narration_token') {
          streamingBufRef.current += p.token
          setNarrationStreaming(streamingBufRef.current)
        }

        if (p.type === 'narration_complete') {
          const nr = p.narration || ''
          const nid = p.narration_id ?? 0
          streamingBufRef.current = ''
          setNarrationStreaming('')
          setNarration(nr)
          if (nr) {
            setNarrationHistory(h => [...h.slice(-29), { text: nr, ts: p.timestamp_sec ?? 0 }])
            enqueueNarration(nid, nr)
          }
          setSoundscapePrompt(p.soundscape_prompt || '')
          setSoundscapeCues(p.soundscape || [])
          if (p.theme) setTheme(p.theme)
          if (p.context_cards?.[0]) setContextCardSpec(p.context_cards[0])
        }

        if (p.type === 'narration_audio') {
          if (p.audio_base64) {
            attachAudioToNarration(p.narration_id ?? 0, p.audio_base64)
          }
        }

        if (p.type === 'soundscape_audio' && soundscapeEnabled) {
          playLyriaSoundscapeChunk(p.audio_base64, p.sample_rate ?? 48000, p.channels ?? 2)
        }

        if (p.type === 'context_card') {
          if (p.image) setContextCardImage(p.image)
          if (p.spec) setContextCardSpec(p.spec)
        }

        if (p.type === 'pipeline') {
          const nr = p.narration || ''
          setNarration(nr)
          if (nr) {
            setNarrationHistory(h => [...h.slice(-29), { text: nr, ts: p.timestamp_sec ?? 0 }])
            enqueueNarration(Date.now(), nr)
          }
          setSoundscapePrompt(p.soundscape_prompt || '')
          setSoundscapeCues(p.soundscape || [])
          if (p.context_card_image) setContextCardImage(p.context_card_image)
          if (p.context_cards?.[0]) setContextCardSpec(p.context_cards[0])
        }
      } catch (_) {}
    }
    ws.onerror = () => setError('WebSocket connection error. Is the backend running on http://localhost:8000? Open this app at http://localhost:5173 so the proxy can connect.')
    ws.onclose = () => {
      lyriaActiveRef.current = false
      lyriaNextStartRef.current = 0
      if (status === 'capturing') setStatus('done')
    }

    setTimeout(() => {
      intervalRef.current = setInterval(sendFrame, FRAME_INTERVAL_MS)
    }, 800)
  }, [hasCamera, hasScreen, sendFrame, enqueueNarration, attachAudioToNarration, stopCapture, status])

  useEffect(() => {
    historyEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [narrationHistory])

  return (
    <div className="app">
      <header className="header">
        <div className="header-left">
          <span className="logo">SoundSight</span>
          <span className="logo-sub">Real-time screen accessibility</span>
        </div>
        <div className="header-controls">
          <label className="tts-toggle">
            <input type="checkbox" checked={ttsEnabled} onChange={e => setTtsEnabled(e.target.checked)} />
            <span>Narration (TTS)</span>
          </label>
          <label className="tts-toggle">
            <input type="checkbox" checked={soundscapeEnabled} onChange={e => setSoundscapeEnabled(e.target.checked)} />
            <span>Soundscape</span>
          </label>
          {soundscapeEnabled && (
            <input
              type="range"
              min="0" max="1" step="0.05"
              value={soundscapeVol}
              onChange={e => setSoundscapeVol(parseFloat(e.target.value))}
              className="vol-slider"
              title={`Soundscape volume: ${Math.round(soundscapeVol * 100)}%`}
            />
          )}
          {status === 'idle' || status === 'done' || status === 'error' ? (
            <>
              <button
                className="btn-primary"
                onClick={() => startCapture('camera')}
                disabled={!hasCamera}
                title={!hasCamera ? 'Camera not available' : 'Use device camera only (no screen recording)'}
              >
                Start camera
              </button>
              <button
                className="btn-primary"
                onClick={() => startCapture('screen')}
                disabled={!hasScreen}
                title={!hasScreen ? 'Screen capture not supported' : 'Share a window or screen'}
              >
                Start screen capture
              </button>
            </>
          ) : (
            <button className="btn-stop" onClick={stopCapture}>Stop</button>
          )}
        </div>
      </header>

      {error && <div className="error-bar">{error}</div>}

      <div className="layout">
        <section className="panel panel-screen">
          <div className="panel-label">Screen</div>
          <div className="screen-preview-wrap">
            <video
              ref={videoRef}
              className="screen-video"
              muted
              playsInline
              autoPlay
            />
            {(status === 'idle' || status === 'done') && (
              <div className="screen-idle-overlay">
                <div className="idle-inner">
                  {!hasScreen && !hasCamera ? (
                    <>
                      <p className="idle-warn">No capture API available</p>
                      <p className="idle-sub">Open <strong>http://localhost:5173</strong> directly in Chrome or Firefox</p>
                    </>
                  ) : (
                    <>
                      <p>Click <strong>Start camera</strong> or <strong>Start screen capture</strong> to begin</p>
                      <p className="idle-sub">Camera uses your device only; screen capture shares a window or display</p>
                    </>
                  )}
                </div>
              </div>
            )}
          </div>
          {status === 'capturing' && (
            <div className="frame-counter">
              {frameCount} frame{frameCount !== 1 ? 's' : ''} analyzed
            </div>
          )}
        </section>

        <section className="panel panel-narration">
          <div className="panel-label">Narration {narrationStreaming && <span className="streaming-dot" />}</div>
          <div className="narration-current">
            {narrationStreaming ? (
              <p className="narration-text streaming">{narrationStreaming}<span className="cursor-blink">|</span></p>
            ) : narration ? (
              <p className="narration-text">{narration}</p>
            ) : (
              <p className="muted">{status === 'capturing' ? 'Analyzing first frame...' : 'No narration yet'}</p>
            )}
          </div>
          <div className="narration-history">
            {narrationHistory.slice(0, -1).map((h, i) => (
              <p key={i} className="history-item">{h.text}</p>
            ))}
            <div ref={historyEndRef} />
          </div>
          <div className="soundscape-section">
            <div className="panel-label-sm">
              Soundscape cues
              {soundscapeEnabled && soundscapeCues.length > 0 && <span className="audio-playing-icon" title="Audio playing">&#9835;</span>}
              {theme && <span className="mood-badge">{theme}</span>}
            </div>
            {soundscapeCues.length > 0 ? (
              <ul className="cue-list">
                {soundscapeCues.map((c, i) => <li key={i}>{c}</li>)}
              </ul>
            ) : (
              <p className="muted">-</p>
            )}
          </div>
        </section>

        <section className="panel panel-cards">
          <div className="panel-label">Context card</div>
          <div className="card-image-wrap">
            {contextCardImage ? (
              <img src={contextCardImage} alt="Context card" className="card-img" />
            ) : (
              <div className="card-placeholder">
                <span className="muted">{status === 'capturing' ? 'Generating...' : 'No card yet'}</span>
              </div>
            )}
          </div>
          {contextCardSpec && (
            <p className="card-spec">{contextCardSpec}</p>
          )}
        </section>
      </div>

      <canvas ref={canvasRef} style={{ display: 'none' }} />
    </div>
  )
}
