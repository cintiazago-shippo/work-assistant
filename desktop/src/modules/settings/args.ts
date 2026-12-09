/** Command-line arguments typed on one line: spaces separate them, quotes keep them together
 * (`--header "X-Team: core"`), a backslash escapes the next character. */
export function splitArgs(line: string): string[] {
  const args: string[] = []
  let current = ''
  let quote: '"' | "'" | null = null
  let started = false
  for (let i = 0; i < line.length; i++) {
    const c = line[i] ?? ''
    if (c === '\\' && quote !== "'" && i + 1 < line.length) {
      current += line[++i] ?? ''
      started = true
    } else if (quote) {
      if (c === quote) quote = null
      else current += c
    } else if (c === '"' || c === "'") {
      quote = c
      started = true
    } else if (/\s/.test(c)) {
      if (started) args.push(current)
      current = ''
      started = false
    } else {
      current += c
      started = true
    }
  }
  if (started) args.push(current)
  return args
}

/** The inverse of `splitArgs`, for showing saved arguments in the form. */
export function joinArgs(args: readonly string[]): string {
  return args
    .map((a) => (a === '' || /[\s"'\\]/.test(a) ? `"${a.replace(/(["\\])/g, '\\$1')}"` : a))
    .join(' ')
}
