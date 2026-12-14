import './local/setup'
{{CSS_IMPORTS}}
import { createRoot } from 'react-dom/client'
import { setProjectAnnotations } from '@storybook/react'
import { PreviewRoute } from 'product-doc/preview'
import { decorators } from './decorators'

// Entry of the product-doc preview page: runs the local setup, loads the repository CSS, and renders every *.preview.tsx file.
setProjectAnnotations([{ decorators }])
const files = import.meta.glob('../**/*.preview.tsx')
createRoot(document.getElementById('root')!).render(<PreviewRoute files={files} />)
