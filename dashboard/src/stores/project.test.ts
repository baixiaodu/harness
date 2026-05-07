import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useProjectStore } from './project'
import * as client from '@/api/client'
import type { ProjectState } from '@/api/client'

describe('useProjectStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  function createMockState(overrides?: Partial<ProjectState>): ProjectState {
    return {
      project: 'test-project',
      status: 'running',
      current_story: {},
      pending_stories: ['US-1'],
      completed_stories: [],
      failure_history: [],
      stories: [
        { id: 'US-1', title: 'Story 1', passes: false, skipped: false, duration_seconds: 0, attempts: 1, phase: 1 },
        { id: 'US-2', title: 'Story 2', passes: true, skipped: false, duration_seconds: 120, attempts: 1, phase: 1 },
        { id: 'US-3', title: 'Story 3', passes: false, skipped: true, duration_seconds: 0, attempts: 2, phase: 1 },
      ],
      phase: {},
      overseer: {},
      progress: '',
      diagnostics: [],
      logs: [],
      run_mode: 'single',
      paused: false,
      ...overrides,
    }
  }

  it('loads projects', async () => {
    const mockProjects = [{ name: 'proj1', status: 'running', phase: 1, total_phases: 3, total_stories: 5, completed_stories: 2, pending_stories: 3, last_updated: '', run_mode: 'single' }]
    vi.spyOn(client, 'listProjects').mockResolvedValue(mockProjects)

    const store = useProjectStore()
    await store.loadProjects()

    expect(store.projects).toEqual(mockProjects)
  })

  it('loads project state', async () => {
    const mockState = createMockState()
    vi.spyOn(client, 'getProjectState').mockResolvedValue(mockState)

    const store = useProjectStore()
    await store.loadProject('test-project')

    expect(store.currentState).toEqual(mockState)
    expect(store.currentName).toBe('test-project')
    expect(store.loading).toBe(false)
  })

  it('computes completedCount', async () => {
    const mockState = createMockState()
    vi.spyOn(client, 'getProjectState').mockResolvedValue(mockState)

    const store = useProjectStore()
    await store.loadProject('test-project')

    expect(store.completedCount).toBe(1)
  })

  it('computes pendingCount', async () => {
    const mockState = createMockState()
    vi.spyOn(client, 'getProjectState').mockResolvedValue(mockState)

    const store = useProjectStore()
    await store.loadProject('test-project')

    expect(store.pendingCount).toBe(1)
  })

  it('computes skippedCount', async () => {
    const mockState = createMockState()
    vi.spyOn(client, 'getProjectState').mockResolvedValue(mockState)

    const store = useProjectStore()
    await store.loadProject('test-project')

    expect(store.skippedCount).toBe(1)
  })

  it('handles empty state', () => {
    const store = useProjectStore()
    expect(store.completedCount).toBe(0)
    expect(store.pendingCount).toBe(0)
    expect(store.skippedCount).toBe(0)
  })

  it('starts realtime with debounced refresh on state_changed', async () => {
    const mockState = createMockState()
    const getProjectStateSpy = vi.spyOn(client, 'getProjectState').mockResolvedValue(mockState)
    const mockClose = vi.fn()
    vi.spyOn(client, 'connectEvents').mockReturnValue(mockClose)

    const store = useProjectStore()
    store.startRealtime('test-project')

    // Simulate SSE state_changed event
    const eventHandler = vi.mocked(client.connectEvents).mock.calls[0][1]
    eventHandler({ type: 'state_changed', status: 'running', iteration: 5 })

    // Should not immediately refresh
    expect(getProjectStateSpy).not.toHaveBeenCalled()

    // After 3s debounce, should refresh
    vi.advanceTimersByTime(3000)
    await Promise.resolve()

    expect(getProjectStateSpy).toHaveBeenCalledWith('test-project')
  })

  it('debounces multiple state_changed events', async () => {
    const mockState = createMockState()
    const getProjectStateSpy = vi.spyOn(client, 'getProjectState').mockResolvedValue(mockState)
    vi.spyOn(client, 'connectEvents').mockReturnValue(vi.fn())

    const store = useProjectStore()
    store.startRealtime('test-project')

    const eventHandler = vi.mocked(client.connectEvents).mock.calls[0][1]

    // Fire multiple events rapidly
    eventHandler({ type: 'state_changed', status: 'running', iteration: 1 })
    vi.advanceTimersByTime(1000)
    eventHandler({ type: 'state_changed', status: 'running', iteration: 2 })
    vi.advanceTimersByTime(1000)
    eventHandler({ type: 'state_changed', status: 'running', iteration: 3 })
    vi.advanceTimersByTime(1000)

    // Still not called because timer keeps resetting
    expect(getProjectStateSpy).not.toHaveBeenCalled()

    // After full 3s from last event
    vi.advanceTimersByTime(3000)
    await Promise.resolve()

    // Should only call once
    expect(getProjectStateSpy).toHaveBeenCalledTimes(1)
  })

  it('stops realtime and clears timer', () => {
    const mockClose = vi.fn()
    vi.spyOn(client, 'connectEvents').mockReturnValue(mockClose)

    const store = useProjectStore()
    store.startRealtime('test-project')

    store.stopRealtime()
    expect(mockClose).toHaveBeenCalled()
  })

  it('replaces previous realtime connection on second start', () => {
    const firstClose = vi.fn()
    const secondClose = vi.fn()
    const connectSpy = vi.spyOn(client, 'connectEvents')
      .mockReturnValueOnce(firstClose)
      .mockReturnValueOnce(secondClose)

    const store = useProjectStore()
    store.startRealtime('test-project')
    expect(connectSpy).toHaveBeenCalledTimes(1)

    store.startRealtime('test-project')
    expect(firstClose).toHaveBeenCalled() // first connection closed before second
    expect(connectSpy).toHaveBeenCalledTimes(2)
  })
})
