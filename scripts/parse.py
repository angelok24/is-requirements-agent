import re
import json
import argparse
from pathlib import Path
from docx import Document

_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF]"   # Misc symbols, emoticons, transport, etc.
    "|[\U00002702-\U000027B0]"  # Dingbats
    "|[\U0001F1E0-\U0001F1FF]"  # Flags
    "|[\U00002500-\U00002BEF]"  # CJK / box drawing / misc technical
    "|[\U00010000-\U0010FFFF]", # Supplementary planes
    flags=re.UNICODE,
)


def clean_text(text: str) -> str:
    """Убирает все unicode эмодзи из строки."""
    return _EMOJI_RE.sub("", text).strip()


NOISE_SECTIONS = {
    "термины и определения", "термины и сокращения", "сокращения",
    "ссылочные документы", "цель документа", "область применения",
    "общие положения", "требования конфигурирования механизмов безопасности",
}
CRITICALITY_CLASSES = ["CSS", "MCSS", "LCSS"]
REQ_CODE_RE = re.compile(r'^(\d+\.\d+)[.\s]\s*(.+)$', re.DOTALL)
CONFIG_RE = re.compile(r'^#|^[a-z_][\w.-]*:|^\./[\w/.-]+|^You can |^you can |^\| ')


def is_noise_section(name):
    n = name.lower().strip()
    return any(n.startswith(noise) for noise in NOISE_SECTIONS)


def parse_section_heading(heading):
    heading = heading.strip()
    if heading.lower().startswith("правила конфигурирования"):
        return None, None
    m = re.match(r'^(\d+(?:\.\d+)?)[.\s]\s*(.+)$', heading)
    if m:
        return m.group(1), m.group(2).strip()
    return "0", heading


def is_config_noise(text):
    if '\n' in text:
        lines = text.split('\n')
        if CONFIG_RE.match(lines[0].strip()):
            return True
        if sum(1 for l in lines[1:] if re.match(r'^\s+\w[\w.-]*:', l)) >= 2:
            return True
    return bool(CONFIG_RE.match(text.strip()))


def split_paragraph(text):
    results, lines = [], [l.strip() for l in text.split('\n') if l.strip()]
    current_code, current_lines = None, []
    for line in lines:
        m = REQ_CODE_RE.match(line)
        if m:
            if current_code is not None:
                results.append((current_code, ' '.join(current_lines)))
            current_code, current_lines = m.group(1), [m.group(2).strip()]
        else:
            if current_code is not None:
                current_lines.append(line)
            else:
                results.append((None, line))
    if current_code is not None:
        results.append((current_code, ' '.join(current_lines)))
    return results


def autonumber(sections):
    for s in sections:
        counter = 1
        for req in s["requirements"]:
            if not req.get("req_code"):
                req["req_code"] = f"{s['section_code']}.{counter}"
                counter += 1


def parse_applicability(category, apply):
    result = {c: None for c in CRITICALITY_CLASSES}
    for cls in category.split("/"):
        cls = cls.strip()
        if cls in CRITICALITY_CLASSES:
            result[cls] = apply.strip() or None
    return result


def merge_applicability(existing, new):
    for cls, val in new.items():
        if val is not None:
            existing[cls] = val
    return existing


def parse_requirements_std(doc):
    req_tables = [t for t in doc.tables if len(t.columns) == 6]
    sections, table_idx = [], 0
    for para in doc.paragraphs:
        if para.style.name != 'Heading 2' or not para.text.strip():
            continue
        code, name = parse_section_heading(para.text)
        if code is None or is_noise_section(name):
            continue
        sections.append({"section_code": code, "section_name": name, "requirements": [], "_tidx": table_idx})
        table_idx += 1
    for s in sections:
        tidx = s.pop("_tidx")
        if tidx >= len(req_tables):
            continue
        req_map = {}
        for row in req_tables[tidx].rows[1:]:
            cells = [c.text.strip() for c in row.cells]
            code, text, category, apply = cells[0], cells[1], cells[2], cells[3]
            if not code or not text:
                continue
            appl = parse_applicability(category, apply)
            text = clean_text(text)
            if code in req_map:
                merge_applicability(req_map[code]["applicability"], appl)
            else:
                req_map[code] = {"req_code": code, "req_text": text, "applicability": appl}
        s["requirements"] = list(req_map.values())
    return sections


def parse_component(doc):
    sections, current, past_toc, last_req, section_numbered = [], None, False, None, None

    def new_section(code, name):
        nonlocal current, last_req, section_numbered
        current = {"section_code": code, "section_name": name, "requirements": []}
        sections.append(current)
        last_req = section_numbered = None

    def reset():
        nonlocal current, last_req, section_numbered
        current = last_req = section_numbered = None

    for para in doc.paragraphs:
        style, text = para.style.name, clean_text(para.text)
        if not text:
            continue
        if style in ('Heading 2', 'Heading 3'):
            past_toc = True
            code, name = parse_section_heading(text)
            reset() if (code is None or is_noise_section(name)) else new_section(code, name)
            continue
        if not past_toc or current is None or style not in ('Normal (Web)', 'Normal'):
            continue
        if is_config_noise(text):
            continue
        for code, req_text in split_paragraph(text):
            req_text = clean_text(req_text)
            if section_numbered is None:
                section_numbered = (code is not None)
            if code is not None:
                req = {"req_code": code, "req_text": req_text}
                current["requirements"].append(req)
                last_req = req
            elif section_numbered:
                if last_req is not None:
                    last_req["req_text"] += " " + req_text
            else:
                req = {"req_code": "", "req_text": req_text}
                current["requirements"].append(req)
                last_req = req
    return sections


def parse(filepath, doc_type, doc_target):
    doc = Document(filepath)
    sections = parse_requirements_std(doc) if doc_target == "АС" else parse_component(doc)
    autonumber(sections)
    return {"doc_type": doc_type, "doc_target": doc_target, "source_file": Path(filepath).name, "sections": sections}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("file")
    p.add_argument("--type", required=True, choices=["ТИБ", "СКБ"])
    p.add_argument("--target", required=True)
    p.add_argument("--output")
    args = p.parse_args()
    result = parse(args.file, args.type, args.target)
    out = args.output or Path(args.file).with_suffix(".json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    total = sum(len(s["requirements"]) for s in result["sections"])
    print(f"✓ {args.target}: {len(result['sections'])} секций, {total} требований → {out}")

if __name__ == "__main__":
    main()
