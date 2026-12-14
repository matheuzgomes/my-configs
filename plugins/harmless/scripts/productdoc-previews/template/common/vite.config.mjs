// Vite config of the product-doc preview build. Every repository value comes from stack.json, which productdoc.sh setup writes beside this file.
import fs from 'node:fs'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath, pathToFileURL } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const stack = JSON.parse(fs.readFileSync(path.join(here, 'stack.json'), 'utf8'))
const repo = stack.repo
const cacheModules = path.join(stack.cache, 'node_modules')
const fromRepo = createRequire(path.join(repo, 'package.json'))
const stub = (file) => path.join(here, 'stubs', file)
const isNext = stack.framework === 'next'

const react = (await import(pathToFileURL(path.join(cacheModules, '@vitejs/plugin-react/dist/index.js')).href)).default
const localAliases = (await import('./local/aliases.mjs')).default

function resolvable(name) {
  try {
    fromRepo.resolve(name)
    return true
  } catch {
    return false
  }
}

function readTsconfig(file) {
  const json = fs.readFileSync(file, 'utf8').replace(
    /("(?:\\.|[^"\\])*")|\/\/[^\n]*|\/\*[\s\S]*?\*\/|,(?=\s*[}\]])/g,
    (match, string) => string ?? '',
  )
  return JSON.parse(json)
}

function appRoot() {
  const files = ['tsconfig.json', 'tsconfig.app.json'].map((name) => path.join(repo, name)).filter(fs.existsSync)
  for (const file of files) {
    const target = readTsconfig(file).compilerOptions?.paths?.['@/*']?.[0]
    if (target) return path.resolve(repo, target.replace(/\/\*$/, ''))
  }
  return repo
}

function postcssPlugins() {
  if (stack.tailwind === '3') {
    const config = fromRepo('tailwindcss/loadConfig')(path.join(repo, stack.tailwindConfig))
    config.content = config.content.map((glob) => path.resolve(repo, glob))
    const plugins = [fromRepo('tailwindcss')(config)]
    if (resolvable('autoprefixer')) plugins.push(fromRepo('autoprefixer'))
    return plugins
  }
  if (stack.tailwind === '4' && resolvable('@tailwindcss/postcss')) return [fromRepo('@tailwindcss/postcss')({ base: repo })]
  return []
}

async function tailwindVitePlugins() {
  if (stack.tailwind !== '4' || resolvable('@tailwindcss/postcss') || !resolvable('@tailwindcss/vite')) return []
  const tailwind = (await import(pathToFileURL(fromRepo.resolve('@tailwindcss/vite')).href)).default
  return [tailwind()]
}

function serverActionsAsStubs() {
  return {
    name: 'server-actions-as-stubs',
    enforce: 'pre',
    transform(code) {
      if (!/^\s*['"]use server['"]/.test(code)) return null
      const names = [...code.matchAll(/export\s+(?:async\s+)?(?:function|const|let)\s+(\w+)/g)].map((m) => m[1])
      const body = names
        .map((name) => `export const ${name} = (...args) => serverAction(${JSON.stringify(name)}, args)`)
        .join('\n')
      return { code: `import { serverAction } from ${JSON.stringify(stub('server-actions.ts'))}\n${body}\n`, map: null }
    },
  }
}

function fromCache(packages) {
  return {
    name: 'resolve-from-harness-cache',
    enforce: 'pre',
    resolveId(id, importer, options) {
      if (!packages.some((name) => id === name || id.startsWith(`${name}/`))) return null
      return this.resolve(id, path.join(cacheModules, 'importer.js'), { ...options, skipSelf: true })
    },
  }
}

const reactAliases = [
  { find: /^react$/, replacement: path.join(repo, 'node_modules/react') },
  { find: /^react\/(.*)$/, replacement: path.join(repo, 'node_modules/react/$1') },
  { find: /^react-dom$/, replacement: path.join(repo, 'node_modules/react-dom') },
  { find: /^react-dom\/(.*)$/, replacement: path.join(repo, 'node_modules/react-dom/$1') },
]

const nextAliases = [
  { find: /^next\/link$/, replacement: stub('next-link.tsx') },
  { find: /^next\/image$/, replacement: stub('next-image.tsx') },
  { find: /^next\/navigation$/, replacement: stub('next-navigation.ts') },
]
if (stack.nextCookies) nextAliases.push({ find: /^next-client-cookies$/, replacement: stub('next-client-cookies.ts') })

export default {
  root: here,
  base: './',
  publicDir: path.join(here, 'public'),
  cacheDir: path.join(here, '.vite', path.basename(process.env.PRODUCT_DOC_OUT ?? 'default')),
  plugins: [
    fromCache(['storybook', '@storybook/react', 'product-doc']),
    ...(isNext ? [serverActionsAsStubs()] : []),
    react(),
    ...(await tailwindVitePlugins()),
  ],
  define: {
    'process.env.NODE_ENV': JSON.stringify('production'),
    'process.env': '{}',
  },
  css: {
    postcss: { plugins: postcssPlugins() },
  },
  resolve: {
    dedupe: ['react', 'react-dom'],
    alias: [
      ...localAliases,
      ...reactAliases,
      ...(isNext ? nextAliases : []),
      { find: /^@\/(.*)$/, replacement: path.join(appRoot(), '$1') },
    ],
  },
  build: {
    outDir: process.env.PRODUCT_DOC_OUT,
    emptyOutDir: true,
    rollupOptions: { input: path.join(here, 'previews.html') },
  },
}
