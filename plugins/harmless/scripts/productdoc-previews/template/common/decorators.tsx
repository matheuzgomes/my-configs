// Storybook decorator that wraps each scene in the app's providers and in the optional contexts the stack uses, and shows window.open calls as a notice.
import React from 'react'
import type { Decorator } from '@storybook/react'
import { Providers } from './local/providers'
// productdoc:if jotai
import { Provider, createStore, type WritableAtom } from 'jotai'
// productdoc:end jotai
// productdoc:if react-query
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
// productdoc:end react-query
// productdoc:if sonner
import { Toaster } from 'sonner'
// productdoc:end sonner

// productdoc:if jotai
type Seed = [WritableAtom<unknown, [unknown], unknown>, unknown]
type ProductdocParameters = { atoms?: Seed[] }
// productdoc:end jotai

function Redirected({ url }: { url: string }) {
  return (
    <div className="mb-4 rounded border border-neutral-200 bg-white p-3 text-sm">
      O app abriria agora: <code className="break-all">{url}</code>
    </div>
  )
}

export const decorators: Decorator[] = [
  (Story, context) => {
    const [redirect, setRedirect] = React.useState<string | null>(null)
    // productdoc:if jotai
    const { atoms = [] } = (context.parameters.productdoc ?? {}) as ProductdocParameters
    const [store] = React.useState(() => {
      const seeded = createStore()
      for (const [atom, value] of atoms) seeded.set(atom, value)
      return seeded
    })
    // productdoc:end jotai
    // productdoc:if react-query
    const [client] = React.useState(
      () => new QueryClient({ defaultOptions: { mutations: { retry: false }, queries: { retry: false } } }),
    )
    // productdoc:end react-query
    React.useEffect(() => {
      window.open = (url?: string | URL) => {
        setRedirect(String(url))
        return null
      }
    }, [])
    let scene = (
      <div style={{ maxWidth: '28rem', margin: '0 auto', padding: '1.5rem' }}>
        {redirect && <Redirected url={redirect} />}
        <Story />
      </div>
    )
    // productdoc:if sonner
    scene = (
      <>
        {scene}
        <Toaster closeButton richColors />
      </>
    )
    // productdoc:end sonner
    // productdoc:if react-query
    scene = <QueryClientProvider client={client}>{scene}</QueryClientProvider>
    // productdoc:end react-query
    // productdoc:if jotai
    scene = <Provider store={store}>{scene}</Provider>
    // productdoc:end jotai
    return <Providers>{scene}</Providers>
  },
]
