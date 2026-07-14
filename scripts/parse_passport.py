import os
import re
from docx import Document

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF]"
    "|[\U00002702-\U000027B0]"
    "|[\U0001F1E0-\U0001F1FF]"
    "|[\U00002500-\U00002BEF]"
    "|[\U00010000-\U0010FFFF]",
    flags=re.UNICODE,
)


def clean_text(text: str) -> str:
    return _EMOJI_RE.sub("", text).strip()


def table_to_dicts(table):
    if not table.rows:
        return []
    headers = [c.text.strip() for c in table.rows[0].cells]
    result = []
    for row in table.rows[1:]:
        cells = [clean_text(c.text) for c in row.cells]
        if all(not v for v in cells):
            continue
        result.append({h: v for h, v in zip(headers, cells)})
    return result


def find_table_by_headers(tables, required_headers, min_match=1):
    for t in tables:
        if not t.rows:
            continue
        headers = [c.text.strip() for c in t.rows[0].cells]
        matches = sum(1 for h in required_headers if any(h in hdr for hdr in headers))
        if matches >= min_match:
            return t
    return None


def normalize_header(h):
    h = re.sub(r'\s+', ' ', h).strip()
    h = re.sub(r'\s*ИСПРАВИТЬ!?\s*', '', h).strip()
    return h


def table_to_dicts_normalized(table):
    if not table.rows:
        return []
    headers = [normalize_header(c.text) for c in table.rows[0].cells]
    result = []
    for row in table.rows[1:]:
        cells = [clean_text(c.text) for c in row.cells]
        if all(not v for v in cells):
            continue
        result.append({h: v for h, v in zip(headers, cells)})
    return result


def parse_system_name(doc):
    for para in doc.paragraphs:
        if para.style.name == 'Heading 1' and para.text.strip():
            return para.text.strip()
    return ""


def parse_description(doc):
    for table in doc.tables:
        if not table.rows:
            continue
        header_cell = table.rows[0].cells[0].text.strip()
        if "Функционал системы" in header_cell or "функционал системы" in header_cell.lower():
            parts = []
            for row in table.rows[1:]:
                text = row.cells[0].text.strip()
                if text:
                    parts.append(text)
            return "\n".join(parts)
    return ""


def parse_criticality(doc):
    for table in doc.tables:
        if not table.rows:
            continue
        header_cell = table.rows[0].cells[0].text.strip()
        if "Класс критичности" in header_cell:
            for row in table.rows[1:]:
                text = row.cells[0].text.strip()
                m = re.search(r'\b(CSS|MCSS|LCSS)\b', text)
                if m:
                    return m.group(1)
    return ""


def parse_roles(doc):
    t = find_table_by_headers(doc.tables, ["Роль", "Описание"], min_match=2)
    return table_to_dicts(t) if t else []


def parse_access_channels(doc):
    t = find_table_by_headers(doc.tables, ["Наименование", "Тип канала", "Способ защиты"], min_match=2)
    return table_to_dicts_normalized(t) if t else []


def parse_components(doc):
    t = find_table_by_headers(doc.tables, ["Тип компонента", "Прикладное ПО"], min_match=2)
    if t:
        rows = table_to_dicts_normalized(t)
        for row in rows:
            for field in ("Прикладное ПО", "Тип компонента", "Вендор", "Описание"):
                if field in row:
                    row[field] = clean_text(row[field])
            row.setdefault("Описание", "")
        return rows
    return []


def parse_integration_flows(doc):
    t = find_table_by_headers(
        doc.tables,
        ["Источник данных", "Потребитель данных", "Технологии интеграции"],
        min_match=2
    )
    return table_to_dicts_normalized(t) if t else []


def parse_integration_scenarios(doc):
    t = find_table_by_headers(
        doc.tables,
        ["Название", "Задействованные интеграционные потоки"],
        min_match=1
    )
    return table_to_dicts_normalized(t) if t else []


def _build_enrich_prompt(system_name: str, description: str, flows: list, component: dict) -> str:
    comp_id   = component.get("ID", "")
    comp_type = component.get("Тип компонента", "")
    comp_name = component.get("Прикладное ПО", "")
    vendor    = component.get("Вендор", "")

    related_flows = []
    for f in flows:
        src = f.get("Источник данных (поставщик)", "")
        dst = f.get("Потребитель данных", "")
        if comp_type in src or comp_type in dst or comp_name in src or comp_name in dst:
            related_flows.append(
                f"  - {f.get('Описание','')} "
                f"({src} → {dst}, {f.get('Технологии интеграции','')})"
            )

    flows_text = "\n".join(related_flows) if related_flows else "  (нет явных потоков)"

    return f"""Ты — технический аналитик. Дай краткое описание компонента информационной системы (1-2 предложения, не более 150 символов).

Система: {system_name}
Описание системы: {description[:300]}

Компонент:
  ID: {comp_id}
  Тип: {comp_type}
  Название: {comp_name}
  Вендор: {vendor}

Интеграционные потоки с участием компонента:
{flows_text}

Ответь ТОЛЬКО кратким описанием компонента на русском языке. Никаких преамбул, кавычек, маркдауна."""


def enrich_components(result: dict) -> dict:
    try:
        from openai import OpenAI
    except ImportError:
        return result

    oai = OpenAI(
        api_key=os.environ["OPENAI_API_KEY"],
    )

    system_name = result.get("system_name", "")
    description = result.get("description", "")
    flows       = result.get("integration_flows", [])
    components  = result.get("components", [])

    need_enrich = [c for c in components if not c.get("Описание", "").strip()]
    if not need_enrich:
        return result

    for comp in need_enrich:
        try:
            prompt   = _build_enrich_prompt(system_name, description, flows, comp)
            response = oai.chat.completions.create(
                model=os.environ["LLM_MODEL"],
                temperature=0,
                max_tokens=200,
                messages=[{"role": "user", "content": prompt}],
            )
            comp["Описание"] = clean_text(response.choices[0].message.content)
        except Exception:
            comp["Описание"] = ""

    return result


def parse_passport(filepath: str, enrich: bool = True) -> dict:
    doc = Document(filepath)

    result = {
        "system_name":           parse_system_name(doc),
        "criticality":           parse_criticality(doc),
        "description":           parse_description(doc),
        "roles":                 parse_roles(doc),
        "access_channels":       parse_access_channels(doc),
        "components":            parse_components(doc),
        "integration_flows":     parse_integration_flows(doc),
        "integration_scenarios": parse_integration_scenarios(doc),
    }

    if enrich:
        result = enrich_components(result)

    return result
