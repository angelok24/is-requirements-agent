import { useState, useEffect } from 'react'
import { CheckIcon } from './Icons.jsx'
import { Spinner, ProgressBar } from '../ui/index.js'

const STEPS = [
  { key: 'parse',      label: 'Чтение паспорта' },
  { key: 'enrich',     label: 'Обогащение компонентов' },
  { key: 'analyze',    label: 'Классификация системы' },
  { key: 'search',     label: 'Поиск кандидатов' },
  { key: 'llm_search', label: 'Фильтрация применимых требований' },
  { key: 'aggregate',  label: 'Ранжирование и дедупликация' },
  { key: 'suggest',    label: 'Генерация рекомендаций LLM' },
]

const initialStates = () => Object.fromEntries(STEPS.map(s => [s.key, 'pending']))

export default function AnalysisStage({ jobId, onDone }) {
  const [stepStates, setStepStates] = useState(initialStates)
  const [currentLabel, setCurrentLabel] = useState(STEPS[0].label)
  const [batchInfo, setBatchInfo]       = useState(null)
  const [elapsed, setElapsed]           = useState(0)

  const markRunning = (key, label) => {
    setStepStates(s => ({ ...s, [key]: 'running' }))
    setCurrentLabel(label || STEPS.find(s => s.key === key)?.label || key)
  }
  const markDone = (key) => {
    setStepStates(s => ({ ...s, [key]: 'done' }))
    setBatchInfo(null)
  }

  useEffect(() => {
    const t0 = Date.now()
    const timer = setInterval(() => setElapsed(Math.floor((Date.now() - t0) / 1000)), 1000)

    const es = new EventSource(`/jobs/${jobId}/stream`)
    es.onmessage = async (e) => {
      const data = JSON.parse(e.data)
      if (data.step === 'done') {
        es.close(); clearInterval(timer)
        try {
          const res = await fetch(`/jobs/${jobId}/result`)
          if (!res.ok) throw new Error(`HTTP ${res.status}`)
          onDone(await res.json(), Math.floor((Date.now() - t0) / 1000))
        } catch (err) {
          alert('Ошибка загрузки результата: ' + err.message)
        }
        return
      }
      if (data.step === 'error') { es.close(); clearInterval(timer); alert('Ошибка: ' + data.message); return }
      if (data.step === 'llm_batch') { setBatchInfo({ batch: data.batch, total: data.total }); return }
      if (data.status === 'running') markRunning(data.step, data.label)
      else if (data.status === 'done') markDone(data.step)
    }
    es.onerror = () => { es.close(); clearInterval(timer) }
    return () => { es.close(); clearInterval(timer) }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId])

  const completedCount = Object.values(stepStates).filter(s => s === 'done').length
  const progress = (completedCount / STEPS.length) * 100

  return (
    <div className="analysis fade-in" data-screen-label="analysis">
      <div className="analysis-head">
        <div className="analysis-head-top">
          <Spinner />
          <div>
            <div className="analysis-label">Анализ архитектуры</div>
            <h2 className="analysis-current">{currentLabel}</h2>
          </div>
        </div>

        <div className="analysis-meta">
          <div><strong>{elapsed}</strong> сек прошло</div>
          <div><strong>{completedCount}</strong>/{STEPS.length} шагов</div>
          {batchInfo && <div>батч <strong>{batchInfo.batch}/{batchInfo.total}</strong></div>}
        </div>

        <ProgressBar value={progress} />
      </div>

      <ul className="step-list">
        {STEPS.map((step, i) => {
          const state    = stepStates[step.key]
          const isDone    = state === 'done'
          const isCurrent = state === 'running'
          return (
            <li key={step.key} className={`step ${isDone ? 'is-done' : ''} ${isCurrent ? 'is-current' : ''}`}>
              <span className="step-marker">
                {isDone    ? <CheckIcon /> :
                 isCurrent ? <span className="pulse" /> :
                             i + 1}
              </span>
              <span className="step-label">{step.label}</span>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
