import { describe, it, expect } from 'vitest'
import { mount } from '@vue/test-utils'
import StatusBadge from './StatusBadge.vue'

describe('StatusBadge', () => {
  it('renders running status', () => {
    const wrapper = mount(StatusBadge, { props: { status: 'running' } })
    expect(wrapper.text()).toContain('Running')
  })

  it('renders complete status', () => {
    const wrapper = mount(StatusBadge, { props: { status: 'complete' } })
    expect(wrapper.text()).toContain('Complete')
  })

  it('renders stopped_all_skipped status', () => {
    const wrapper = mount(StatusBadge, { props: { status: 'stopped_all_skipped' } })
    expect(wrapper.text()).toContain('All Skipped')
  })

  it('renders paused status', () => {
    const wrapper = mount(StatusBadge, { props: { status: 'paused' } })
    expect(wrapper.text()).toContain('Paused')
  })

  it('renders unknown status fallback', () => {
    const wrapper = mount(StatusBadge, { props: { status: 'custom_status' } })
    expect(wrapper.text()).toContain('custom_status')
  })

  it('renders crashed status', () => {
    const wrapper = mount(StatusBadge, { props: { status: 'crashed' } })
    expect(wrapper.text()).toContain('Crashed')
  })

  it('renders needs_review status', () => {
    const wrapper = mount(StatusBadge, { props: { status: 'needs_review' } })
    expect(wrapper.text()).toContain('Needs Review')
  })
})
