// @portwright-managed
// @ts-nocheck
export default function (pi) {
  const RUNTIME = '__PORTWRIGHT_BIN__'
  const TURN_THROTTLE_MS = 60000
  const REPAINT_MS = 300000
  const DRIFT_WARNING = 'portwright Client 연결이 어긋났어요: /portwright 또는 portwright sync'

  let paintTimer = null
  let lastTurnPaint = 0
  let driftWarned = false

  async function run(args, timeoutMs) {
    try {
      return await pi.exec(RUNTIME, args, { timeout: timeoutMs })
    } catch {
      return { code: -1, stdout: '', stderr: `실행 실패: ${RUNTIME}` }
    }
  }

  async function collect() {
    try {
      const r = await run(['status', '--json'], 15000)
      if (!r || r.code !== 0 || !r.stdout) return null
      return JSON.parse(r.stdout)
    } catch {
      return null
    }
  }

  async function paint(ctx) {
    const data = await collect()
    if (!data || !data.counts) {
      try { ctx.ui.setStatus('portwright', undefined) } catch {}
      return
    }
    const c = data.counts
    const notes = (c.procedures || 0) + (c.lessons || 0) + (c.private || 0)
    const stale = data.stale_count || 0
    const drift = (data.drift && data.drift.count) || 0
    if (drift > 0 && !driftWarned) {
      driftWarned = true
      try { ctx.ui.notify(DRIFT_WARNING, 'warning') } catch {}
    } else if (drift === 0) {
      driftWarned = false
    }
    try { ctx.ui.setStatus('portwright', statusText(ctx, notes, stale, drift)) } catch {}
  }

  // "🧭 portwright: 노트 134 · 확인 필요 4" — same shape as ponytail's "🐴 ponytail: ⚡ FULL".
  function statusText(ctx, notes, stale, drift) {
    let fg = (_color, text) => text
    try {
      const theme = ctx.ui.theme
      if (theme && typeof theme.fg === 'function') fg = (color, text) => theme.fg(color, text)
    } catch {}
    const parts = [fg('text', `노트 ${notes}`)]
    if (drift) parts.push(fg('warning', '⚠ 연결 어긋남'))
    if (stale) parts.push(fg('warning', `확인 필요 ${stale}`))
    if (!drift && !stale) parts.push(fg('success', '정상'))
    return '🧭 ' + fg('muted', 'portwright: ') + parts.join(fg('muted', ' · '))
  }

  function show(ctx, r, fallback) {
    const text = ((r && (r.stdout || r.stderr)) || '').trim()
    if (!text) {
      try { ctx.ui.notify(fallback, 'error') } catch {}
      return
    }
    try {
      pi.sendMessage({ customType: 'portwright', content: text, display: true, excludeFromContext: true, details: {} }, { triggerTurn: false })
    } catch {
      try { ctx.ui.notify(text, 'info') } catch {}
    }
  }

  pi.on('session_start', (_e, ctx) => {
    void paint(ctx)
    clearInterval(paintTimer)
    paintTimer = setInterval(() => void paint(ctx).catch(() => {}), REPAINT_MS)
    if (typeof paintTimer.unref === 'function') paintTimer.unref()
  })

  pi.on('session_shutdown', () => {
    clearInterval(paintTimer)
    paintTimer = null
  })

  pi.on('turn_end', (_e, ctx) => {
    const now = Date.now()
    if (now - lastTurnPaint >= TURN_THROTTLE_MS) {
      lastTurnPaint = now
      void paint(ctx).catch(() => {})
    }
  })

  pi.registerCommand('portwright', {
    description: 'Portwright 현황 한눈에 보기 (status·open·sync·doctor)',
    handler: async (args, ctx) => {
      const sub = (args || '').trim().split(/\s+/)[0] || 'status'
      if (sub === 'status') {
        show(ctx, await run(['status', '--text'], 20000), 'Portwright 상태를 읽지 못했어요')
      } else if (sub === 'open') {
        const r = await run(['status', '--open'], 30000)
        try { ctx.ui.notify(r && r.code === 0 ? '현황 페이지를 열었어요' : '현황 페이지를 열지 못했어요', r && r.code === 0 ? 'info' : 'error') } catch {}
      } else if (sub === 'sync') {
        const r = await run(['sync'], 120000)
        const tail = ((r && r.stdout) || '').split('\n').slice(-20).join('\n').trim()
        if (r && r.code !== 0) {
          try { ctx.ui.notify(tail || 'portwright sync 실패', 'error') } catch {}
        } else {
          show(ctx, r, 'portwright sync 결과가 없어요')
        }
      } else if (sub === 'doctor') {
        show(ctx, await run(['client', 'doctor'], 20000), 'Portwright doctor 결과가 없어요')
      } else {
        try { ctx.ui.notify('/portwright [status|open|sync|doctor]', 'info') } catch {}
      }
      void paint(ctx)
    },
  })
}
