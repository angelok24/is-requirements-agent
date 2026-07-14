import os
import json
import sys
from openai import OpenAI
from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchAny

if sys.stderr.encoding and sys.stderr.encoding.lower() != 'utf-8':
    sys.stderr.reconfigure(encoding='utf-8')

oai = OpenAI(
    api_key=os.environ["OPENAI_API_KEY"],
)

LLM_MODEL = "gpt-4o"
MAX_TOKENS = 4000

CRITICALITY_FIELD = {"CSS": "appl_css", "MCSS": "appl_mcss", "LCSS": "appl_lcss"}

_qdrant: QdrantClient | None = None


def _get_qdrant() -> QdrantClient:
    global _qdrant
    if _qdrant is None:
        _qdrant = QdrantClient(url=os.environ.get("QDRANT_URL", "http://localhost:6333"))
    return _qdrant


def _appl_ok(payload: dict, appl_field: str) -> bool:
    return payload.get(appl_field) in ("О", "Ж")



def _parse_json(raw: str, context: str):
    """Парсит JSON из ответа LLM; при ошибке логирует в stderr и возвращает None."""
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[-1]
    if raw.endswith("```"):
        raw = raw.rsplit("```", 1)[0]
    raw = raw.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"[LLM] JSON parse error in {context}: {e}\nRaw: {raw[:300]}", file=sys.stderr)
        return None


def _parse_json_list(raw: str, context: str) -> list:
    """Парсит JSON-массив из ответа LLM; принимает как голый массив, так и {'items': [...]}."""
    data = _parse_json(raw, context)
    if data is None:
        return []
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("items", "requirements", "result", "applicable"):
            if isinstance(data.get(key), list):
                return data[key]
    print(f"[LLM] {context}: unexpected JSON shape: {type(data).__name__}", file=sys.stderr)
    return []




# ---------------------------------------------------------------------------
# ФУНКЦИЯ 1: analyze_passport
# ---------------------------------------------------------------------------

def analyze_passport(passport: dict) -> dict:
    """
    Анализирует паспорт системы через LLM.

    Возвращает dict с ключами:
      technologies, data_types, access_channels, external_integrations,
      applicable_sections, reasoning
    """
    passport_json = json.dumps(passport, ensure_ascii=False, indent=2)
    user_prompt = f"""Проанализируй паспорт системы и определи:
1. Какие технологии используются (KeyCloak, PostgreSQL, REST, gRPC, JWT, WAF и тд)
2. Какие типы данных обрабатываются (ПДн, медицинские, финансовые и тд)
3. Какие каналы доступа есть и как защищены
4. Есть ли интеграции с внешними системами

Определи применимые секции корпоративного стандарта требований ИБ из списка:
1-Аутентификация, 2-Авторизация, 3-Журналирование и аудит, 4-Защита сети,
5-Управление доступом, 6-Управление секретами, 7-Управление сессией,
8-Инфраструктурные требования, 9-Криптографическая защита,
10-Производственный процесс, 11-Обеспечение защиты данных,
12-Интеграционные взаимодействия, 13-Интеграция с системами ИБ,
14-Криптография при аутентификации

ПРАВИЛА включения секций — основывайся на назначении компонентов, а не на конкретных названиях технологий:
- Секция 1: ВСЕГДА если система выполняет аутентификацию пользователей или сервисов
- Секция 2: ВСЕГДА если в системе есть роли или разграничение прав доступа
- Секция 3: ВСЕГДА для любой системы — ведение аудита обязательно
- Секция 4: ВСЕГДА если есть средства сетевой защиты или периметр
- Секция 5: ВСЕГДА если есть управление доступом к ресурсам системы
- Секция 6: ВСЕГДА если система использует токены, сертификаты, пароли или любые секреты для аутентификации и защиты каналов
- Секция 7: ВСЕГДА если система управляет пользовательскими сессиями
- Секция 8: ТОЛЬКО если в компонентах есть инфраструктурные элементы — контейнеры, оркестраторы, веб-серверы или балансировщики нагрузки
- Секция 9: ТОЛЬКО если система сама управляет криптографическими ключами или PKI-инфраструктурой; использование TLS как библиотеки — НЕ основание
- Секция 10: ВСЕГДА для любой системы с компонентами — производственный процесс обязателен
- Секция 11: ВСЕГДА если система передаёт или хранит данные пользователей
- Секция 12: ВСЕГДА если система имеет API или интеграции с другими системами
- Секция 13: ВСЕГДА если система имеет внешние интеграции или средства сетевой защиты
- Секция 14: ТОЛЬКО если в компонентах есть выделенный сервер аутентификации или identity provider (IdP) — отдельный компонент управляющий аутентификацией; использование токенов без IdP → только 14.9, НЕ вся секция 14

Верни только JSON без markdown:
{{
  "technologies": ["KeyCloak", "PostgreSQL", ...],
  "data_types": ["медицинские данные", ...],
  "access_channels": ["REST API внутренний", ...],
  "external_integrations": ["внешний ИИ-сервис", ...],
  "applicable_sections": ["1", "2", "3", ...],
  "reasoning": "краткое обоснование выбора секций"
}}

Паспорт системы:
{passport_json}"""

    response = oai.chat.completions.create(
        model=LLM_MODEL,
        max_tokens=MAX_TOKENS,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": "Ты эксперт по информационной безопасности. Анализируешь паспорт информационной системы."},
            {"role": "user",   "content": user_prompt},
        ],
    )
    raw  = response.choices[0].message.content
    data = _parse_json(raw, "analyze_passport")
    if not isinstance(data, dict):
        return {
            "technologies": [], "data_types": [], "access_channels": [],
            "external_integrations": [], "applicable_sections": [], "reasoning": "",
        }
    return data


# ---------------------------------------------------------------------------
# ФУНКЦИЯ 2: llm_search
# ---------------------------------------------------------------------------

def llm_search(passport: dict, analysis: dict, min_confidence: int = 4, sections: list | None = None, max_per_group: int = 10, on_progress=None) -> list:
    """
    Отбирает применимые требования ТИБ через LLM.

    Разбивает applicable_sections на группы по 2 секции и делает отдельный
    вызов GPT-4o для каждой группы. Дедуплицирует результаты по req_id.

    Возвращает список в едином формате (как hybrid_search):
      {req_id, req_text, section_code, section_name, appl_css, appl_mcss, appl_lcss,
       sources: [{type: 'llm_search', score: confidence/10, reasoning: '...'}]}
    """
    criticality = passport.get("criticality", "").upper()
    appl_field  = CRITICALITY_FIELD.get(criticality)
    if not appl_field:
        print(f"[LLM] llm_search: неизвестная критичность {criticality!r}", file=sys.stderr)
        return []

    if sections is None:
        sections = [str(s) for s in analysis.get("applicable_sections", [])]
    else:
        sections = [str(s) for s in sections]
    if not sections:
        return []

    system_name  = passport.get("system_name", "")
    passport_json = json.dumps(passport, ensure_ascii=False, indent=2)
    technologies     = ", ".join(passport.get("technologies", []) or analysis.get("technologies", []))
    data_types       = ", ".join(analysis.get("data_types", []))
    ext_integrations = ", ".join(passport.get("external_integrations", []) or analysis.get("external_integrations", []))

    # Один батчевый scroll для ВСЕХ секций — до любых вызовов OpenAI,
    # чтобы не терять соединение с Qdrant когда VPN переключается под OpenAI.
    print(f"[DEBUG] llm_search: загрузка требований из Qdrant для секций {sections}", file=sys.stderr)
    all_hits, offset = [], None
    while True:
        hits, offset = _get_qdrant().scroll(
            collection_name="tib_requirements",
            scroll_filter=Filter(must=[
                FieldCondition(key="section_code", match=MatchAny(any=sections)),
            ]),
            limit=500,
            offset=offset,
            with_payload=True,
        )
        all_hits.extend(hits)
        if offset is None:
            break
    print(f"[DEBUG] llm_search: загружено {len(all_hits)} требований из Qdrant", file=sys.stderr)

    reqs_by_section: dict[str, list] = {}
    for h in all_hits:
        sc = str(h.payload.get("section_code", ""))
        reqs_by_section.setdefault(sc, []).append(h)

    # Большие секции (> 15 требований) идут отдельным вызовом, остальные попарно
    large_sections = {s for s in sections if len(reqs_by_section.get(s, [])) > 10}
    small_sections = [s for s in sections if s not in large_sections]
    groups: list[list[str]] = (
        [[s] for s in sections if s in large_sections]
        + [small_sections[i:i + 2] for i in range(0, len(small_sections), 2)]
    )
    print(f"[DEBUG] llm_search: large={sorted(large_sections)}, групп={len(groups)}", file=sys.stderr)

    merged: dict[str, dict] = {}

    for i, group in enumerate(groups):
        if on_progress:
            on_progress({"step": "llm_batch", "batch": i + 1, "total": len(groups)})
        group_reqs = []
        for sec in group:
            group_reqs.extend(reqs_by_section.get(sec, []))

        filtered = [h for h in group_reqs if _appl_ok(h.payload, appl_field)]
        if not filtered:
            continue

        # Имена секций из данных самих требований
        section_names = ", ".join(sorted({
            f"{h.payload.get('section_code')}-{h.payload.get('section_name', '')}"
            for h in filtered
        }))

        requirements_list = [
            {"id": h.payload.get("req_id", ""), "section": str(h.payload.get("section_code", "")), "text": h.payload.get("req_text", "")}
            for h in filtered
        ]
        requirements_xml = json.dumps(requirements_list, ensure_ascii=False, indent=2)

        complexity       = len(passport.get("components", [])) + len(passport.get("integration_flows", []))
        n_components     = len(passport.get("components", []))
        n_flows          = len(passport.get("integration_flows", []))
        system_prompt    = SYSTEM_PROMPT_SMALL if complexity <= 10 else SYSTEM_PROMPT_EXPERT

        user_prompt = f"""Ты эксперт по ИБ. Для системы {system_name} с критичностью {criticality} оцени применимость требований секций {section_names}.

{"" if complexity <= 10 else f"Характеристики системы: complexity={complexity} (компонентов={n_components}, интеграционных потоков={n_flows})."}

Технологии системы: {technologies}
Типы данных: {data_types}
Внешние интеграции: {ext_integrations}

Эти технологии И СРЕДСТВА ЗАЩИТЫ напрямую определяют применимость требований.

Паспорт:
{passport_json}

Включай требование ТОЛЬКО если оно прямо применимо к данной системе на основе конкретных фактов из паспорта.
Задай себе вопрос: есть ли в паспорте конкретное подтверждение что это требование нужно?
Если ответ "да, потому что в паспорте есть [конкретная технология/данные/канал]" — включай.
Для систем обрабатывающих медицинские или персональные данные — включай требования по защите данных (секция 11) широко.
Для систем с API интеграциями — включай требования секции 12 широко.

Верни ВСЕ применимые требования с confidence >= 4, без ограничения на количество. JSON без markdown:
[
  {{
    "req_id": "1.1",
    "applicable": true,
    "confidence": 8,
    "reasoning": "конкретная причина из паспорта"
  }}
]

Требования для оценки:
{requirements_xml}"""

        if group == groups[0]:
            print(f"[DEBUG][PROMPT] llm_search первая группа {group}:\n{user_prompt}", file=sys.stderr)

        print(f"[DEBUG] system prompt первые 50 символов: {system_prompt[:50]}", file=sys.stderr)
        response = oai.chat.completions.create(
            model=LLM_MODEL,
            max_tokens=MAX_TOKENS,
            temperature=0,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_prompt},
            ],
        )
        raw   = response.choices[0].message.content
        items = _parse_json_list(raw, f"llm_search[{','.join(group)}]")

        all_ids      = [item.get("req_id") for item in items if item.get("applicable")]
        filtered_out = [item.get("req_id") for item in items if item.get("applicable") and item.get("confidence", 0) < min_confidence]
        print(f"[DEBUG] llm_search секции {group}: applicable={len(all_ids)}: {all_ids}", file=sys.stderr)
        if filtered_out:
            print(f"[DEBUG] llm_search секции {group}: отфильтровано confidence<{min_confidence} ({len(filtered_out)}): {filtered_out}", file=sys.stderr)

        req_index = {h.payload.get("req_id"): h.payload for h in filtered}

        for item in items:
            if not item.get("applicable"):
                continue
            confidence = item.get("confidence", 0)
            if confidence < min_confidence:
                continue
            rid = item.get("req_id")
            p   = req_index.get(rid)
            if not p:
                continue

            source = {
                "type":      "llm_search",
                "score":     round(confidence / 10, 1),
                "reasoning": item.get("reasoning", ""),
            }

            if rid in merged:
                merged[rid]["sources"].append(source)
                merged[rid]["_score"] = max(merged[rid]["_score"], confidence / 10)
            else:
                merged[rid] = {
                    "req_id":       rid,
                    "req_text":     p.get("req_text", ""),
                    "section_code": p.get("section_code", ""),
                    "section_name": p.get("section_name", ""),
                    "appl_css":     p.get("appl_css"),
                    "appl_mcss":    p.get("appl_mcss"),
                    "appl_lcss":    p.get("appl_lcss"),
                    "_score":       confidence / 10,
                    "sources":      [source],
                }

    return [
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


# ---------------------------------------------------------------------------
# ФУНКЦИЯ 3: llm_suggest
# ---------------------------------------------------------------------------

def llm_suggest(passport: dict, final_requirements: list) -> list:
    """
    Предлагает 3-7 недостающих требований ИБ на основе паспорта и уже подобранных требований.

    Возвращает список dict с ключами: title, description, reasoning, category.
    """
    passport_json    = json.dumps(passport, ensure_ascii=False, indent=2)
    existing_summary = "\n".join(
        f"- [{r['req_id']}] {r['req_text'][:100]}" for r in final_requirements
    )

    user_prompt = f"""Система: {passport.get('system_name', '')}, критичность: {passport.get('criticality', '')}

Паспорт системы:
{passport_json}

Уже подобранные требования ИБ (краткий список):
{existing_summary}

Проанализируй систему и предложи 3-7 НЕДОСТАЮЩИХ требований безопасности которых нет в списке выше но которые важны для данной системы. Учитывай специфику: технологии, данные, архитектуру, интеграции.

Верни только JSON без markdown:
[
  {{
    "title": "краткое название",
    "description": "полная формулировка требования",
    "reasoning": "почему важно именно для данной системы",
    "category": "название категории ИБ"
  }}
]"""

    response = oai.chat.completions.create(
        model=LLM_MODEL,
        max_tokens=MAX_TOKENS,
        temperature=0,
        messages=[
            {"role": "system", "content": "Ты эксперт по информационной безопасности с опытом проектирования систем защиты."},
            {"role": "user",   "content": user_prompt},
        ],
    )
    raw = response.choices[0].message.content
    return _parse_json_list(raw, "llm_suggest")


SYSTEM_PROMPT_EXPERT = """Ты — эксперт по информационной безопасности. Анализируй паспорта информационных систем и определяй применимые требования ИБ. Отвечай строго в формате JSON который указан в запросе.

[ПРИМЕР УДАЛЁН]
Здесь должен располагаться few-shot пример для обучения модели: описание системы (компоненты, технологии, каналы доступа, потоки данных) и размеченный экспертом перечень применимых требований с обоснованием выбора.
Реальные примеры содержат корпоративные данные и в публичную версию репозитория не включены.
"""

SYSTEM_PROMPT_SMALL = """Ты эксперт по ИБ. Анализируешь небольшую систему (complexity <= 10).

[ПРИМЕР УДАЛЁН]
Здесь должен располагаться few-shot пример для обучения модели: описание системы (компоненты, технологии, каналы доступа, потоки данных) и размеченный экспертом перечень применимых требований с обоснованием выбора.
Реальные примеры содержат корпоративные данные и в публичную версию репозитория не включены.
"""
