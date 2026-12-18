/**
 * Saving the exported Impact deck (S3.5.6, M3.5-D30): a Save dialog each time, starting in the
 * folder I used last (else Downloads), and Open / Show in folder only for files saved here in
 * this session, so the renderer can never open an arbitrary path.
 */
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import { basename, dirname, extname, join } from 'node:path'

/** At most 50 MB: a deck is a few hundred KB; anything bigger is not ours. */
export const MAX_DECK_BYTES = 50 * 1024 * 1024

/** Control characters and what Windows or macOS refuse in a file name. */
// eslint-disable-next-line no-control-regex -- control characters are what we strip
const UNSAFE = /[\u0000-\u001f<>:"/\\|?*]/g

/** A file name that cannot leave the chosen folder, ending in .pptx. */
export function deckFileName(suggested: unknown): string {
  const raw = typeof suggested === 'string' ? suggested : ''
  const clean = basename(raw.replaceAll('\\', '/')).replace(UNSAFE, '').trim()
  const stem =
    clean
      .replace(/\.pptx$/i, '')
      .replace(/^\.+/, '')
      .trim() || 'Impact'
  return `${stem}.pptx`
}

export interface SaveDialog {
  /** Shows the native Save dialog; the chosen path, or null if cancelled. */
  (defaultPath: string): Promise<string | null>
}

export interface DeckFilesOptions {
  /** Where the last folder is kept between launches (userData/deck-export.json). */
  stateFile: string
  /** The Downloads folder, the first default. */
  downloads: string
  ask: SaveDialog
  /** e2e only: save here without a dialog. */
  fixedFolder?: string
}

export class DeckFiles {
  private readonly saved = new Set<string>()

  constructor(private readonly options: DeckFilesOptions) {}

  /** Asks where to save, writes the file and returns its path; null if I cancel. */
  async save(suggestedName: unknown, bytes: unknown): Promise<string | null> {
    if (
      !(bytes instanceof Uint8Array) ||
      bytes.byteLength === 0 ||
      bytes.byteLength > MAX_DECK_BYTES
    )
      throw new Error('not a deck')
    const name = deckFileName(suggestedName)
    let path: string | null
    if (this.options.fixedFolder) {
      path = join(this.options.fixedFolder, name)
    } else {
      path = await this.options.ask(join(await this.lastFolder(), name))
      if (!path) return null
      if (extname(path).toLowerCase() !== '.pptx') path = `${path}.pptx`
    }
    await mkdir(dirname(path), { recursive: true })
    await writeFile(path, bytes)
    this.saved.add(path)
    await this.remember(dirname(path))
    return path
  }

  /** Only a file saved here this session may be opened or shown. */
  isSaved(path: unknown): path is string {
    return typeof path === 'string' && this.saved.has(path)
  }

  private async lastFolder(): Promise<string> {
    try {
      const state = JSON.parse(await readFile(this.options.stateFile, 'utf8')) as unknown
      const folder = (state as { folder?: unknown }).folder
      if (typeof folder === 'string' && folder) return folder
    } catch {
      // first export, or an unreadable file: start in Downloads
    }
    return this.options.downloads
  }

  private async remember(folder: string): Promise<void> {
    try {
      await mkdir(dirname(this.options.stateFile), { recursive: true })
      await writeFile(this.options.stateFile, JSON.stringify({ folder }))
    } catch {
      // not worth failing the save for
    }
  }
}
