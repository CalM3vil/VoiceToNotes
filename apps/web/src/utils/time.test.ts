import { describe, expect, it } from 'vitest'

import { formatTimestamp } from './time'

describe('formatTimestamp', () => {
  it('formats seconds as an Obsidian-friendly timestamp', () => {
    expect(formatTimestamp(3723.9)).toBe('01:02:03')
  })

  it('clamps negative values', () => {
    expect(formatTimestamp(-5)).toBe('00:00:00')
  })
})
