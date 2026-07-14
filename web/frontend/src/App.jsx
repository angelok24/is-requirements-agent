import { useState, useCallback } from 'react'
import UploadStage    from './components/UploadStage.jsx'
import AnalysisStage  from './components/AnalysisStage.jsx'
import ResultsStage   from './components/ResultsStage.jsx'

export default function App() {
  const [stage,      setStage]      = useState('upload')
  const [file,       setFile]       = useState(null)
  const [uzLevel,    setUzLevel]    = useState('')
  const [jobId,      setJobId]      = useState(null)
  const [result,     setResult]     = useState(null)
  const [duration,   setDuration]   = useState(null)
  const [isStarting, setIsStarting] = useState(false)

  // ── Реальный анализ: POST /analyze → job_id ──────────────────────────────
  const handleAnalyze = async () => {
    if (!file?.raw) return
    setIsStarting(true)
    try {
      const fd = new FormData()
      fd.append('file',     file.raw)
      fd.append('uz_level', uzLevel)
      const res = await fetch('/analyze', { method: 'POST', body: fd })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const { job_id } = await res.json()
      setJobId(job_id)
      setStage('analysis')
    } catch (e) {
      alert('Ошибка запуска анализа: ' + e.message)
    } finally {
      setIsStarting(false)
    }
  }

  // ── AnalysisStage вызывает это когда pipeline завершён ───────────────────
  const handleDone = useCallback((res, secs) => {
    setResult(res)
    setDuration(secs)
    setStage('results')
  }, [])

  // ── Сброс в начало ────────────────────────────────────────────────────────
  const handleReset = useCallback(() => {
    setStage('upload')
    setFile(null)
    setUzLevel('')
    setJobId(null)
    setResult(null)
    setDuration(null)
  }, [])

  // ── Заголовок героя ───────────────────────────────────────────────────────
  const renderTitle = () => {
    if (stage === 'results') {
      return <h1 className="title">Отчёт по <span className="mark">требованиям</span></h1>
    }
    if (stage === 'analysis') {
      return <h1 className="title">Анализируем вашу<br /><span className="mark">архитектуру</span></h1>
    }
    return (
      <h1 className="title">
        Требования информационной<br />
        <span className="mark">безопасности</span> по&nbsp;паспорту системы
      </h1>
    )
  }

  return (
    <div className="app">
        {/* Шапка */}
        <header className="topbar">
          <div className="brand">
            <span className="brand-name">Агент формирования требований информационной безопасности</span>
          </div>
          <div className="topbar-right">
            <span>Каталог требований <span className="topbar-version">v2026.04</span></span>
          </div>
        </header>

        {/* Герой */}
        <section className="hero">
          <div>{renderTitle()}</div>
          <div className="hero-meta">
            {stage === 'upload' && (
              <>
                <div>среднее время анализа <strong>~45 сек</strong></div>
              </>
            )}
            {stage === 'results' && (
              <div>анализ выполнен за <strong>{duration ?? result?.elapsed_seconds ?? '—'} сек</strong></div>
            )}
          </div>
        </section>

        {/* Стадии */}
        {stage === 'upload' && (
          <UploadStage
            file={file}        setFile={setFile}
            uzLevel={uzLevel}  setUzLevel={setUzLevel}
            onAnalyze={handleAnalyze}
            isStarting={isStarting}
          />
        )}
        {stage === 'analysis' && (
          <AnalysisStage jobId={jobId} onDone={handleDone} />
        )}
        {stage === 'results' && result && (
          <ResultsStage result={result} jobId={jobId} onReset={handleReset} />
        )}
    </div>
  )
}
