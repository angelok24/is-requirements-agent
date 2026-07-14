import os
import re
import sys
import numpy as np
from openai import OpenAI
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue, MatchAny

if sys.stderr.encoding and sys.stderr.encoding.lower() != 'utf-8':
    sys.stderr.reconfigure(encoding='utf-8')

oai = OpenAI(
    api_key=os.environ["OPENAI_API_KEY"],
)

_qdrant: QdrantClient | None = None


def _get_qdrant() -> QdrantClient:
    global _qdrant
    if _qdrant is None:
        _qdrant = QdrantClient(url=os.environ.get("QDRANT_URL", "http://localhost:6333"))
    return _qdrant

CRITICALITY_FIELD = {"CSS": "appl_css", "MCSS": "appl_mcss", "LCSS": "appl_lcss"}
UZ_FIELD          = {"УЗ-1": "uz_1", "УЗ-2": "uz_2", "УЗ-3": "uz_3", "УЗ-4": "uz_4"}

KEYWORD_SECTIONS = [
    (["аутентификаци", "KeyCloak", "JWT", "OAuth", "SSO", "токен"],   ["1", "7"]),
    (["keycloak", "OAuth", "Kerberos", "OpenID"],                      ["14"]),
    (["ПДн", "персональн", "медицинск", "пациент", "биометр"],        ["11"]),
    (["API", "REST", "gRPC", "интеграци", "микросервис", "webhook"],   ["12"]),
    (["роль", "доступ", "авторизаци", "права", "привилег"],            ["2", "5"]),
    (["лог", "аудит", "журнал", "событи", "мониторинг"],              ["3"]),
    (["шифровани", "криптограф", "сертификат", "PKI"],                 ["6", "9"]),
    (["WAF", "firewall", "сеть", "периметр", "DDoS", "SOC"],          ["4", "13"]),
    (["сессия", "cookie"],                                              ["7"]),
    (["секрет", "пароль", "credential", "vault"],                      ["6"]),
    (["контейнер", "docker", "kubernetes", "CI/CD", "реестр образов"], ["10"]),
    (["антивирус", "пентест", "уязвимость", "сканирование", "SIEM"],   ["13"]),
    (["контейнер", "docker", "kubernetes", "nginx", "веб-сервер"],     ["8"]),
]


def _embed(text: str) -> list:
    print(f"[DEBUG] _embed: вызов OpenAI, длина текста={len(text)}", file=sys.stderr)
    r = oai.embeddings.create(model="text-embedding-3-large", input=[text])
    vec = r.data[0].embedding
    print(f"[DEBUG] _embed: эмбеддинг получен, размерность={len(vec)}", file=sys.stderr)
    return vec


def _sections_for_query(query_text: str) -> dict[str, list[str]]:
    """Возвращает {section_code: [matched_keywords]} для применимых секций."""
    hits: dict[str, list[str]] = {}
    for keywords, sections in KEYWORD_SECTIONS:
        matched = [kw for kw in keywords if kw.lower() in query_text.lower()]
        if matched:
            for sec in sections:
                hits.setdefault(sec, []).extend(matched)
    return hits


def _appl_ok(payload: dict, appl_field: str) -> bool:
    return payload.get(appl_field) in ("О", "Ж")


_EMOJI_RE    = re.compile("[\U00010000-\U0010ffff]|[\U00002702-\U000027B0]|[\U0001F300-\U0001FAFF]", flags=re.UNICODE)
_BRACKET_RE  = re.compile(r"[\(\)\[\]\{\}]")


def _normalize_name(name: str) -> str:
    name = _EMOJI_RE.sub("", name)
    name = _BRACKET_RE.sub("", name)
    return " ".join(name.split()).lower()


def _find_component(name: str):
    """Ищет компонент в каталоге по нормализованному имени (регистронезависимо, без эмодзи и скобок)."""
    needle = _normalize_name(name)
    if not needle:
        return None
    all_hits, offset = [], None
    while True:
        hits, offset = _get_qdrant().scroll(
            collection_name="components",
            limit=200,
            offset=offset,
            with_payload=True,
        )
        for h in hits:
            if _normalize_name(h.payload.get("name", "")) == needle:
                return h
        if offset is None:
            break
    return None


def _get_component_requirements(doc_target: str) -> list:
    results, offset = [], None
    while True:
        hits, offset = _get_qdrant().scroll(
            collection_name="component_requirements",
            scroll_filter=Filter(must=[FieldCondition(key="doc_target", match=MatchValue(value=doc_target))]),
            limit=100,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        results.extend(hits)
        if offset is None:
            break
    return results


def search_via_components(passport: dict) -> list:
    """
    Ищет требования ТИБ через каталог компонентов паспорта системы.

    Для каждого компонента находит совпадение в каталоге, берёт его требования,
    и по каждому требованию выполняет векторный поиск в tib_requirements.
    """
    components  = passport.get("components", [])
    criticality = passport.get("criticality", "").upper()
    appl_field  = CRITICALITY_FIELD.get(criticality)
    if not appl_field:
        raise ValueError(f"Неизвестная критичность: {criticality!r}. Допустимые: {list(CRITICALITY_FIELD)}")

    merged: dict[str, dict] = {}

    for comp in components:
        primary   = comp.get("Прикладное ПО", "").strip()
        secondary = comp.get("Тип компонента", "").strip()
        comp_name = primary or secondary
        if not comp_name:
            continue

        catalog = _find_component(primary) if primary else None
        if catalog is None and secondary:
            catalog = _find_component(secondary)
        comp_name = primary or secondary  # для source.details
        if not catalog:
            continue

        req_file = catalog.payload.get("req_file")
        if not req_file or req_file == "NULL":
            continue

        comp_reqs = _get_component_requirements(req_file)
        if not comp_reqs:
            continue

        print(f"[DEBUG] Компонент: {comp_name!r}, req_file={req_file!r}, требований в component_requirements={len(comp_reqs)}", file=sys.stderr)

        for req_idx, rec in enumerate(comp_reqs):
            vector   = rec.vector
            req_text = rec.payload.get("req_text", "")
            if not vector or not req_text:
                continue

            tib_hits = _get_qdrant().query_points(
                "tib_requirements",
                query=vector,
                limit=2,
                with_payload=True,
            ).points

            if req_idx == 0:
                print(f"[DEBUG]   Первое требование: {req_text[:80]!r}", file=sys.stderr)
                for rank, h in enumerate(tib_hits[:1], 1):
                    print(f"[DEBUG]     топ-{rank}: req_id={h.payload.get('req_id', '?')!r}, score={h.score:.4f}", file=sys.stderr)

            for h in [h for h in tib_hits if h.score >= 0.6]:
                p   = h.payload
                rid = p.get("req_id")
                if not rid or not _appl_ok(p, appl_field):
                    continue

                source = {"type": "component", "score": round(h.score, 4), "details": comp_name}

                if rid in merged:
                    existing = {(s.get("type"), s.get("details")) for s in merged[rid]["sources"]}
                    if ("component", comp_name) not in existing:
                        merged[rid]["sources"].append(source)
                    merged[rid]["_score"] = max(merged[rid]["_score"], h.score)
                else:
                    merged[rid] = {
                        "req_id":       rid,
                        "req_text":     p.get("req_text", ""),
                        "section_code": p.get("section_code", ""),
                        "section_name": p.get("section_name", ""),
                        "appl_css":     p.get("appl_css"),
                        "appl_mcss":    p.get("appl_mcss"),
                        "appl_lcss":    p.get("appl_lcss"),
                        "_score":       h.score,
                        "sources":      [source],
                    }

    result = [
        {
            "req_id":       e["req_id"],
            "req_text":     e["req_text"],
            "section_code": e["section_code"],
            "section_name": e["section_name"],
            "appl_css":     e["appl_css"],
            "appl_mcss":    e["appl_mcss"],
            "appl_lcss":    e["appl_lcss"],
            "sources":      e["sources"],
        }
        for e in merged.values()
    ]
    result.sort(key=lambda x: max(s["score"] for s in x["sources"]), reverse=True)
    return result


def search_via_law(uz_level: str, passport: dict) -> list:
    """
    Ищет требования ТИБ через меры Приказа ФСТЭК №21 для заданного уровня защищённости.

    Для каждой меры УЗ делает векторный поиск топ-1 в tib_requirements,
    фильтрует по критичности системы и дедуплицирует по req_id.
    """
    uz_field = UZ_FIELD.get(uz_level)
    if not uz_field:
        raise ValueError(f"Неизвестный уровень защищённости: {uz_level!r}. Допустимые: {list(UZ_FIELD)}")

    criticality = passport.get("criticality", "").upper()
    appl_field  = CRITICALITY_FIELD.get(criticality)
    if not appl_field:
        raise ValueError(f"Неизвестная критичность: {criticality!r}. Допустимые: {list(CRITICALITY_FIELD)}")

    law_reqs, offset = [], None
    while True:
        hits, offset = _get_qdrant().scroll(
            collection_name="law_requirements",
            scroll_filter=Filter(must=[FieldCondition(key=uz_field, match=MatchValue(value=True))]),
            limit=100,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        law_reqs.extend(hits)
        if offset is None:
            break

    print(f"[DEBUG] search_via_law: uz_level={uz_level!r}, найдено мер={len(law_reqs)}", file=sys.stderr)

    if law_reqs:
        first_lp = law_reqs[0].payload
        print(f"[DEBUG]   Первая мера: code={first_lp.get('code')!r}, description={first_lp.get('description', '')[:80]!r}", file=sys.stderr)

    merged: dict[str, dict] = {}

    try:
        for law_req in law_reqs:
            lp           = law_req.payload
            measure_code = lp.get("code", "")
            req_text     = lp.get("description", lp.get("req_text", ""))
            vector       = law_req.vector
            if not req_text or not vector:
                continue

            tib_hits = _get_qdrant().query_points(
                "tib_requirements",
                query=vector,
                limit=2,
                with_payload=True,
            ).points

            for h in [h for h in tib_hits if h.score >= 0.6]:
                p   = h.payload
                rid = p.get("req_id")
                if not rid or not _appl_ok(p, appl_field):
                    continue

                source = {"type": "fstec21", "score": round(h.score, 4), "details": measure_code}

                if rid in merged:
                    existing = {(s.get("type"), s.get("details")) for s in merged[rid]["sources"]}
                    if ("fstec21", measure_code) not in existing:
                        merged[rid]["sources"].append(source)
                    merged[rid]["_score"] = max(merged[rid]["_score"], h.score)
                else:
                    merged[rid] = {
                        "req_id":       rid,
                        "req_text":     p.get("req_text", ""),
                        "section_code": p.get("section_code", ""),
                        "section_name": p.get("section_name", ""),
                        "appl_css":     p.get("appl_css"),
                        "appl_mcss":    p.get("appl_mcss"),
                        "appl_lcss":    p.get("appl_lcss"),
                        "_score":       h.score,
                        "sources":      [source],
                    }
    except Exception as exc:
        print(f"[DEBUG] search_via_law: исключение в цикле: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise

    result = [
        {
            "req_id":       e["req_id"],
            "req_text":     e["req_text"],
            "section_code": e["section_code"],
            "section_name": e["section_name"],
            "appl_css":     e["appl_css"],
            "appl_mcss":    e["appl_mcss"],
            "appl_lcss":    e["appl_lcss"],
            "sources":      e["sources"],
        }
        for e in merged.values()
    ]
    result.sort(key=lambda x: max(s["score"] for s in x["sources"]), reverse=True)
    return result


def _load_passport_vectors(system_name: str) -> list:
    """Загружает все точки системы из коллекции passport_elements с векторами."""
    results, offset = [], None
    while True:
        hits, offset = _get_qdrant().scroll(
            collection_name="passport_elements",
            scroll_filter=Filter(must=[
                FieldCondition(key="system_name", match=MatchValue(value=system_name))
            ]),
            limit=200,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        results.extend(hits)
        if offset is None:
            break
    return results


def search_via_passport_elements(passport: dict) -> list:
    """
    Ищет требования ТИБ по элементам паспорта: ролям, каналам доступа,
    компонентам и потокам.

    Использует предзагруженные векторы из коллекции passport_elements.
    Fallback: если для системы нет записей — эмбеддинги через _embed.
    """
    criticality = passport.get("criticality", "").upper()
    appl_field  = CRITICALITY_FIELD.get(criticality)
    if not appl_field:
        raise ValueError(f"Неизвестная критичность: {criticality!r}. Допустимые: {list(CRITICALITY_FIELD)}")

    system_name = passport.get("system_name", "")

    # Пробуем загрузить предзагруженные векторы
    preloaded = []
    try:
        preloaded = _load_passport_vectors(system_name)
    except Exception as exc:
        print(f"[DEBUG] passport_elements: ошибка загрузки ({type(exc).__name__}: {exc})", file=sys.stderr)

    print(f"[DEBUG] search_via_passport_elements: system={system_name!r}, preloaded={len(preloaded)}", file=sys.stderr)

    merged: dict[str, dict] = {}

    if preloaded:
        # Основной путь: используем готовые векторы из passport_elements
        for pt in preloaded:
            vector = pt.vector
            if not vector:
                continue
            p         = pt.payload
            elem_type = p.get("type", "unknown")
            elem_name = p.get("name") or p.get("description", "")[:60]
            details   = f"{elem_type}:{elem_name}"

            tib_hits = _get_qdrant().query_points(
                "tib_requirements",
                query=vector,
                limit=5,
                with_payload=True,
            ).points

            for h in tib_hits:
                if h.score < 0.5:
                    continue
                hp  = h.payload
                rid = hp.get("req_id")
                if not rid or not _appl_ok(hp, appl_field):
                    continue

                source = {"type": "passport_element", "score": round(h.score, 4), "details": details}

                if rid in merged:
                    existing = {s.get("details") for s in merged[rid]["sources"]}
                    if details not in existing:
                        merged[rid]["sources"].append(source)
                    merged[rid]["_score"] = max(merged[rid]["_score"], h.score)
                else:
                    merged[rid] = {
                        "req_id":       rid,
                        "req_text":     hp.get("req_text", ""),
                        "section_code": hp.get("section_code", ""),
                        "section_name": hp.get("section_name", ""),
                        "appl_css":     hp.get("appl_css"),
                        "appl_mcss":    hp.get("appl_mcss"),
                        "appl_lcss":    hp.get("appl_lcss"),
                        "_score":       h.score,
                        "sources":      [source],
                    }
    else:
        # Fallback: строим запросы и получаем эмбеддинги через OpenAI
        print("[DEBUG] search_via_passport_elements: fallback через _embed", file=sys.stderr)
        queries: list[tuple[str, str, str]] = []

        for comp in passport.get("components", []):
            parts = [comp.get("Прикладное ПО") or comp.get("Тип компонента", ""), comp.get("Описание", "")]
            text  = " ".join(p for p in parts if p).strip()
            name  = (comp.get("Прикладное ПО") or comp.get("Тип компонента", ""))[:60]
            if text:
                queries.append((text, "component", name or text[:60]))

        for role in passport.get("roles", []):
            text = role.get("Описание", "").strip()
            name = role.get("Роль", "").strip()
            if text:
                queries.append((text, "role", name or text[:60]))

        for ch in passport.get("access_channels", []):
            parts = [ch.get("Наименование", ""), ch.get("Описание", ""), ch.get("Способ защиты канала", "")]
            text  = " ".join(p for p in parts if p).strip()
            name  = ch.get("Наименование", "").strip()
            if text:
                queries.append((text, "channel", name or text[:60]))

        for sc in passport.get("integration_scenarios", []):
            parts = [sc.get("Название", ""), sc.get("Описание", "")]
            text  = " ".join(p for p in parts if p).strip()
            name  = sc.get("Название", "").strip()
            if text:
                queries.append((text, "scenario", name or text[:60]))

        for flow in passport.get("integration_flows", []):
            parts = [flow.get("Описание", ""), flow.get("Технологии интеграции", ""), flow.get("Средства защиты потока", "")]
            text  = " ".join(p for p in parts if p).strip()
            name  = flow.get("Описание", "")[:60].strip()
            if text:
                queries.append((text, "flow", name or text[:60]))

        for query_text, elem_type, elem_name in queries:
            vector   = _embed(query_text)
            tib_hits = _get_qdrant().query_points(
                "tib_requirements",
                query=vector,
                limit=5,
                with_payload=True,
            ).points

            details = f"{elem_type}:{elem_name}"

            for h in tib_hits:
                if h.score < 0.5:
                    continue
                p   = h.payload
                rid = p.get("req_id")
                if not rid or not _appl_ok(p, appl_field):
                    continue

                source = {"type": "passport_element", "score": round(h.score, 4), "details": details}

                if rid in merged:
                    existing = {s.get("details") for s in merged[rid]["sources"]}
                    if details not in existing:
                        merged[rid]["sources"].append(source)
                    merged[rid]["_score"] = max(merged[rid]["_score"], h.score)
                else:
                    merged[rid] = {
                        "req_id":       rid,
                        "req_text":     p.get("req_text", ""),
                        "section_code": p.get("section_code", ""),
                        "section_name": p.get("section_name", ""),
                        "appl_css":     p.get("appl_css"),
                        "appl_mcss":    p.get("appl_mcss"),
                        "appl_lcss":    p.get("appl_lcss"),
                        "_score":       h.score,
                        "sources":      [source],
                    }

    result = [
        {
            "req_id":       e["req_id"],
            "req_text":     e["req_text"],
            "section_code": e["section_code"],
            "section_name": e["section_name"],
            "appl_css":     e["appl_css"],
            "appl_mcss":    e["appl_mcss"],
            "appl_lcss":    e["appl_lcss"],
            "sources":      e["sources"],
        }
        for e in merged.values()
    ]
    result.sort(key=lambda x: max(s["score"] for s in x["sources"]), reverse=True)
    return result


def search_requirements_to_passport(passport: dict, threshold: float = 0.42) -> list:
    """
    Обратный поиск: для каждого требования ТИБ вычисляет максимальное
    cosine similarity со всеми векторами элементов паспорта и возвращает
    требования с max_similarity >= 0.45, фильтруя по критичности.
    """
    criticality = passport.get("criticality", "").upper()
    appl_field  = CRITICALITY_FIELD.get(criticality)
    if not appl_field:
        raise ValueError(f"Неизвестная критичность: {criticality!r}. Допустимые: {list(CRITICALITY_FIELD)}")

    system_name = passport.get("system_name", "")

    passport_pts = _load_passport_vectors(system_name)
    if not passport_pts:
        print(f"[DEBUG] search_requirements_to_passport: нет векторов в passport_elements для {system_name!r}", file=sys.stderr)
        return []

    passport_vecs = np.array([pt.vector for pt in passport_pts if pt.vector], dtype=np.float32)
    if passport_vecs.shape[0] == 0:
        return []

    print(f"[DEBUG] search_requirements_to_passport: {len(passport_vecs)} векторов паспорта", file=sys.stderr)

    tib_recs, offset = [], None
    while True:
        hits, offset = _get_qdrant().scroll(
            collection_name="tib_requirements",
            limit=500,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        tib_recs.extend(hits)
        if offset is None:
            break

    print(f"[DEBUG] search_requirements_to_passport: {len(tib_recs)} требований ТИБ", file=sys.stderr)

    # cosine similarity = dot product для нормализованных векторов
    norms = np.linalg.norm(passport_vecs, axis=1, keepdims=True)
    norms = np.where(norms == 0, 1, norms)
    passport_vecs_norm = passport_vecs / norms  # (P, D)

    result = []
    for rec in tib_recs:
        if not rec.vector:
            continue
        p = rec.payload
        if not _appl_ok(p, appl_field):
            continue
        rid = p.get("req_id")
        if not rid:
            continue

        tib_vec = np.array(rec.vector, dtype=np.float32)
        norm    = np.linalg.norm(tib_vec)
        if norm == 0:
            continue
        tib_vec_norm   = tib_vec / norm
        max_similarity = float((passport_vecs_norm @ tib_vec_norm).max())

        if max_similarity < threshold:
            continue

        result.append({
            "req_id":       rid,
            "req_text":     p.get("req_text", ""),
            "section_code": p.get("section_code", ""),
            "section_name": p.get("section_name", ""),
            "appl_css":     p.get("appl_css"),
            "appl_mcss":    p.get("appl_mcss"),
            "appl_lcss":    p.get("appl_lcss"),
            "sources":      [{"type": "reverse_search", "score": round(max_similarity, 4)}],
        })

    result.sort(key=lambda x: x["sources"][0]["score"], reverse=True)
    print(f"[DEBUG] search_requirements_to_passport: найдено {len(result)} требований (порог={threshold})", file=sys.stderr)
    return result


def hybrid_search(query_text: str, criticality: str, score_threshold: float = 0.4) -> list:
    """
    Гибридный поиск требований ТИБ по смыслу запроса и критичности системы.

    Объединяет векторный поиск по эмбеддингам и ключевой поиск по секциям.
    Возвращает только требования, применимые к заданному уровню критичности.
    """
    appl_field = CRITICALITY_FIELD.get(criticality.upper())
    if not appl_field:
        raise ValueError(f"Неизвестная критичность: {criticality!r}. Допустимые: {list(CRITICALITY_FIELD)}")

    # ШАГ 1 — векторный поиск
    vector = _embed(query_text)
    vector_hits = _get_qdrant().query_points(
        "tib_requirements",
        query=vector,
        limit=100,
        with_payload=True,
    ).points

    raw_count = len(vector_hits)
    max_score = max((h.score for h in vector_hits), default=0.0)
    print(f"[DEBUG] Векторный поиск: всего результатов={raw_count}, max_score={max_score:.4f}, score_threshold={score_threshold}", file=sys.stderr)

    merged: dict[str, dict] = {}

    for h in vector_hits:
        if h.score < score_threshold:
            continue
        p   = h.payload
        rid = p.get("req_id")
        if not rid:
            continue
        merged[rid] = {
            "req_id":       rid,
            "req_text":     p.get("req_text", ""),
            "section_code": p.get("section_code", ""),
            "section_name": p.get("section_name", ""),
            "appl_css":     p.get("appl_css"),
            "appl_mcss":    p.get("appl_mcss"),
            "appl_lcss":    p.get("appl_lcss"),
            "_score":       h.score,
            "sources":      [{"type": "hybrid_vector", "score": round(h.score, 4)}],
        }

    # ШАГ 2 — ключевой поиск по секциям
    section_keywords = _sections_for_query(query_text)

    for section_code, keywords in section_keywords.items():
        kw_hits, _ = _get_qdrant().scroll(
            collection_name="tib_requirements",
            scroll_filter=Filter(must=[
                FieldCondition(key="section_code", match=MatchValue(value=section_code))
            ]),
            limit=500,
            with_payload=True,
        )
        for h in kw_hits:
            p        = h.payload
            rid      = p.get("req_id")
            req_text = p.get("req_text", "")
            if not rid:
                continue
            # оставляем только если req_text содержит хотя бы одно из ключевых слов секции
            if not any(kw.lower() in req_text.lower() for kw in keywords):
                continue
            kw_source = {"type": "hybrid_keyword", "score": 0.6, "section": section_code}
            if rid in merged:
                # дедупликация по секции: не добавляем source если эта секция уже есть
                existing_sections = {s.get("section") for s in merged[rid]["sources"]}
                if section_code not in existing_sections:
                    merged[rid]["sources"].append(kw_source)
            else:
                merged[rid] = {
                    "req_id":       rid,
                    "req_text":     req_text,
                    "section_code": p.get("section_code", ""),
                    "section_name": p.get("section_name", ""),
                    "appl_css":     p.get("appl_css"),
                    "appl_mcss":    p.get("appl_mcss"),
                    "appl_lcss":    p.get("appl_lcss"),
                    "_score":       0.6,
                    "sources":      [kw_source],
                }

    # ШАГ 3 + 4 — фильтрация по критичности и финальная сборка
    result = []
    for entry in merged.values():
        if not _appl_ok(entry, appl_field):
            continue
        result.append({
            "req_id":       entry["req_id"],
            "req_text":     entry["req_text"],
            "section_code": entry["section_code"],
            "section_name": entry["section_name"],
            "appl_css":     entry["appl_css"],
            "appl_mcss":    entry["appl_mcss"],
            "appl_lcss":    entry["appl_lcss"],
            "sources":      entry["sources"],
        })

    result.sort(key=lambda x: max(s["score"] for s in x["sources"]), reverse=True)
    return result
