def aggregate(results_list: list) -> list:
    merged: dict[str, dict] = {}

    for results in results_list:
        for req in results:
            rid = req.get("req_id")
            if not rid:
                continue

            if rid not in merged:
                merged[rid] = {
                    "req_id":       rid,
                    "req_text":     req.get("req_text", ""),
                    "section_code": req.get("section_code", ""),
                    "section_name": req.get("section_name", ""),
                    "appl_css":     req.get("appl_css"),
                    "appl_mcss":    req.get("appl_mcss"),
                    "appl_lcss":    req.get("appl_lcss"),
                    "sources":      [],
                    "_score":       0.0,
                }

            entry = merged[rid]

            for src in req.get("sources", []):
                src_type    = src.get("type")
                src_details = src.get("details")
                already     = any(
                    s.get("type") == src_type and s.get("details") == src_details
                    for s in entry["sources"]
                )
                if not already:
                    entry["sources"].append(src)

                src_score = src.get("score", 0.0)
                if src_score > entry["_score"]:
                    entry["_score"] = src_score

    result = []
    for entry in merged.values():
        score     = entry["_score"]
        hit_count = len(entry["sources"])

        has_confident_llm = any(
            s.get("type") == "llm_search" and s.get("score", 0.0) >= 0.7
            for s in entry["sources"]
        )

        if hit_count >= 2 or has_confident_llm:
            confidence_level = 1
        elif score >= 0.6:
            confidence_level = 2
        else:
            confidence_level = 3

        result.append({
            "req_id":           entry["req_id"],
            "req_text":         entry["req_text"],
            "section_code":     entry["section_code"],
            "section_name":     entry["section_name"],
            "appl_css":         entry["appl_css"],
            "appl_mcss":        entry["appl_mcss"],
            "appl_lcss":        entry["appl_lcss"],
            "sources":          entry["sources"],
            "hit_count":        hit_count,
            "confidence_level": confidence_level,
        })

    result.sort(key=lambda r: (r["confidence_level"], -r["hit_count"], -max(
        s.get("score", 0.0) for s in r["sources"]
    )))
    return result
