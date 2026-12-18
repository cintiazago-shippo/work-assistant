import { mkdtemp, readFile, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { beforeEach, describe, expect, it, vi } from 'vitest'

import { DeckFiles, deckFileName, MAX_DECK_BYTES } from './deckFiles'

const BYTES = new Uint8Array([80, 75, 3, 4])

describe('deckFileName', () => {
  it('keeps a plain name and adds .pptx once', () => {
    expect(deckFileName('Impact November 2026.pptx')).toBe('Impact November 2026.pptx')
    expect(deckFileName('Impact November 2026')).toBe('Impact November 2026.pptx')
  })

  it('cannot leave the chosen folder', () => {
    expect(deckFileName('../../etc/passwd')).toBe('passwd.pptx')
    expect(deckFileName('..\\..\\x.pptx')).toBe('x.pptx')
    expect(deckFileName('a:b*?.pptx')).toBe('ab.pptx')
    expect(deckFileName('..')).toBe('Impact.pptx')
    expect(deckFileName(42)).toBe('Impact.pptx')
  })
})

describe('DeckFiles', () => {
  let dir: string
  let stateFile: string
  let downloads: string

  beforeEach(async () => {
    dir = await mkdtemp(join(tmpdir(), 'deck-'))
    stateFile = join(dir, 'state', 'deck-export.json')
    downloads = join(dir, 'Downloads')
  })

  it('starts in Downloads, then in the folder I used last (M3.5-D30)', async () => {
    const chosen = join(dir, 'reports', 'Impact November 2026.pptx')
    const ask = vi.fn(async () => chosen)
    const files = new DeckFiles({ stateFile, downloads, ask })

    const path = await files.save('Impact November 2026.pptx', BYTES)

    expect(ask).toHaveBeenCalledWith(join(downloads, 'Impact November 2026.pptx'))
    expect(path).toBe(chosen)
    expect(new Uint8Array(await readFile(chosen))).toEqual(BYTES)

    const again = new DeckFiles({ stateFile, downloads, ask })
    await again.save('Impact December 2026.pptx', BYTES)
    expect(ask).toHaveBeenLastCalledWith(join(dir, 'reports', 'Impact December 2026.pptx'))
  })

  it('adds .pptx when I type a name without it', async () => {
    const files = new DeckFiles({ stateFile, downloads, ask: async () => join(dir, 'mine') })
    expect(await files.save('x', BYTES)).toBe(join(dir, 'mine.pptx'))
  })

  it('writes nothing when I cancel', async () => {
    const files = new DeckFiles({ stateFile, downloads, ask: async () => null })
    expect(await files.save('x.pptx', BYTES)).toBeNull()
    await expect(readFile(stateFile)).rejects.toThrow()
  })

  it('opens or shows only files it saved this session', async () => {
    const files = new DeckFiles({ stateFile, downloads, ask: async () => join(dir, 'a.pptx') })
    expect(files.isSaved(join(dir, 'a.pptx'))).toBe(false)
    await files.save('a.pptx', BYTES)
    expect(files.isSaved(join(dir, 'a.pptx'))).toBe(true)
    expect(files.isSaved('/etc/passwd')).toBe(false)
    expect(files.isSaved(undefined)).toBe(false)
  })

  it('refuses anything that is not deck bytes', async () => {
    const files = new DeckFiles({ stateFile, downloads, ask: async () => join(dir, 'a.pptx') })
    await expect(files.save('a', 'text')).rejects.toThrow('not a deck')
    await expect(files.save('a', new Uint8Array())).rejects.toThrow('not a deck')
    await expect(files.save('a', new Uint8Array(MAX_DECK_BYTES + 1))).rejects.toThrow()
  })

  it('ignores an unreadable last-folder file', async () => {
    const ask = vi.fn(async () => null)
    await writeFile(join(dir, 'bad.json'), '{')
    await new DeckFiles({ stateFile: join(dir, 'bad.json'), downloads, ask }).save('a', BYTES)
    expect(ask).toHaveBeenCalledWith(join(downloads, 'a.pptx'))
  })

  it('saves without a dialog in e2e runs', async () => {
    const ask = vi.fn(async () => null)
    const fixedFolder = join(dir, 'e2e')
    const files = new DeckFiles({ stateFile, downloads, ask, fixedFolder })
    expect(await files.save('Impact x.pptx', BYTES)).toBe(join(fixedFolder, 'Impact x.pptx'))
    expect(ask).not.toHaveBeenCalled()
  })
})
