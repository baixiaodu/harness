import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { connectEvents } from './client'

describe('connectEvents', () => {
  let mockEventSource: any

  beforeEach(() => {
    mockEventSource = {
      close: vi.fn(),
      onmessage: null as ((e: MessageEvent) => void) | null,
    }
    const MockES = vi.fn(function () {
      return mockEventSource
    }) as any
    MockES.prototype = (globalThis as any).EventSource?.prototype || {}
    ;(global as any).EventSource = MockES
    ;(globalThis as any).EventSource = MockES
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('creates EventSource with correct URL', () => {
    connectEvents('test-project', vi.fn())
    expect(EventSource).toHaveBeenCalledWith('/api/projects/test-project/events')
  })

  it('calls onMessage when message received', () => {
    const onMessage = vi.fn()
    connectEvents('test-project', onMessage)

    mockEventSource.onmessage({ data: JSON.stringify({ type: 'log', content: 'test' }) })
    expect(onMessage).toHaveBeenCalledWith({ type: 'log', content: 'test' })
  })

  it('returns close function', () => {
    const close = connectEvents('test-project', vi.fn())
    close()
    expect(mockEventSource.close).toHaveBeenCalled()
  })

  it('handles invalid JSON gracefully', () => {
    const onMessage = vi.fn()
    connectEvents('test-project', onMessage)

    mockEventSource.onmessage({ data: 'not json' })
    expect(onMessage).toHaveBeenCalledWith('not json')
  })

  it('handles state_changed events', () => {
    const onMessage = vi.fn()
    connectEvents('test-project', onMessage)

    const payload = { type: 'state_changed', status: 'running', iteration: 5, current_story_id: 'US-1' }
    mockEventSource.onmessage({ data: JSON.stringify(payload) })
    expect(onMessage).toHaveBeenCalledWith(payload)
  })
})
