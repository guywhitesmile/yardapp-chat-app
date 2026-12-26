"""Field definitions for the structured chat categories beyond the first four. One source for the form, validation, message text and horse record."""
FEET = ["N/F", "O/F", "N/H", "O/H", "Both front", "Both hind", "All four"]

FORMS = {
    "vet_board": {"label": "Vet Board", "section": "veterinary", "aliases": ["vet", "vets", "vet list", "board", "bloods", "x-ray", "xray", "scope", "vaccination", "jab", "antibiotics", "injection", "sedation", "sedate", "duphalyte", "tracheal wash", "tw"],
                  "fields": [
                      {"k": "procedure", "label": "Procedure / treatment", "kind": "chips", "req": True, "options": ["Stomach scope", "Bloods", "X-ray", "Vaccination", "Antibiotics", "Injection", "Sedation", "Duphalyte", "Tracheal wash",
                                                                                                    "Xray back", "Treat back", "Xray + treat back", "Scope", "Heamo - 1 Litre", "Heamo + Duphalyte",
                                                                                                    "Duphalyte - 500ml", "Duphalyte - 1 Litre", "Duphalyte 1 Litre + Heamo", "Cartrophen", "Other"]},
                      {"k": "xray_of", "label": "What to X-ray", "placeholder": "What do you want to xray?", "kind": "text", "main": True, "show": {"procedure": ["X-ray"]}},
                      {"k": "status", "label": "Status", "kind": "chips", "req": True, "default": "Requested", "advanced": True, "options": ["Requested", "Completed"]},
                      {"k": "details", "label": "Findings or treatment details", "kind": "text"},
                      {"k": "date", "label": "Date", "kind": "date", "req": True}]},
    "trot_up": {"label": "Trot-up", "section": "health", "aliases": ["trot", "trot up", "trotup", "sound", "lame", "lameness", "jog"],
                "fields": [
                    {"k": "mode", "label": "", "kind": "chips", "req": True, "default": "Instruction", "quiet": ["Instruction"], "options": ["Instruction", "Result"]},
                    {"k": "when", "label": "When", "kind": "chips", "show": {"mode": ["Instruction"]}, "options": ["Morning", "Before lunch", "After lunch", "Specific time", "Not specified"]},
                    {"k": "time", "label": "Time", "kind": "text", "show": {"when": ["Specific time"]}},
                    {"k": "result", "label": "Result", "kind": "chips", "req": True, "show": {"mode": ["Result"]}, "options": ["Sound", "Not sound", "Query", "Other observation"]},
                    {"k": "date", "label": "Date", "kind": "date", "req": True}]},
    "weights": {"label": "Weights", "section": "health", "aliases": ["weight", "weigh", "weighed", "kg", "scales"],
                "fields": [
                    {"k": "mode", "label": "", "kind": "chips", "req": True, "default": "Record weight", "options": ["Request weights", "Record weight"]},
                    {"k": "kg", "label": "Weight (kg)", "kind": "number", "req": True, "min": 200, "max": 800, "show": {"mode": ["Record weight"]}},
                    {"k": "date", "label": "Date", "kind": "date", "req": True}]},
    "bandages": {"label": "Bandages / Poultices", "section": "health", "aliases": ["bandage", "poultice", "dressing", "dressings", "honey", "vet wrap", "vetwrap", "cold hose", "hosing", "wrap", "leg"],
                 "fields": [
                     {"k": "type", "label": "Type", "kind": "chips", "req": True, "options": ["Bandage", "Honey bandage", "Poultice", "Vet wrap", "Dressing", "Cold hosing", "Other"]},
                     {"k": "location", "label": "Where", "kind": "chips", "options": FEET + ["Other"]},
                     {"k": "when", "label": "When", "kind": "chips", "options": ["Riding out", "In stable", "After exercise", "Other"]},
                     # not asked (kept for older entries): the day is the day it is posted (Dailies shows it that day), a new instruction by default
                     {"k": "frequency", "label": "Frequency", "kind": "text", "hidden": True},
                     {"k": "start", "label": "Start date", "kind": "date", "req": True, "hidden": True},
                     {"k": "last", "label": "Last day", "kind": "date", "after": "start", "hidden": True},
                     {"k": "status", "label": "Status", "kind": "chips", "req": True, "default": "Instruction", "advanced": True, "hidden": True, "options": ["Instruction", "Applied", "Changed", "Removed", "Stopped"]}]},
    "stomach_scope": {"label": "Stomach Scope", "section": "veterinary", "aliases": ["scope", "scoped", "gastroscopy", "ulcers", "ulcer", "gastric", "sq", "gl"],
                      "fields": [
                          {"k": "mode", "label": "Recording a result instead", "kind": "chips", "req": True, "default": "Request scope", "advanced": True, "options": ["Request scope", "Record result"]},
                          {"k": "result", "label": "Result", "kind": "chips", "req": True, "show": {"mode": ["Record result"]}, "options": ["Clear", "No ulcers", "Ulcers reported", "Other findings", "Result pending"]},
                          {"k": "sq", "label": "Squamous (SQ) grade, if reported", "kind": "text", "show": {"mode": ["Record result"]}},
                          {"k": "gl", "label": "Glandular (GL) findings or grade", "kind": "text", "show": {"mode": ["Record result"]}},
                          {"k": "date", "label": "Date", "kind": "date", "req": True}]},
    "other_medication": {"label": "Other Medication", "section": "medication", "aliases": ["medication", "meds", "drug", "bute", "danilon", "omeprazole", "gastrogard", "sucralfate", "antibiotic", "wormer", "worming", "supplement"],
                         "fields": [
                             {"k": "product", "label": "Medication", "kind": "product", "req": True},
                             {"k": "start", "label": "Start date", "kind": "date", "req": True},
                             {"k": "last", "label": "Last day", "kind": "date", "after": "start"},
                             {"k": "dose", "label": "Dose and unit", "kind": "text"},
                             {"k": "frequency", "label": "Frequency", "kind": "text"},
                             {"k": "status", "label": "Status", "kind": "chips", "req": True, "default": "Instructed", "advanced": True, "options": ["Instructed", "Started", "Given", "Finished", "On hold", "Stopped"]}]},
    "clipping": {"label": "Clipping", "section": "care", "aliases": ["clip", "clipped", "clipper", "clippers", "hunter clip", "trace", "full clip"],
                 "fields": [
                     {"k": "status", "label": "Status", "kind": "chips", "req": True, "default": "Needs clipping", "advanced": True, "options": ["Needs clipping", "Clipped", "Postponed", "Cancelled"]},
                     {"k": "clip", "label": "Clip type", "kind": "chips", "main": True, "options": ["Full", "Hunter", "Blanket", "Trace", "Bib", "Legs", "Head", "Other"]},
                     {"k": "sedation", "label": "Sedation", "kind": "chips", "options": ["Required", "May Require", "Not Required"],
                      "legacy": ["Not specified", "Not required as reported", "Required as reported", "May require", "Administered as reported"]},  # older entries stay editable
                     {"k": "date", "label": "Date", "kind": "date", "req": True}]},
    "farrier": {"label": "Farrier / Feet", "section": "care", "aliases": ["farrier", "shoe", "shoes", "shod", "feet", "foot", "hoof", "lost shoe", "trim", "nails", "blacksmith", "plates"],
                "fields": [
                    {"k": "activity", "label": "Activity", "kind": "chips", "req": True, "options": ["Full set", "Front shoes", "Hind shoes", "Replace shoe", "Lost shoe", "Trim", "Remove shoes", "Remove nails", "Feet check", "Other"]},
                    {"k": "feet", "label": "Which feet", "kind": "chips", "options": FEET},
                    {"k": "status", "label": "Status", "kind": "chips", "req": True, "default": "Requested", "advanced": True, "options": ["Requested", "Completed", "Observed", "Postponed", "Cancelled"]},
                    {"k": "date", "label": "Date", "kind": "date", "req": True}]},
    # chiropractor and physio share the professional-visit pattern (Dailies, own portal, horse history); their histories stay distinct
    "chiropractor": {"label": "Chiropractor", "section": "care", "aliases": ["chiro", "chiropractor", "chiropractic", "back man", "back"],
                     "fields": [
                         {"k": "status", "label": "Status", "kind": "chips", "req": True, "default": "Requested", "advanced": True, "options": ["Requested", "Completed", "Postponed", "Cancelled"]},
                         {"k": "date", "label": "Visit date", "kind": "date", "req": True}]},
    "physio": {"label": "Physio", "section": "care", "aliases": ["physio", "physiotherapy", "physiotherapist", "massage"],
               "fields": [
                   {"k": "status", "label": "Status", "kind": "chips", "req": True, "default": "Requested", "advanced": True, "options": ["Requested", "Completed", "Postponed", "Cancelled"]},
                   {"k": "date", "label": "Visit date", "kind": "date", "req": True}]},

}

# How each answer reads in the horse record: an instruction, an observation/result, or something reported as done. Never inferred.
INSTRUCTION = {"Requested", "Instruction", "Request weights", "Request scope", "Instructed", "Needs clipping"}
DONE = {"Completed", "Applied", "Changed", "Removed", "Given", "Finished", "Started", "Clipped"}


def kind_of(values: dict) -> str:
    v = {str(x) for x in values.values()}
    if v & INSTRUCTION:
        return "instruction"
    if v & DONE:
        return "reported_completed"
    if v & {"Postponed", "Cancelled", "On hold", "Stopped"}:
        return "update"
    return "observation"


def visible(f: dict, vals: dict) -> bool:
    return all(vals.get(k) in opts for k, opts in (f.get("show") or {}).items())


def summary(t: str, vals: dict) -> str:
    """Compact one-line text of an entry, in field order (dates shown dd/mm)."""
    out = []
    for f in FORMS[t]["fields"]:
        v = vals.get(f["k"])
        if v in (None, "") or f.get("hidden") or not visible(f, vals) or v in f.get("quiet", []):
            continue
        if f["kind"] == "date":
            v = f"{v[8:10]}/{v[5:7]}"
            if f["k"] == "last":
                v = f"to {v}"
        elif f["kind"] == "number":
            v = f"{v:g} kg" if f["k"] == "kg" else f"{v:g}"
        elif f["k"] in ("sq", "gl"):
            v = f"{f['k'].upper()} {v}"
        elif f["k"] == "sedation":
            v = f"Sedation: {v}"
        out.append(str(v))
    return " · ".join(out)
