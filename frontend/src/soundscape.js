/**
 * SoundscapeEngine — continuous ambient audio + theme-relevant background music
 * from text cues and mood via Web Audio API.
 *
 * Two systems:
 *  1. SFX layers: persistent per-keyword ambient sounds (wind, rustling, etc.)
 *  2. Music layer: a mood-driven drone/pad chord that cross-fades when the mood changes.
 */

// ─── SFX Profiles ───────────────────────────────────────────────────────────

const SOUND_PROFILES = {
  wind:       { type: 'noise', filter: 'lowpass', freq: 400, gain: 0.18 },
  breeze:     { type: 'noise', filter: 'lowpass', freq: 350, gain: 0.14 },
  rain:       { type: 'noise', filter: 'bandpass', freq: 2000, gain: 0.20 },
  thunder:    { type: 'noise', filter: 'lowpass', freq: 100, gain: 0.30 },
  water:      { type: 'noise', filter: 'bandpass', freq: 800, gain: 0.14 },
  river:      { type: 'noise', filter: 'bandpass', freq: 600, gain: 0.14 },
  ocean:      { type: 'noise', filter: 'lowpass', freq: 300, gain: 0.22 },
  waves:      { type: 'noise', filter: 'lowpass', freq: 350, gain: 0.20 },
  birds:      { type: 'chirp', freq: 2200, gain: 0.10 },
  bird:       { type: 'chirp', freq: 2200, gain: 0.10 },
  insects:    { type: 'chirp', freq: 4000, gain: 0.06 },
  crickets:   { type: 'chirp', freq: 3500, gain: 0.07 },
  rustling:   { type: 'noise', filter: 'highpass', freq: 3000, gain: 0.10 },
  leaves:     { type: 'noise', filter: 'highpass', freq: 2500, gain: 0.08 },
  grass:      { type: 'noise', filter: 'bandpass', freq: 2800, gain: 0.09 },
  crowd:      { type: 'noise', filter: 'bandpass', freq: 500, gain: 0.18 },
  murmur:     { type: 'noise', filter: 'bandpass', freq: 400, gain: 0.12 },
  chatter:    { type: 'noise', filter: 'bandpass', freq: 600, gain: 0.14 },
  voices:     { type: 'noise', filter: 'bandpass', freq: 550, gain: 0.14 },
  footsteps:  { type: 'pulse', freq: 2.5, gain: 0.20 },
  steps:      { type: 'pulse', freq: 2.5, gain: 0.18 },
  walking:    { type: 'pulse', freq: 2, gain: 0.15 },
  running:    { type: 'pulse', freq: 5, gain: 0.22 },
  breathing:  { type: 'noise', filter: 'lowpass', freq: 200, gain: 0.10 },
  heartbeat:  { type: 'pulse', freq: 1.2, gain: 0.22 },
  clapping:   { type: 'pulse', freq: 4, gain: 0.18 },
  cheering:   { type: 'noise', filter: 'bandpass', freq: 1000, gain: 0.22 },
  sizzling:   { type: 'noise', filter: 'highpass', freq: 4000, gain: 0.18 },
  sizzle:     { type: 'noise', filter: 'highpass', freq: 4000, gain: 0.18 },
  chopping:   { type: 'pulse', freq: 3, gain: 0.15 },
  knife:      { type: 'pulse', freq: 3.5, gain: 0.12 },
  boiling:    { type: 'noise', filter: 'bandpass', freq: 1500, gain: 0.12 },
  pouring:    { type: 'noise', filter: 'bandpass', freq: 1200, gain: 0.12 },
  bubbling:   { type: 'noise', filter: 'bandpass', freq: 1300, gain: 0.10 },
  engine:     { type: 'tone', freq: 80, gain: 0.14 },
  motor:      { type: 'tone', freq: 90, gain: 0.12 },
  traffic:    { type: 'noise', filter: 'lowpass', freq: 300, gain: 0.18 },
  car:        { type: 'noise', filter: 'lowpass', freq: 250, gain: 0.14 },
  horn:       { type: 'tone', freq: 440, gain: 0.15 },
  siren:      { type: 'siren', freq: 600, gain: 0.14 },
  silence:    { type: 'noise', filter: 'lowpass', freq: 100, gain: 0.02 },
  quiet:      { type: 'noise', filter: 'lowpass', freq: 120, gain: 0.03 },
  ambient:    { type: 'noise', filter: 'lowpass', freq: 200, gain: 0.06 },
  savanna:    { type: 'noise', filter: 'bandpass', freq: 350, gain: 0.08 },
  jungle:     { type: 'noise', filter: 'bandpass', freq: 500, gain: 0.10 },
  forest:     { type: 'noise', filter: 'bandpass', freq: 400, gain: 0.09 },
  tension:    { type: 'tone', freq: 55, gain: 0.12 },
  dramatic:   { type: 'tone', freq: 65, gain: 0.14 },
  suspense:   { type: 'tone', freq: 50, gain: 0.12 },
  calm:       { type: 'noise', filter: 'lowpass', freq: 150, gain: 0.05 },
  peaceful:   { type: 'noise', filter: 'lowpass', freq: 180, gain: 0.05 },
  roar:       { type: 'noise', filter: 'lowpass', freq: 150, gain: 0.28 },
  growl:      { type: 'noise', filter: 'lowpass', freq: 120, gain: 0.20 },
  bark:       { type: 'pulse', freq: 4, gain: 0.15 },
  howl:       { type: 'tone', freq: 300, gain: 0.14 },
  hooves:     { type: 'pulse', freq: 6, gain: 0.18 },
  galloping:  { type: 'pulse', freq: 8, gain: 0.22 },
  splashing:  { type: 'noise', filter: 'bandpass', freq: 1800, gain: 0.18 },
  tearing:    { type: 'noise', filter: 'bandpass', freq: 900, gain: 0.14 },
  crunching:  { type: 'noise', filter: 'highpass', freq: 2000, gain: 0.12 },
  sniffing:   { type: 'noise', filter: 'bandpass', freq: 1500, gain: 0.06 },
}

// ─── Theme → Background Music Mapping ───────────────────────────────────────
// Maps the overall video theme to an appropriate persistent musical backdrop.
// Keyword matching: if the theme string contains the keyword, use that music.

const THEME_MUSIC = {
  wildlife:    { notes: [146.83, 220.00, 293.66, 440.00], wave: 'sine',     gain: 0.035, lfoRate: 0.06 },
  nature:      { notes: [146.83, 220.00, 293.66, 440.00], wave: 'sine',     gain: 0.035, lfoRate: 0.06 },
  documentary: { notes: [130.81, 196.00, 261.63, 392.00], wave: 'sine',     gain: 0.03,  lfoRate: 0.07 },
  ocean:       { notes: [110.00, 164.81, 220.00, 329.63], wave: 'sine',     gain: 0.035, lfoRate: 0.04 },
  science:     { notes: [164.81, 207.65, 261.63, 329.63], wave: 'triangle', gain: 0.03,  lfoRate: 0.1  },
  space:       { notes: [82.41,  130.81, 196.00, 261.63], wave: 'sine',     gain: 0.035, lfoRate: 0.04 },
  cooking:     { notes: [261.63, 329.63, 392.00, 493.88], wave: 'sine',     gain: 0.025, lfoRate: 0.12 },
  sports:      { notes: [164.81, 207.65, 261.63, 329.63], wave: 'sawtooth', gain: 0.03,  lfoRate: 0.25 },
  news:        { notes: [196.00, 246.94, 293.66, 392.00], wave: 'sine',     gain: 0.02,  lfoRate: 0.08 },
  lecture:     { notes: [220.00, 277.18, 329.63, 440.00], wave: 'sine',     gain: 0.02,  lfoRate: 0.06 },
  music:       { notes: [196.00, 246.94, 293.66, 392.00], wave: 'sine',     gain: 0.015, lfoRate: 0.05 },
  travel:      { notes: [196.00, 261.63, 329.63, 440.00], wave: 'sine',     gain: 0.03,  lfoRate: 0.08 },
  war:         { notes: [110.00, 138.59, 164.81, 220.00], wave: 'sawtooth', gain: 0.035, lfoRate: 0.15 },
  horror:      { notes: [92.50,  123.47, 155.56, 185.00], wave: 'triangle', gain: 0.03,  lfoRate: 0.2  },
  comedy:      { notes: [293.66, 369.99, 440.00, 523.25], wave: 'sine',     gain: 0.025, lfoRate: 0.15 },
  animated:    { notes: [261.63, 329.63, 392.00, 523.25], wave: 'sine',     gain: 0.03,  lfoRate: 0.12 },
  meditation:  { notes: [130.81, 196.00, 261.63, 392.00], wave: 'sine',     gain: 0.03,  lfoRate: 0.03 },
  urban:       { notes: [146.83, 174.61, 220.00, 261.63], wave: 'triangle', gain: 0.025, lfoRate: 0.1  },
  adventure:   { notes: [146.83, 196.00, 246.94, 329.63], wave: 'sine',     gain: 0.035, lfoRate: 0.1  },
}
const DEFAULT_THEME_MUSIC = { notes: [130.81, 196.00, 261.63, 392.00], wave: 'sine', gain: 0.03, lfoRate: 0.07 }

function matchThemeMusic(themeStr) {
  const lower = (themeStr || '').toLowerCase()
  for (const [key, music] of Object.entries(THEME_MUSIC)) {
    if (lower.includes(key)) return music
  }
  return DEFAULT_THEME_MUSIC
}

// ─── Helpers ────────────────────────────────────────────────────────────────

function parsePan(cue) {
  const lower = cue.toLowerCase()
  if (lower.includes('left'))   return -0.7
  if (lower.includes('right'))  return 0.7
  return 0
}

function parseGainMod(cue) {
  const lower = cue.toLowerCase()
  if (lower.includes('distant') || lower.includes('faint') || lower.includes('soft')) return 0.4
  if (lower.includes('loud') || lower.includes('rising') || lower.includes('close')) return 1.5
  if (lower.includes('background') || lower.includes('far')) return 0.5
  if (lower.includes('foreground') || lower.includes('near')) return 1.3
  return 1.0
}

function matchKeyword(cue) {
  const lower = cue.toLowerCase()
  for (const keyword of Object.keys(SOUND_PROFILES)) {
    if (lower.includes(keyword)) return keyword
  }
  return 'ambient'
}

function createNoiseBuffer(ctx, duration = 8) {
  const length = ctx.sampleRate * duration
  const buffer = ctx.createBuffer(1, length, ctx.sampleRate)
  const data = buffer.getChannelData(0)
  for (let i = 0; i < length; i++) {
    data[i] = Math.random() * 2 - 1
  }
  return buffer
}

const ONSET = 0.05
const FADE_OUT = 2.5
const MUSIC_CROSSFADE = 3.0  // longer crossfade for mood music transitions

// ─── Engine ─────────────────────────────────────────────────────────────────

export class SoundscapeEngine {
  constructor() {
    this._ctx = null
    this._layers = new Map()
    this._masterGain = null
    this._musicGain = null     // separate gain for music layer
    this._noiseBuffer = null
    this._dying = new Set()
    this._currentTheme = null
    this._musicOscs = []
    this._musicLfos = []
  }

  _ensureCtx() {
    if (!this._ctx) {
      this._ctx = new (window.AudioContext || window.webkitAudioContext)()
      this._masterGain = this._ctx.createGain()
      this._masterGain.gain.value = 0.6
      this._masterGain.connect(this._ctx.destination)
      this._musicGain = this._ctx.createGain()
      this._musicGain.gain.value = 0
      this._musicGain.connect(this._ctx.destination)
      this._noiseBuffer = createNoiseBuffer(this._ctx, 8)
    }
    if (this._ctx.state === 'suspended') this._ctx.resume()
  }

  // ── SFX Layer Management ────────────────────────────────────────────────

  _createLayer(keyword, profile, pan, gainMod, now) {
    const ctx = this._ctx
    const targetGain = profile.gain * gainMod

    const gainNode = ctx.createGain()
    gainNode.gain.setValueAtTime(0, now)
    gainNode.gain.linearRampToValueAtTime(targetGain, now + ONSET)

    const panner = ctx.createStereoPanner()
    panner.pan.setValueAtTime(pan, now)

    let sourceNode
    let filterNode = null

    if (profile.type === 'noise') {
      sourceNode = ctx.createBufferSource()
      sourceNode.buffer = this._noiseBuffer
      sourceNode.loop = true
      filterNode = ctx.createBiquadFilter()
      filterNode.type = profile.filter || 'lowpass'
      filterNode.frequency.value = profile.freq || 400
      filterNode.Q.value = 0.8
      sourceNode.connect(filterNode)
      filterNode.connect(gainNode)
    } else if (profile.type === 'tone') {
      sourceNode = ctx.createOscillator()
      sourceNode.type = 'sine'
      sourceNode.frequency.value = profile.freq || 100
      sourceNode.connect(gainNode)
    } else if (profile.type === 'chirp') {
      sourceNode = ctx.createOscillator()
      sourceNode.type = 'sine'
      sourceNode.frequency.value = profile.freq
      const lfo = ctx.createOscillator()
      lfo.type = 'sine'
      lfo.frequency.value = 2 + Math.random() * 3
      const lfoGain = ctx.createGain()
      lfoGain.gain.value = profile.freq * 0.15
      lfo.connect(lfoGain)
      lfoGain.connect(sourceNode.frequency)
      lfo.start(now)
      sourceNode.connect(gainNode)
      sourceNode._lfo = lfo
    } else if (profile.type === 'pulse') {
      sourceNode = ctx.createBufferSource()
      sourceNode.buffer = this._noiseBuffer
      sourceNode.loop = true
      filterNode = ctx.createBiquadFilter()
      filterNode.type = 'bandpass'
      filterNode.frequency.value = 800
      filterNode.Q.value = 1.5
      sourceNode.connect(filterNode)
      const pulseRate = profile.freq || 2
      const lfo = ctx.createOscillator()
      lfo.type = 'square'
      lfo.frequency.value = pulseRate
      const lfoGain = ctx.createGain()
      lfoGain.gain.value = targetGain * 0.8
      lfo.connect(lfoGain)
      gainNode.gain.setValueAtTime(targetGain * 0.15, now)
      gainNode.gain.linearRampToValueAtTime(targetGain * 0.15, now + ONSET)
      lfoGain.connect(gainNode.gain)
      lfo.start(now)
      filterNode.connect(gainNode)
      sourceNode._lfo = lfo
    } else if (profile.type === 'siren') {
      sourceNode = ctx.createOscillator()
      sourceNode.type = 'sine'
      sourceNode.frequency.value = profile.freq
      const lfo = ctx.createOscillator()
      lfo.type = 'sine'
      lfo.frequency.value = 0.5
      const lfoGain = ctx.createGain()
      lfoGain.gain.value = profile.freq * 0.4
      lfo.connect(lfoGain)
      lfoGain.connect(sourceNode.frequency)
      lfo.start(now)
      sourceNode.connect(gainNode)
      sourceNode._lfo = lfo
    } else {
      return null
    }

    gainNode.connect(panner)
    panner.connect(this._masterGain)
    sourceNode.start(now)

    return { source: sourceNode, gain: gainNode, panner, filter: filterNode, keyword, profile, targetGain }
  }

  _fadeOutAndRemove(layer) {
    if (!this._ctx || this._dying.has(layer.keyword)) return
    this._dying.add(layer.keyword)
    const now = this._ctx.currentTime
    try {
      layer.gain.gain.cancelScheduledValues(now)
      layer.gain.gain.setValueAtTime(layer.gain.gain.value, now)
      layer.gain.gain.linearRampToValueAtTime(0, now + FADE_OUT)
    } catch (_) {}
    setTimeout(() => {
      try { layer.source.stop() } catch (_) {}
      try { layer.source.disconnect() } catch (_) {}
      try { layer.source._lfo?.stop() } catch (_) {}
      try { layer.source._lfo?.disconnect() } catch (_) {}
      try { layer.gain.disconnect() } catch (_) {}
      try { layer.panner.disconnect() } catch (_) {}
      try { layer.filter?.disconnect() } catch (_) {}
      this._dying.delete(layer.keyword)
    }, (FADE_OUT + 0.5) * 1000)
  }

  // ── Background Music (Mood Chords) ─────────────────────────────────────

  _stopMusic(fadeTime) {
    const now = this._ctx?.currentTime ?? 0
    try {
      this._musicGain.gain.cancelScheduledValues(now)
      this._musicGain.gain.setValueAtTime(this._musicGain.gain.value, now)
      this._musicGain.gain.linearRampToValueAtTime(0, now + fadeTime)
    } catch (_) {}

    const oscs = [...this._musicOscs]
    const lfos = [...this._musicLfos]
    this._musicOscs = []
    this._musicLfos = []

    setTimeout(() => {
      for (const o of oscs) { try { o.stop(); o.disconnect() } catch (_) {} }
      for (const l of lfos) { try { l.stop(); l.disconnect() } catch (_) {} }
    }, (fadeTime + 0.5) * 1000)
  }

  _startMusic(themeStr) {
    const chord = matchThemeMusic(themeStr)
    const ctx = this._ctx
    const now = ctx.currentTime

    // Fade in the music gain bus
    this._musicGain.gain.cancelScheduledValues(now)
    this._musicGain.gain.setValueAtTime(this._musicGain.gain.value, now)
    this._musicGain.gain.linearRampToValueAtTime(chord.gain, now + MUSIC_CROSSFADE)

    // Create one oscillator per chord note, with slow LFO for organic movement
    for (const freq of chord.notes) {
      const osc = ctx.createOscillator()
      osc.type = chord.wave
      osc.frequency.value = freq

      // Slow vibrato / tremolo for life
      const lfo = ctx.createOscillator()
      lfo.type = 'sine'
      lfo.frequency.value = chord.lfoRate + (Math.random() * 0.05)
      const lfoGain = ctx.createGain()
      lfoGain.gain.value = freq * 0.008 // subtle pitch wobble
      lfo.connect(lfoGain)
      lfoGain.connect(osc.frequency)
      lfo.start(now)

      // Per-note gain with slight detuning spread
      const noteGain = ctx.createGain()
      noteGain.gain.value = 1.0 / chord.notes.length
      osc.connect(noteGain)

      // Slight stereo spread — pan notes across the field
      const panner = ctx.createStereoPanner()
      const spread = (chord.notes.indexOf(freq) / (chord.notes.length - 1)) * 1.2 - 0.6
      panner.pan.value = spread
      noteGain.connect(panner)
      panner.connect(this._musicGain)

      osc.start(now)
      this._musicOscs.push(osc)
      this._musicLfos.push(lfo)
    }
  }

  setTheme(theme) {
    if (!theme) return
    const themeKey = theme.toLowerCase().trim()
    if (themeKey === this._currentTheme) return
    this._ensureCtx()

    if (this._currentTheme) {
      this._stopMusic(MUSIC_CROSSFADE)
    }
    this._currentTheme = themeKey
    this._startMusic(themeKey)
  }

  // ── Public API ──────────────────────────────────────────────────────────

  play(cues) {
    if (!cues || cues.length === 0) return
    this._ensureCtx()

    const newKeywords = new Map()
    for (const cue of cues) {
      const kw = matchKeyword(cue)
      const profile = SOUND_PROFILES[kw]
      newKeywords.set(kw, {
        profile,
        pan: parsePan(cue),
        gainMod: parseGainMod(cue),
      })
    }

    const now = this._ctx.currentTime

    for (const [kw, layer] of this._layers) {
      if (!newKeywords.has(kw)) {
        this._fadeOutAndRemove(layer)
        this._layers.delete(kw)
      }
    }

    for (const [kw, { profile, pan, gainMod }] of newKeywords) {
      const existing = this._layers.get(kw)
      if (existing) {
        const newGain = profile.gain * gainMod
        try {
          existing.panner.pan.linearRampToValueAtTime(pan, now + 1.0)
          existing.gain.gain.cancelScheduledValues(now)
          existing.gain.gain.setValueAtTime(existing.gain.gain.value, now)
          existing.gain.gain.linearRampToValueAtTime(newGain, now + 1.0)
          existing.targetGain = newGain
        } catch (_) {}
      } else {
        const layer = this._createLayer(kw, profile, pan, gainMod, now)
        if (layer) this._layers.set(kw, layer)
      }
    }
  }

  setVolume(v) {
    this._ensureCtx()
    const val = Math.max(0, Math.min(1, v))
    this._masterGain.gain.value = val
    if (this._currentTheme) {
      const chord = matchThemeMusic(this._currentTheme)
      this._musicGain.gain.value = chord.gain * (val / 0.6)
    }
  }

  stop() {
    for (const [, layer] of this._layers) {
      this._fadeOutAndRemove(layer)
    }
    this._layers.clear()
    if (this._currentTheme) {
      this._stopMusic(FADE_OUT)
      this._currentTheme = null
    }
  }

  destroy() {
    for (const [, layer] of this._layers) {
      try { layer.source.stop() } catch (_) {}
      try { layer.source._lfo?.stop() } catch (_) {}
    }
    this._layers.clear()
    for (const o of this._musicOscs) { try { o.stop() } catch (_) {} }
    for (const l of this._musicLfos) { try { l.stop() } catch (_) {} }
    this._musicOscs = []
    this._musicLfos = []
    this._currentTheme = null
    if (this._ctx) {
      this._ctx.close().catch(() => {})
      this._ctx = null
    }
  }
}
