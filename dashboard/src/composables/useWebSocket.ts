/**
 * Vue composable for WebSocket connections to the platform server.
 */
import { ref, onUnmounted } from 'vue'

interface WebSocketOptions {
  url: string
  token: string
  onMessage?: (event: any) => void
  reconnectInterval?: number
}

export function useWebSocket(options: WebSocketOptions) {
  const { url, token, onMessage, reconnectInterval = 5000 } = options

  const connected = ref(false)
  const error = ref<string | null>(null)
  let ws: WebSocket | null = null
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null

  function connect() {
    const wsUrl = `${url}?token=${encodeURIComponent(token)}`
    ws = new WebSocket(wsUrl)

    ws.onopen = () => {
      connected.value = true
      error.value = null
    }

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        if (data.type === 'pong') return
        onMessage?.(data)
      } catch {
        // ignore non-JSON messages
      }
    }

    ws.onclose = () => {
      connected.value = false
      scheduleReconnect()
    }

    ws.onerror = () => {
      error.value = 'WebSocket connection error'
    }
  }

  function disconnect() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
    ws?.close()
    ws = null
    connected.value = false
  }

  function scheduleReconnect() {
    if (reconnectTimer) return
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null
      connect()
    }, reconnectInterval)
  }

  function send(data: Record<string, unknown>) {
    if (ws?.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(data))
    }
  }

  function ping() {
    send({ type: 'ping' })
  }

  // Auto-connect
  connect()

  // Auto-disconnect on unmount
  onUnmounted(() => {
    disconnect()
  })

  return { connected, error, send, ping, disconnect }
}
