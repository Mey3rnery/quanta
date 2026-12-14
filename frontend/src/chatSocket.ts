import type { QueryClient } from '@tanstack/react-query'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import type { ChatEvent, ChatMessage } from './api'

/** A message that changed, wherever it is on screen: the latest ones, or a window around an old one. */
export function putMessage(qc: QueryClient, m: ChatMessage) {
  qc.setQueriesData<ChatMessage[]>({ queryKey: ['chat-messages', m.conversation_id] }, (old) => old?.map((x) => (x.id === m.id ? m : x)))
}

/** Apply a real-time chat event to the React Query cache. */
export function applyChatEvent(qc: QueryClient, ev: ChatEvent) {
  if (ev.type === 'annotations') {
    qc.invalidateQueries({ queryKey: ['pdf-ann', ev.attachment_id] })
    return
  }
  if (ev.type === 'message' || ev.type === 'message_updated') {
    const key = ['chat-messages', ev.conversation_id]
    qc.setQueryData<ChatMessage[]>(key, (old) => {
      if (!old) return old // not loaded: it will be fetched when opened
      const i = old.findIndex((m) => m.id === ev.message.id)
      if (i >= 0) return old.map((m) => (m.id === ev.message.id ? ev.message : m))
      return ev.type === 'message' ? [...old, ev.message] : old
    })
    if (ev.type === 'message_updated') {
      putMessage(qc, ev.message)
      qc.invalidateQueries({ queryKey: ['chat-pinned', ev.conversation_id] })
    }
  }
  qc.invalidateQueries({ queryKey: ['chat-conversations'] })
  qc.invalidateQueries({ queryKey: ['chat-unread'] })
  if (ev.type === 'conversation') qc.invalidateQueries({ queryKey: ['chat-conversation', ev.conversation_id] })
}

/** One WebSocket per tab, reconnecting with back-off. */
export function useChatSocket() {
  const qc = useQueryClient()
  useEffect(() => {
    let ws: WebSocket | null = null
    let stopped = false
    let delay = 1000
    let timer: ReturnType<typeof setTimeout>
    let ping: ReturnType<typeof setInterval>

    const open = () => {
      const proto = location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${proto}://${location.host}/api/chat/ws`)
      ws.onopen = () => {
        delay = 1000
        // after a reconnect, catch up on anything missed
        qc.invalidateQueries({ queryKey: ['chat-messages'] })
        qc.invalidateQueries({ queryKey: ['chat-conversations'] })
        ping = setInterval(() => ws?.readyState === WebSocket.OPEN && ws.send('ping'), 25_000)
      }
      ws.onmessage = (e) => {
        try {
          applyChatEvent(qc, JSON.parse(e.data) as ChatEvent)
        } catch {
          /* ignore malformed */
        }
      }
      ws.onclose = () => {
        clearInterval(ping)
        if (stopped) return
        timer = setTimeout(open, delay)
        delay = Math.min(delay * 2, 30_000)
      }
    }
    open()
    return () => {
      stopped = true
      clearTimeout(timer)
      clearInterval(ping)
      ws?.close()
    }
  }, [qc])
}
