"""Builds the FICTIONAL replay sample pack (all names, horses and events are invented). Run once:
   cd /app && python scripts/build_replay_samples.py
Produces in scripts/replay_samples/: reference_FICTIONAL.json and WhatsApp-style exports for several groups, with a photo,
a voice note (OpenAI TTS of an invented sentence), a text-layer PDF invoice, a missing attachment and a DST-ambiguous time."""
import asyncio
import io
import json
import os
import sys
import urllib.request
import zipfile

sys.path.insert(0, "/app/backend")
from dotenv import load_dotenv  # noqa: E402

load_dotenv("/app/backend/.env")
OUT = "/app/scripts/replay_samples"
PHOTO = "https://static.prod-images.emergentagent.com/jobs/5ebbb4d5-9b79-4f37-a3dd-6b1ec9b48f2a/images/4e22c1bff7f0d62687bda767ed0f06f10b59f7021d74fa42df69e8ebac5236f9.jpeg"

REFERENCE = {
    "approved_by": "FICTIONAL sample pack (developer) — not real yard data", "approved_at": "2026-12-05T00:00:00+00:00",
    "notes": "Invented horses, staff, owners and prices for testing the replay only.",
    "horses": [{"id": "fx-kq", "name": "Kilmeadan Quest", "aliases": ["Quest"]}, {"id": "fx-hd", "name": "Helvick Dancer", "aliases": ["Dancer"]},
               {"id": "fx-cw", "name": "Clonea Whisper", "aliases": []}, {"id": "fx-ct", "name": "Copper Tide", "aliases": ["Copper"]}],
    "staff": [{"whatsapp_name": "Henry dB", "name": "Henry (fictional)", "role": "trainer"},
              {"whatsapp_name": "Siobhan B", "name": "Siobhán (fictional)", "role": "barn_manager", "grants": ["horses.read_all"]},
              {"whatsapp_name": "Sean Racing", "name": "Seán (fictional)", "role": "racing_office"},
              {"whatsapp_name": "Ted Chiro", "name": "Ted (fictional chiropractor)", "role": "yard_staff"},
              {"whatsapp_name": "Aoife M", "name": "Aoife (fictional)", "role": "yard_staff"}],
    "accounts": [{"id": "fx-acc1", "name": "Fictional Owner One"}, {"id": "fx-acc2", "name": "Fictional Owner Two"}],
    "horse_owners": [{"horse_id": "fx-kq", "account_id": "fx-acc1", "share": "1", "from": "2020-01-01", "to": None},
                     {"horse_id": "fx-ct", "account_id": "fx-acc1", "share": "1", "from": "2020-01-01", "to": None},
                     {"horse_id": "fx-hd", "account_id": "fx-acc1", "share": "0.5", "from": "2020-01-01", "to": None},
                     {"horse_id": "fx-hd", "account_id": "fx-acc2", "share": "0.5", "from": "2020-01-01", "to": None}],
    "charge_rules": [{"code": "CLIP", "unit_price": "45.00", "vat_rate": "0.23", "basis": "per_service", "office_signed_off": True, "status": "active",
                      "effective_from": "2020-01-01", "effective_to": None, "version": 1},
                     {"code": "CHIRO", "unit_price": "60.00", "vat_rate": "0.23", "basis": "per_service", "office_signed_off": True, "status": "active",
                      "effective_from": "2020-01-01", "effective_to": None, "version": 1}],
}

WORK = """24/10/2026, 07:02 - Henry dB: Kilmeadan Quest to see Ted the chiropractor today. Copper Tide to be clipped Monday
24/10/2026, 07:15 - Siobhan B: temps this morning
<attached: 00000003-PHOTO-2026-10-24-07-15-02.jpg>
24/10/2026, 07:40 - Siobhan B: <attached: 00000004-AUDIO-2026-10-24-07-40-10.mp3>
24/10/2026, 08:05 - Aoife M: <Media omitted>
26/10/2026, 17:00 - Henry dB: Clonea Whisper to go on the walker tomorrow,
and keep an eye on Helvick Dancer's temperature
"""
CHIRO = """24/10/2026, 10:05 - Ted Chiro: Did Kilmeadan Quest today, back much better
"""
RACING = """24/10/2026, 12:30 - Sean Racing: Helvick Dancer declared for Punchestown Tuesday
25/10/2026, 01:30 - Sean Racing: Lorry for Punchestown booked 7am Tuesday
"""
CLIPPING = """26/10/2026, 09:00 - Siobhan B: Copper Tide clipped this morning, full clip
26/10/2026, 16:00 - Siobhan B: invoice from the clippers
<attached: 00000009-INVOICE-Clippers.pdf>
"""
ACCIDENTS = """24/10/2026, 14:00 - Aoife M: Slipped in the wash bay, bruised knee, fine to work
"""


def pdf_invoice() -> bytes:
    lines = ["FICTIONAL Clippers Ltd", "Invoice FX-1001   Date 2026-10-26", "Currency EUR",
             "Full clip - Copper Tide - service date 2026-10-26 - qty 1 - net 45.00 - VAT 10.35 - gross 55.35",
             "Invoice net 45.00  VAT 10.35  gross 55.35"]
    text = "BT /F1 11 Tf 40 780 Td 14 TL " + " ".join(f"({l}) Tj T*" for l in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(text)} >>\nstream\n{text}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        offs.append(out.tell())
        out.write(f"{i} 0 obj\n{o}\nendobj\n".encode())
    x = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + "".join(f"{o:010d} 00000 n \n" for o in offs).encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode())
    return out.getvalue()


async def voice() -> bytes:
    from emergentintegrations.llm.openai import OpenAITextToSpeech
    return await OpenAITextToSpeech(api_key=os.environ["EMERGENT_LLM_KEY"]).generate_speech(
        text="Helvick Dancer was a bit stiff coming out this morning, walked him off and he's fine now.", model="tts-1", voice="alloy")


def zipit(name, chat, files):
    with zipfile.ZipFile(f"{OUT}/{name}", "w") as z:
        z.writestr("_chat.txt", chat)
        for fn, data in files.items():
            z.writestr(fn, data)


async def main():
    json.dump(REFERENCE, open(f"{OUT}/reference_FICTIONAL.json", "w"), indent=1, ensure_ascii=False)
    photo = urllib.request.urlopen(PHOTO).read()
    zipit("WhatsApp Chat - Work FICTIONAL.zip", WORK, {"00000003-PHOTO-2026-10-24-07-15-02.jpg": photo,
                                                       "00000004-AUDIO-2026-10-24-07-40-10.mp3": await voice()})
    zipit("WhatsApp Chat - Horses for clipping FICTIONAL.zip", CLIPPING, {"00000009-INVOICE-Clippers.pdf": pdf_invoice()})
    for n, t in (("Ted Chiropractor", CHIRO), ("Racing", RACING), ("Knockeen Accidents", ACCIDENTS)):
        open(f"{OUT}/WhatsApp Chat - {n} FICTIONAL.txt", "w").write(t)
    print(sorted(os.listdir(OUT)))


asyncio.run(main())
