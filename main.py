from pipeline import checkpoint as ckpt
from pipeline.llm import analyze_passport, llm_search, llm_suggest
from pipeline.matcher import (
    hybrid_search, search_via_components, search_via_law,
    search_via_passport_elements, search_requirements_to_passport,
)
from pipeline.aggregator import aggregate


def run(passport: dict, uz_level: str | None = None, on_progress=None, ckpt_key: str | None = None) -> dict:
    def emit(step: str, **kwargs):
        if on_progress:
            on_progress({"step": step, **kwargs})

    system_name = passport.get("system_name", "")
    criticality = passport.get("criticality", "")

    query_parts = (
        [system_name, passport.get("description", "")]
        + [c.get("Прикладное ПО") or c.get("Тип компонента", "") for c in passport.get("components", [])]
        + [ch.get("Способ защиты канала", "") for ch in passport.get("access_channels", [])]
        + [f.get("Технологии интеграции", "") for f in passport.get("integration_flows", [])]
    )
    query_text = " ".join(p for p in query_parts if p).strip()

    cached = ckpt.load(ckpt_key, "analyze") if ckpt_key else None
    if cached:
        analysis = cached["analysis"]
        emit("analyze", status="done")
    else:
        emit("analyze", status="running", label="Анализ паспорта")
        analysis = analyze_passport(passport)
        if ckpt_key:
            ckpt.save(ckpt_key, "analyze", {"analysis": analysis})
        emit("analyze", status="done")

    complexity = len(passport.get("components", [])) + len(passport.get("integration_flows", []))
    max_per_section_pair = 8 if complexity <= 10 else 20
    reverse_threshold = 0.47 if complexity <= 10 else 0.40

    cached = ckpt.load(ckpt_key, "search") if ckpt_key else None
    if cached:
        hybrid_results   = cached["hybrid"]
        component_results = cached["component"]
        element_results  = cached["element"]
        reverse_results  = cached["reverse"]
        law_results      = cached["law"]
        emit("search", status="done")
    else:
        emit("search", status="running", label="Поиск требований")
        hybrid_results    = hybrid_search(query_text, criticality)
        component_results = search_via_components(passport)
        element_results   = search_via_passport_elements(passport)
        reverse_results   = search_requirements_to_passport(passport, threshold=reverse_threshold)
        law_results       = search_via_law(uz_level, passport) if uz_level else []
        if ckpt_key:
            ckpt.save(ckpt_key, "search", {
                "hybrid":    hybrid_results,
                "component": component_results,
                "element":   element_results,
                "reverse":   reverse_results,
                "law":       law_results,
            })
        emit("search", status="done")

    sections_to_search = sorted(
        [str(s) for s in analysis.get("applicable_sections", [])],
        key=lambda s: int(s) if s.isdigit() else 99,
    )

    if complexity <= 10:
        components_text = " ".join(
            (c.get("Прикладное ПО", "") + " " + c.get("Тип компонента", "") + " " + c.get("Описание", "")).lower()
            for c in passport.get("components", [])
        )
        flows_text = " ".join(
            f.get("Средства защиты потока", "").lower()
            for f in passport.get("integration_flows", [])
        )
        has_pki = any(
            kw in components_text or kw in flows_text
            for kw in ("pki", "сертификат", "удостовер", "крипто")
        )
        if not has_pki and "9" in sections_to_search:
            sections_to_search.remove("9")

    cached = ckpt.load(ckpt_key, "llm_search") if ckpt_key else None
    if cached:
        llm_results = cached
        emit("llm_search", status="done")
    else:
        emit("llm_search", status="running", label="LLM оценка применимости")
        llm_results = llm_search(
            passport, analysis,
            sections=sections_to_search,
            max_per_group=max_per_section_pair,
            on_progress=on_progress,
        )
        if ckpt_key:
            ckpt.save(ckpt_key, "llm_search", llm_results)
        emit("llm_search", status="done")

    emit("aggregate", status="running", label="Агрегация результатов")
    aggregated = aggregate([hybrid_results, component_results, element_results, reverse_results, law_results, llm_results])
    emit("aggregate", status="done")

    cached = ckpt.load(ckpt_key, "suggest") if ckpt_key else None
    if cached:
        suggestions = cached
        emit("suggest", status="done")
    else:
        emit("suggest", status="running", label="Генерация рекомендаций")
        suggestions = llm_suggest(passport, aggregated)
        if ckpt_key:
            ckpt.save(ckpt_key, "suggest", suggestions)
        emit("suggest", status="done")

    return {
        "system_name": system_name,
        "criticality": criticality,
        "uz_level": uz_level,
        "analysis": analysis,
        "requirements": aggregated,
        "suggestions": suggestions,
    }
