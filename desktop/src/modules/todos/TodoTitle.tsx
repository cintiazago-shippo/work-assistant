import type { ReactNode } from 'react'

import type { Todo } from './api'

/** The title with its links (Jira keys, PRs, URLs) clickable; they open in the browser. */
export function TodoTitle({ todo }: { todo: Pick<Todo, 'title' | 'links'> }) {
  const parts: ReactNode[] = []
  let rest = todo.title
  let index = 0
  while (rest) {
    const next = todo.links
      .filter((link) => link.url)
      .map((link) => ({ link, at: rest.indexOf(link.key) }))
      .filter(({ at }) => at >= 0)
      .sort((a, b) => a.at - b.at)[0]
    if (!next) {
      parts.push(rest)
      break
    }
    if (next.at > 0) parts.push(rest.slice(0, next.at))
    parts.push(
      <a
        key={index++}
        href={next.link.url ?? undefined}
        target="_blank"
        rel="noreferrer"
        onClick={(e) => e.stopPropagation()}
        className="font-medium text-indigo-600 hover:underline dark:text-indigo-400"
      >
        {next.link.key}
      </a>,
    )
    rest = rest.slice(next.at + next.link.key.length)
  }
  return <>{parts}</>
}
