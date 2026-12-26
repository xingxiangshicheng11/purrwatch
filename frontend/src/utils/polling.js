export function createPoller({ task, intervalMs, immediate = true, onError = null }) {
  let timer = null
  let active = false
  let inFlight = false
  let controller = null

  async function execute({ manual = false } = {}) {
    if (!manual && !active) return
    if (inFlight) return
    inFlight = true
    const current = new AbortController()
    controller = current
    try {
      await task({ signal: current.signal, manual })
    } catch (error) {
      if (error?.name !== 'AbortError') onError?.(error)
    } finally {
      if (controller === current) controller = null
      inFlight = false
    }
  }

  function schedule() {
    if (!active) return
    if (timer) clearTimeout(timer)
    timer = setTimeout(async () => {
      timer = null
      await execute()
      schedule()
    }, intervalMs)
  }

  function start() {
    if (active) return
    active = true
    if (immediate) {
      execute().finally(schedule)
    } else {
      schedule()
    }
  }

  function stop() {
    active = false
    if (timer) {
      clearTimeout(timer)
      timer = null
    }
    if (controller) {
      controller.abort()
      controller = null
    }
  }

  async function refresh() {
    await execute({ manual: true })
    if (active) schedule()
  }

  return {
    start,
    stop,
    refresh,
    isRunning: () => active,
    isInFlight: () => inFlight
  }
}
