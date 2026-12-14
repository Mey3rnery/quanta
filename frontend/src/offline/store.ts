// What this device keeps for when the hub is away: copies of the notebook's pages, and what was written meanwhile. Plain
// IndexedDB; where there is none (some private windows) everything answers as if it were empty.
type Name = 'kept' | 'waiting'
let opening: Promise<IDBDatabase> | null = null

const db = () => (opening ??= new Promise<IDBDatabase>((ok, no) => {
  const r = indexedDB.open('quanta-offline', 1)
  r.onupgradeneeded = () => { r.result.createObjectStore('kept'); r.result.createObjectStore('waiting') }
  r.onsuccess = () => ok(r.result)
  r.onerror = () => no(r.error)
}).catch((e) => { opening = null; throw e }))

async function run<T>(name: Name, mode: IDBTransactionMode, job: (s: IDBObjectStore) => IDBRequest<T> | void): Promise<T> {
  const tx = (await db()).transaction(name, mode)
  const r = job(tx.objectStore(name))
  return new Promise((ok, no) => { tx.oncomplete = () => ok(r?.result as T); tx.onerror = tx.onabort = () => no(tx.error) })
}

/** `waiting` is never cleaned by anything but having been sent. */
export const store = {
  get: <T>(name: Name, key: string) => run<T | undefined>(name, 'readonly', (s) => s.get(key)).catch(() => undefined),
  all: <T>(name: Name, start: string) => run<T[]>(name, 'readonly', (s) => s.getAll(IDBKeyRange.bound(start, start + '￿'))).catch(() => [] as T[]),
  put: (name: Name, key: string, value: unknown) => run<void>(name, 'readwrite', (s) => { s.put(value, key) }),
  drop: (name: Name, key: string) => run<void>(name, 'readwrite', (s) => { s.delete(key) }),
  clean: (start: string) => run<void>('kept', 'readwrite', (s) => { s.delete(IDBKeyRange.bound(start, start + '￿')) }).catch(() => {}),
}
