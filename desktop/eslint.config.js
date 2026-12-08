// @ts-check
import js from '@eslint/js'
import boundaries from 'eslint-plugin-boundaries'
import reactHooks from 'eslint-plugin-react-hooks'
import globals from 'globals'
import tseslint from 'typescript-eslint'

export default tseslint.config(
  { ignores: ['out/**', 'dist/**', 'release/**', 'node_modules/**'] },
  js.configs.recommended,
  ...tseslint.configs.strict,
  {
    files: ['electron/**/*.ts', '*.config.ts', 'scripts/**/*.mjs'],
    languageOptions: { globals: globals.node },
  },
  {
    files: ['src/**/*.{ts,tsx}'],
    languageOptions: { globals: globals.browser },
    plugins: { 'react-hooks': reactHooks },
    rules: { ...reactHooks.configs.recommended.rules },
  },
  // Architecture (specs/01-architecture.md §5): feature modules only use src/shared and
  // themselves; the main process never imports renderer code.
  {
    files: ['src/**/*.{ts,tsx}', 'electron/**/*.ts'],
    plugins: { boundaries },
    settings: {
      'import/resolver': { typescript: true, node: true },
      'boundaries/include': ['src/**/*', 'electron/**/*'],
      // Tests may reach across boundaries; production code may not (and may not import
      // test helpers: src/test is its own element).
      'boundaries/ignore': ['**/*.test.ts', '**/*.test.tsx'],
      'boundaries/elements': [
        { type: 'app', pattern: 'src/app/**', partialMatch: false },
        { type: 'shared', pattern: 'src/shared/**', partialMatch: false },
        { type: 'test-support', pattern: 'src/test/**', partialMatch: false },
        { type: 'module', pattern: 'src/modules/*', capture: ['moduleName'] },
        { type: 'bridge', pattern: 'electron/shared/**', partialMatch: false },
        { type: 'main', pattern: 'electron/main/**', partialMatch: false },
        { type: 'preload', pattern: 'electron/preload/**', partialMatch: false },
      ],
    },
    rules: {
      'boundaries/dependencies': [
        'error',
        {
          default: 'disallow',
          message:
            '{{ from.element.types.[0] }} must not import {{ to.element.types.[0] }} (see specs/01-architecture.md §5)',
          policies: [
            {
              from: { element: { type: 'app' } },
              allow: [{ to: { element: { types: ['app', 'shared', 'module', 'bridge'] } } }],
            },
            {
              from: { element: { type: 'shared' } },
              allow: [{ to: { element: { types: ['shared', 'bridge'] } } }],
            },
            {
              from: { element: { type: 'module' } },
              allow: [
                { to: { element: { type: 'shared' } } },
                // A module may import its own files, never another module's.
                {
                  to: {
                    element: {
                      type: 'module',
                      captured: { moduleName: '{{ from.element.captured.moduleName }}' },
                    },
                  },
                },
              ],
            },
            {
              from: { element: { type: 'test-support' } },
              allow: [
                {
                  to: {
                    element: { types: ['app', 'shared', 'module', 'bridge', 'test-support'] },
                  },
                },
              ],
            },
            {
              from: { element: { type: 'bridge' } },
              allow: [{ to: { element: { type: 'bridge' } } }],
            },
            {
              from: { element: { type: 'main' } },
              allow: [{ to: { element: { types: ['main', 'bridge'] } } }],
            },
            {
              from: { element: { type: 'preload' } },
              allow: [{ to: { element: { type: 'bridge' } } }],
            },
          ],
        },
      ],
    },
  },
)
