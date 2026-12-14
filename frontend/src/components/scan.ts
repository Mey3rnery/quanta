// Reads QR codes with the camera. The decoder (jsQR) loads only when the camera opens.
/** Calls `found` with the first code seen; returns what turns the camera off. `failed`: no camera or no permission. */
export function scanQr(video: HTMLVideoElement, found: (text: string) => void, failed: () => void): () => void {
  let stop = false, stream: MediaStream | undefined
  const off = () => { stop = true; stream?.getTracks().forEach((t) => t.stop()) }
  ;(async () => {
    try {
      const { default: jsQR } = await import('jsqr')
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1280 } } })
      if (stop) return off()
      video.srcObject = stream
      await video.play()
      const canvas = document.createElement('canvas'), g = canvas.getContext('2d', { willReadFrequently: true })!
      while (!stop) {
        const k = Math.min(1, 900 / Math.max(video.videoWidth, 1))
        canvas.width = video.videoWidth * k
        canvas.height = video.videoHeight * k
        if (canvas.width && canvas.height) {
          g.drawImage(video, 0, 0, canvas.width, canvas.height)
          const r = jsQR(g.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height)
          if (r?.data) { off(); return found(r.data) }
        }
        await new Promise((ok) => setTimeout(ok, 120))
      }
    } catch { if (!stop) failed() }
  })()
  return off
}
