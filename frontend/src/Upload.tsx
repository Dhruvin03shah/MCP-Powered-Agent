import { useRef, useState } from 'react'
import { Paperclip, LoaderCircle, X } from 'lucide-react'

type Receipt = { name: string; searchable: boolean; error?: string }

export function useUpload() {
  const input = useRef<HTMLInputElement>(null)
  const [progress, setProgress] = useState('')
  const [files, setFiles] = useState<Receipt[]>([])

  async function upload(batch: File[]) {
    if (!batch.length) return
    setFiles([])
    for (const [index, file] of batch.entries()) {
      setProgress('Uploading ' + (index + 1) + ' of ' + batch.length + ' · ' + file.name)
      let receipt: Receipt
      try {
        const response = await fetch('/api/uploads?name=' + encodeURIComponent(file.name), {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream' },
          body: file,
        })
        const data = await response.json()
        if (!response.ok) throw new Error(data.detail || 'Upload failed')
        receipt = data
      } catch (err) {
        receipt = {
          name: file.name,
          searchable: false,
          error: err instanceof Error ? err.message : 'Upload failed',
        }
      }
      setFiles((previous) => [...previous, receipt])
    }
    setProgress('')
  }
  const button = (menu?: { open: boolean; toggle: () => void }) => (
    <>
      <input
        type="file"
        hidden
        multiple
        ref={input}
        onChange={(e) => {
          const batch = Array.from(e.currentTarget.files || [])
          e.currentTarget.value = ''
          void upload(batch)
        }}
      />
      <button
        type="button"
        className={menu ? 'chip attach' : 'secondary'}
        aria-expanded={menu?.open}
        aria-controls={menu?.open ? 'upload-options' : undefined}
        title="Upload files to local notes"
        aria-label="Upload files"
        disabled={!!progress}
        onClick={menu ? menu.toggle : () => input.current?.click()}
      >
        {progress ? <LoaderCircle className="spin" /> : <Paperclip />}
        {!menu && 'Upload files'}
      </button>
      {menu?.open && (
        <div className="popup upload-options" id="upload-options">
          <button
            type="button"
            aria-keyshortcuts="Control+U"
            onClick={() => {
              menu.toggle()
              input.current?.click()
            }}
          >
            <Paperclip aria-hidden="true" />
            <span>Add photos &amp; files</span>
            <span className="upload-hint">Upload from computer</span>
            <kbd>Ctrl+U</kbd>
          </button>
        </div>
      )}
    </>
  )
  const status = (progress || files.length > 0) && (
    <div className="uploads" role="status">
      {!progress && (
        <button
          className="icon"
          type="button"
          aria-label="Dismiss upload results"
          title="Dismiss upload results"
          onClick={() => setFiles([])}
        >
          <X />
        </button>
      )}
      {files.map((f, i) => (
        <div key={i} className="upload-item">
          <span title={f.name}>{f.name}</span>
          <small className={f.error ? 'bad' : f.searchable ? 'mint' : ''}>
            {f.error ||
              (f.searchable ? 'Saved · Searchable in notes' : 'Saved locally · Not searchable')}
          </small>
        </div>
      ))}
      {progress && (
        <div className="upload-item">
          <span>{progress}</span>
        </div>
      )}
    </div>
  )
  return { button, status, busy: !!progress, input }
}
