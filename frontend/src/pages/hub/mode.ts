// The desktop app opens these pages with ?app=hub (this computer keeps the data) or ?app=device (it is connected to a hub).
// In a browser there is nothing: `appMode()` is null.
export type AppMode = 'hub' | 'device' | null
const KEY = 'quanta.app'

export function rememberApp() {
  const url = new URL(location.href), mode = url.searchParams.get('app')
  if (mode !== 'hub' && mode !== 'device') return
  sessionStorage.setItem(KEY, mode)
  url.searchParams.delete('app')
  history.replaceState(history.state, '', url)
}
export const appMode = () => sessionStorage.getItem(KEY) as AppMode
/** The window itself answers these addresses (desktop/src-tauri/src/lab.rs). */
export const askWindow = (what: 'trocar' | 'sair') => { location.href = `quanta-app:${what}` }
