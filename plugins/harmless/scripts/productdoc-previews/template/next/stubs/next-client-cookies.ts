// Stub of the next-client-cookies package for the product-doc preview: keeps cookies in memory.
const jar = new Map<string, string>()

const cookies = {
  get: (name: string) => jar.get(name),
  set: (name: string, value: string) => void jar.set(name, value),
  remove: (name: string) => void jar.delete(name),
}

export const useCookies = () => cookies
export const CookiesProvider = ({ children }: { children: unknown }) => children
