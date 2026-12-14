// Providers of this repository's preview, around every scene: wrap the scenes in the app's own providers here.
import React from 'react'

export function Providers({ children }: { children: React.ReactNode }) {
  return <>{children}</>
}
