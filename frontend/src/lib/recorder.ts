// Browser audio recording via MediaRecorder. Audio goes straight to the local
// backend, which encrypts it before writing anything to disk.
export class Recorder {
  private rec: MediaRecorder | null = null
  private chunks: Blob[] = []
  private stream: MediaStream | null = null

  static supported(): boolean {
    return (
      typeof window !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && typeof MediaRecorder !== 'undefined'
    )
  }

  get recording(): boolean {
    return this.rec?.state === 'recording'
  }

  async start(): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true },
    })
    const mime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus'].find((m) =>
      MediaRecorder.isTypeSupported(m),
    )
    this.rec = new MediaRecorder(this.stream, mime ? { mimeType: mime } : undefined)
    this.chunks = []
    this.rec.ondataavailable = (e) => e.data.size && this.chunks.push(e.data)
    this.rec.start(250)
  }

  /** Everything recorded so far (for live captions while still recording). */
  snapshot(): Blob {
    const type = (this.rec?.mimeType || 'audio/webm').split(';')[0]
    return new Blob(this.chunks, { type })
  }

  stop(): Promise<Blob> {
    return new Promise((resolve) => {
      const rec = this.rec
      if (!rec) return resolve(new Blob())
      rec.onstop = () => {
        this.stream?.getTracks().forEach((t) => t.stop())
        const type = (rec.mimeType || 'audio/webm').split(';')[0]
        resolve(new Blob(this.chunks, { type }))
        this.rec = null
      }
      rec.stop()
    })
  }
}
