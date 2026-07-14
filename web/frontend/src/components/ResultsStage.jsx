import { useState, useMemo, useCallback } from 'react'
import { DownloadIcon, ChevronDownIcon } from './Icons.jsx'
import { Button, ConfidencePill, CritBadge, MonoBadge, ReqCode, Counter, Counters } from '../ui/index.js'

// ── Кнопка отклонить/восстановить ────────────────────────────────────────────
// Контекстно-зависимый стиль (.req-card[data-state="rejected"] .req-reject-btn)
// требует отдельного класса, поэтому не входит в общий Button.
function RejectButton({ isRejected, onClick }) {
  return (
    <button className="req-reject-btn" onClick={onClick}>
      {isRejected ? 'Восстановить' : 'Отклонить'}
    </button>
  )
}

// ── Карточка требования ───────────────────────────────────────────────────────
function ReqCard({ req, isRejected, onToggle }) {
  return (
    <div className="req-card" data-state={isRejected ? 'rejected' : 'active'}>
      <div className="req-meta">
        <div className="req-meta-left">
          <ReqCode>{req.req_id}</ReqCode>
          <ConfidencePill level={req.confidence_level} />
        </div>
        <RejectButton isRejected={isRejected} onClick={onToggle} />
      </div>
      <p className="req-text">{req.req_text}</p>
    </div>
  )
}

// ── Группа по разделу ─────────────────────────────────────────────────────────
function SectionGroup({ sectionCode, sectionName, reqs, rejectedSet, onToggle }) {
  const [collapsed, setCollapsed] = useState(false)
  return (
    <div className={`section-group ${collapsed ? 'is-collapsed' : ''}`}>
      <div className="section-group-head" onClick={() => setCollapsed(c => !c)}>
        <h3 className="section-group-title">{sectionCode}.&nbsp;{sectionName}</h3>
        <div className="section-group-right">
          <span className="section-group-count">{reqs.length} требований</span>
          <span className="section-group-chevron"><ChevronDownIcon /></span>
        </div>
      </div>
      <div className="section-group-reqs">
        {reqs.map(req => (
          <ReqCard
            key={req.req_id}
            req={req}
            isRejected={rejectedSet.has(req.req_id)}
            onToggle={() => onToggle(req.req_id)}
          />
        ))}
      </div>
    </div>
  )
}

// ── Карточка рекомендации ─────────────────────────────────────────────────────
function SuggestionCard({ s }) {
  return (
    <div className="suggestion-card">
      <div className="suggestion-head">
        <span className="suggestion-name">{s.title}</span>
        <MonoBadge>{s.category}</MonoBadge>
      </div>
      <p className="suggestion-desc">{s.description}</p>
      <p className="suggestion-reason">{s.reasoning}</p>
    </div>
  )
}

// ── Экран результатов ─────────────────────────────────────────────────────────
export default function ResultsStage({ result, jobId, onReset }) {
  const [rejectedSet, setRejectedSet] = useState(() => new Set(result.rejected ?? []))

  const handleToggle = useCallback(async (reqId) => {
    try {
      const res = await fetch(`/jobs/${jobId}/reject/${reqId}`, { method: 'POST' })
      if (!res.ok) throw new Error(`HTTP ${res.status}`)
      const { rejected } = await res.json()
      setRejectedSet(prev => {
        const next = new Set(prev)
        rejected ? next.add(reqId) : next.delete(reqId)
        return next
      })
    } catch (e) {
      console.error('reject toggle:', e)
    }
  }, [jobId])

  const { bySection, sortedCodes } = useMemo(() => {
    const bySection = {}
    for (const req of result.requirements) {
      if (!bySection[req.section_code]) {
        bySection[req.section_code] = { name: req.section_name, reqs: [] }
      }
      bySection[req.section_code].reqs.push(req)
    }
    return {
      bySection,
      sortedCodes: Object.keys(bySection).sort((a, b) => parseInt(a) - parseInt(b)),
    }
  }, [result.requirements])

  const rejectedCount = rejectedSet.size
  const activeCount   = result.requirements.length - rejectedCount

  const min     = Math.floor(result.elapsed_seconds / 60)
  const sec     = result.elapsed_seconds % 60
  const timeStr = min > 0 ? `${min} мин ${sec} с` : `${sec} с`

  const handleExport = () => {
    window.location.href = `/jobs/${jobId}/export`
  }

  return (
    <div className="fade-in" data-screen-label="results">

      {/* Шапка отчёта */}
      <div className="report-head">
        <div className="report-head-l">
          <h2 className="report-head-title">{result.system_name}</h2>
          <div className="report-head-sub">
            <CritBadge>{result.criticality}</CritBadge>
            {result.uz_level && <><span className="sep" /><span>{result.uz_level}</span></>}
            <span className="sep" />
            <span>анализ выполнен за&nbsp;<strong className="report-time">{timeStr}</strong></span>
          </div>
        </div>
        <div className="report-head-r">
          <Counters>
            <Counter variant="accepted" count={activeCount}   label="активных" />
            {rejectedCount > 0 && (
              <Counter variant="rejected" count={rejectedCount} label="отклонено" />
            )}
          </Counters>
          <Button className="btn-export" onClick={handleExport}>
            <DownloadIcon />
            Экспорт .docx
          </Button>
        </div>
      </div>

      {/* Требования по разделам */}
      <div className="section" data-screen-label="results · требования">
        <div className="section-head">
          <h2>Применимые требования</h2>
          <span className="section-num">Стандарт ИБ</span>
        </div>
        {sortedCodes.map(code => (
          <SectionGroup
            key={code}
            sectionCode={code}
            sectionName={bySection[code].name}
            reqs={bySection[code].reqs}
            rejectedSet={rejectedSet}
            onToggle={handleToggle}
          />
        ))}
      </div>

      {/* Рекомендации LLM */}
      {result.suggestions?.length > 0 && (
        <div className="section" data-screen-label="results · рекомендации">
          <div className="section-head">
            <h2>Дополнительные рекомендации</h2>
            <span className="section-num">LLM</span>
          </div>
          {result.suggestions.map((s, i) => (
            <SuggestionCard key={i} s={s} />
          ))}
        </div>
      )}

      <div className="results-footer">
        <Button variant="ghost" onClick={onReset}>← Новый анализ</Button>
      </div>
    </div>
  )
}
