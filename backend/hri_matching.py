"""HRI owner matching, validation and change detection. Pure functions: no database, no network.
Copied from Knockeen Racing Colours backend/dataset.py (validated against live HRI data, 2026-12).
"""
import base64
import binascii
import hashlib
import re
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
ACTIVE = "Racing Active"  # HRI "Status" display value. "RacingStatus" is only a short code, e.g. "ra".
MIN_RETAINED_FRACTION = 0.5  # refuse to publish if the new dataset has under half the previous horses
class DatasetError(Exception):
    """Validation failure: the dataset must not be published."""
def norm(value) -> str:
    """Exact-match normaliser: collapse whitespace + casefold. Deliberately NOT fuzzy."""
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()
def decode_png(b64: str) -> tuple[str, str]:
    """Validate a Base64 PNG (RacingColourImage); return (clean_b64, sha256)."""
    data = b64.split(",", 1)[1] if b64.startswith("data:") else b64
    data = re.sub(r"\s+", "", data)
    try:
        raw = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        raise DatasetError("A racing colours image is not valid Base64 data")
    if not raw.startswith(PNG_MAGIC):
        raise DatasetError("A racing colours image is not a PNG")
    return data, hashlib.sha256(raw).hexdigest()
def _horse(name, owner, racing_status, status, hri_id, verified, description, image_hash, reason, owner_account=None, owner_reason=None):
    return {
        "key": norm(name), "name": name.strip(), "owner": (owner or "").strip(),
        # owner identity is verified on its own: an owner can be matched even when no racing colours are registered
        "owner_account": owner_account, "owner_verified": bool(owner_account), "owner_review_reason": None if owner_account else owner_reason,
        "racing_status": (racing_status or "").strip(), "status": (status or "").strip(),
        "hri_id": hri_id, "verified": verified,
        "description": description if verified else "", "image_hash": image_hash if verified else None,
        "review_reason": None if verified else reason,
    }
def _dedupe_keys(horses: list[dict]) -> None:
    seen = set()
    for h in horses:
        if h["key"] in seen:
            if not h["hri_id"]:
                raise DatasetError(f"Duplicate horse name: {h['name']}")
            h["key"] = f"{h['key']}#{h['hri_id']}"
        seen.add(h["key"])
def _owner_index(owner_rows):
    owners, by_name = {}, {}
    for o in owner_rows:
        acct = str(o.get("AccountNumber") or "").strip()
        if not acct:
            raise DatasetError("An owner record is missing AccountNumber")
        if acct in owners:
            raise DatasetError("Duplicate owner account in HRI data")
        owners[acct] = o
        for n in {norm(o.get("UniqueName")), norm(o.get("DisplayName"))} - {""}:
            by_name.setdefault(n, set()).add(acct)
    return owners, by_name
def test_id_reliability(horse_rows, owners, by_name) -> dict:
    """OwnerAccountID is trusted only if every ID hit agrees with an exact unique name match.
    Observed on live HRI data: OwnerAccountID never equals AccountNumber -> name matching is used."""
    with_id = [h for h in horse_rows if str(h.get("OwnerAccountID") or "").strip()]
    hits = [h for h in with_id if str(h["OwnerAccountID"]).strip() in owners]
    agree = conflict = 0
    for h in hits:
        named = by_name.get(norm(h.get("Owner")), set())
        if len(named) == 1:
            if str(h["OwnerAccountID"]).strip() in named:
                agree += 1
            else:
                conflict += 1
    reliable = bool(hits) and conflict == 0 and agree >= 0.9 * len(hits)
    return {"horses_with_owner_id": len(with_id), "id_found_in_owners": len(hits),
            "id_agrees_with_name": agree, "id_conflicts_with_name": conflict, "reliable": reliable}
def _match_owner(h, owners, by_name, use_ids):
    named = by_name.get(norm(h.get("Owner")), set())
    oid = str(h.get("OwnerAccountID") or "").strip()
    if use_ids and oid in owners:
        if len(named) == 1 and oid not in named:
            return None, "Owner account and owner name point to different owners"
        return oid, None
    if len(named) == 1:
        return next(iter(named)), None
    if len(named) > 1:
        return None, "Owner name matches more than one HRI owner"
    return None, "No exact match for this owner in HRI authority-to-act list"
def build_from_hri(horse_rows, owner_rows) -> tuple[list, dict, dict]:
    """Validate raw HRI rows and match horses to owners' colours.
    Returns (horses, images{sha256: b64}, matching_report). Unmatched horses get verified=False and no colours."""
    if not isinstance(horse_rows, list) or not horse_rows:
        raise DatasetError("No horses returned by HRI")
    if not isinstance(owner_rows, list) or not owner_rows:
        raise DatasetError("No owners returned by HRI")
    owners, by_name = _owner_index(owner_rows)
    report = test_id_reliability(horse_rows, owners, by_name)
    use_ids = report["reliable"]
    report["match_method"] = "OwnerAccountID = AccountNumber" if use_ids else "unique exact owner name"
    images, horses, seen_ids = {}, [], set()
    for h in horse_rows:
        hid, name = str(h.get("HorseInTrainingID") or "").strip(), str(h.get("HorseName") or "").strip()
        if not hid or not name:
            raise DatasetError("A horse record is missing HorseInTrainingID or HorseName")
        if hid in seen_ids:
            raise DatasetError("Duplicate HorseInTrainingID in HRI data")
        seen_ids.add(hid)
        acct, reason = _match_owner(h, owners, by_name, use_ids)
        owner_reason = reason
        verified, desc, image_hash = False, "", None
        if acct:
            o = owners[acct]
            desc = str(o.get("RacingColourDescription") or "").strip()
            if o.get("RacingColourImage") and desc:
                clean, image_hash = decode_png(o["RacingColourImage"])
                images[image_hash] = clean
                verified = True
            else:
                reason = "Matched owner has no registered racing colours"
        # HRI "Status" holds the display value (e.g. "Racing Active"); "RacingStatus" is a short code (e.g. "ra").
        horses.append(_horse(name, h.get("Owner"), h.get("Status"), h.get("RacingStatus"), hid,
                             verified, desc, image_hash, reason, acct, owner_reason))
    _dedupe_keys(horses)
    report["format"] = "hri"
    return horses, images, report
def check_publishable(horses: list[dict], previous_total: int) -> None:
    """Final gate before replacing the live dataset."""
    if not any(h["racing_status"] == ACTIVE for h in horses):
        raise DatasetError("No racing-active horses in the new dataset")
    if previous_total and len(horses) < previous_total * MIN_RETAINED_FRACTION:
        raise DatasetError(f"New dataset has {len(horses)} horses vs {previous_total} before; refusing a possibly partial dataset")
def diff_horses(prev: list[dict], new: list[dict]) -> list[dict]:
    """New horses, horses no longer in care, ownership / racing status / colours image / description changes."""
    old = {h["key"]: h for h in prev}
    cur = {h["key"]: h for h in new}
    out = []
    def add(kind, h, before=None, after=None):
        out.append({"type": kind, "horse": h["name"], "before": before, "after": after})
    for k, h in cur.items():
        p = old.get(k)
        if not p:
            add("New horse", h, None, h["owner"])
            continue
        if norm(p["owner"]) != norm(h["owner"]):
            add("Ownership change", h, p["owner"], h["owner"])
        if p["racing_status"] != h["racing_status"]:
            add("Racing status change", h, p["racing_status"], h["racing_status"])
        if p["image_hash"] != h["image_hash"] and p["verified"] and h["verified"]:
            add("Racing colours image change", h)
        if p["description"] != h["description"] and p["verified"] and h["verified"]:
            add("Racing colours description change", h, p["description"], h["description"])
        if p["verified"] != h["verified"]:
            add("Colours verification change", h, "Verified" if p["verified"] else "Not verified",
                "Verified" if h["verified"] else "Not verified")
    for k, p in old.items():
        if k not in cur:
            add("No longer in care", p, p["owner"], None)
    return out
