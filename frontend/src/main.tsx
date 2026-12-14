import '@mantine/core/styles.css'
import '@mantine/notifications/styles.css'
import '@mantine/dates/styles.css'
import 'katex/dist/katex.min.css'
import './styles.css'
import './i18n'

import { Badge, createTheme, MantineProvider } from '@mantine/core'
import { Notifications } from '@mantine/notifications'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import { ApiError, AwayError } from './api'
import App from './App'
import Away from './pages/hub/Away'
import { startStore } from './pages/budgets/store'
import { startOffline } from './offline/sync'
import { rememberApp } from './pages/hub/mode'

rememberApp()

const theme = createTheme({
  primaryColor: 'indigo',
  defaultRadius: 'md',
  fontFamily: 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif, "Apple Color Emoji", "Segoe UI Emoji", "Quanta Emoji"',
  fontFamilyMonospace: '"JetBrains Mono", "Fira Code", ui-monospace, monospace',
  headings: { fontWeight: '650' },
  components: {
    // tags like #hall must keep their case
    Badge: Badge.extend({ defaultProps: { tt: 'none' } }),
  },
})

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      networkMode: 'always', // without internet the hub, or the copies on this device, still answer
      retry: (count, err) => !(err instanceof ApiError && err.status < 500) && count < 2 && !(err instanceof AwayError),
    },
    mutations: { networkMode: 'always' },
  },
})

startOffline(queryClient)
startStore(queryClient)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <MantineProvider theme={theme} defaultColorScheme="auto">
      <Notifications position="bottom-right" />
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <App />
          <Away />
        </BrowserRouter>
      </QueryClientProvider>
    </MantineProvider>
  </StrictMode>,
)

// installable app (PWA): the service worker lives in public/sw.js; only in the built app, not in `npm run dev`
// the browser offers installing once; keep the offer for the "Install" button in the profile
window.addEventListener('beforeinstallprompt', (e) => { e.preventDefault(); (window as unknown as { quantaInstall?: Event }).quantaInstall = e })
if ('serviceWorker' in navigator && import.meta.env.PROD) {
  window.addEventListener('load', () => navigator.serviceWorker.register('/sw.js').then(() => navigator.serviceWorker.ready).then((r) => r.active?.postMessage('keep')).catch(() => {}))
}
