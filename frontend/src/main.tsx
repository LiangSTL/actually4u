import '@fontsource-variable/geist'
import { createRoot } from 'react-dom/client'

import App from './App'
import './index.css'

const dark = matchMedia('(prefers-color-scheme: dark)')
const follow = () => (document.documentElement.dataset.theme = dark.matches ? 'dark' : 'light')
follow()
dark.addEventListener('change', follow)

createRoot(document.getElementById('root')!).render(<App />)
