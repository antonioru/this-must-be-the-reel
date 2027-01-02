import js from '@eslint/js'
import stylistic from '@stylistic/eslint-plugin'
import react from 'eslint-plugin-react'
import reactHooks from 'eslint-plugin-react-hooks'
import { defineConfig } from 'eslint/config'
import tseslint from 'typescript-eslint'

export default defineConfig([
  js.configs.recommended,
  tseslint.configs.recommended,
  react.configs.flat.recommended,
  react.configs.flat['jsx-runtime'],
  reactHooks.configs.flat.recommended,
  {
    settings: {
      react: { version: 'detect' }
    }
  },
  {
    // the worklets run where the browser works on sound: these three are there, and nothing of a page is
    files: ['src/preview/*.js'],
    languageOptions: {
      globals: { AudioWorkletProcessor: 'readonly', registerProcessor: 'readonly', sampleRate: 'readonly' }
    }
  },
  stylistic.configs.customize({
    indent: 2,
    quotes: 'single',
    semi: false,
    jsx: true,
    commaDangle: 'never'
  }),
  // last, so that these win
  {
    rules: {
      'react/prop-types': 'off',
      '@typescript-eslint/no-empty-object-type': 'off',
      // `const { by: _, ...values } = sound` takes one field out: what it leaves behind is meant to be unused
      '@typescript-eslint/no-unused-vars': ['error', { ignoreRestSiblings: true }],
      'no-nested-ternary': 'error',
      'no-duplicate-imports': 'error',
      'func-style': ['error', 'expression', { allowArrowFunctions: true }],
      '@typescript-eslint/consistent-type-imports': ['error', { fixStyle: 'inline-type-imports' }],
      'react/self-closing-comp': ['error', { component: true, html: true }],
      'react/jsx-curly-brace-presence': ['error', { props: 'never', children: 'never' }],
      'react/jsx-tag-spacing': ['error', { beforeSelfClosing: 'always' }],
      '@stylistic/semi': ['error', 'never'],
      '@stylistic/quotes': ['error', 'single'],
      '@stylistic/object-curly-spacing': ['error', 'always'],
      '@stylistic/comma-dangle': ['error', 'never'],
      '@stylistic/max-len': ['error', { code: 140, ignoreComments: true }],
      '@stylistic/jsx-quotes': ['error', 'prefer-double'],
      '@stylistic/no-multi-spaces': ['error', { ignoreEOLComments: false }],
      '@stylistic/no-multiple-empty-lines': ['error', { max: 2, maxEOF: 0 }]
    }
  }
])
