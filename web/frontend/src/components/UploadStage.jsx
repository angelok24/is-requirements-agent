import { useState, useRef } from 'react'
import { UploadIcon, ArrowIcon, XIcon } from './Icons.jsx'
import { Button, UzSelect } from '../ui/index.js'

function formatBytes(bytes) {
  if (bytes < 1024) return `${bytes} Б`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} КБ`
  return `${(bytes / 1024 / 1024).toFixed(2)} МБ`
}


export default function UploadStage({ file, setFile, uzLevel, setUzLevel, onAnalyze, isStarting }) {
  const [dragging, setDragging] = useState(false)
  const inputRef = useRef(null)

  const handleFiles = (fileList) => {
    if (!fileList?.[0]) return
    const f = fileList[0]
    if (!f.name.toLowerCase().endsWith('.docx')) {
      alert('Пожалуйста, загрузите файл в формате .docx')
      return
    }
    setFile({ name: f.name, size: f.size, raw: f })
  }

  return (
    <div className="upload-stage">
      <div>
        <div
          className={`dropzone ${dragging ? 'is-dragging' : ''} ${file ? 'has-file' : ''}`}
          onClick={() => !file && inputRef.current?.click()}
          onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); handleFiles(e.dataTransfer.files) }}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".docx"
            className="file-input-hidden"
            onChange={(e) => handleFiles(e.target.files)}
          />

          {!file ? (
            <>
              <div className="dropzone-icon"><UploadIcon /></div>
              <h3>Перетащите паспорт системы</h3>
              <p>
                или <span className="accent-link">выберите файл</span>&nbsp;·&nbsp;
                только <span className="docx-ext">.docx</span>
              </p>
            </>
          ) : (
            <>
              <div className="file-chip">
                <div className="ext">DOCX</div>
                <div className="file-chip-info">
                  <div className="file-chip-name">{file.name}</div>
                  <div className="file-chip-meta">{formatBytes(file.size)} · готов к анализу</div>
                </div>
                <button
                  className="file-chip-clear"
                  onClick={(e) => { e.stopPropagation(); setFile(null) }}
                  aria-label="Сбросить файл"
                >
                  <XIcon />
                </button>
              </div>

            </>
          )}
        </div>

        <div className="upload-inline-row">
          <UzSelect value={uzLevel} onChange={setUzLevel} />
          <Button
            disabled={!file || isStarting}
            onClick={onAnalyze}
          >
            <span>{isStarting ? 'Запуск...' : 'Анализировать'}</span>
            {!isStarting && <span className="arrow" aria-hidden="true"><ArrowIcon /></span>}
          </Button>
        </div>
      </div>

      <aside className="upload-rules">
        <div className="upload-placeholder">
          <div className="upload-placeholder-mark">[Будущий блок]</div>
          <p>Чуть позже здесь появится информация для специалиста.</p>
        </div>
        <div className="upload-template">
          Шаблон паспорта и пример заполнения — в&nbsp;<a href="#" onClick={(e) => e.preventDefault()}>базе знаний ИБ</a>.
        </div>
      </aside>
    </div>
  )
}
