"""Read-only HRI RAS client: logs in through the normal web form, then only issues GET requests."""
import asyncio
import logging
import math
import sys
from playwright.async_api import async_playwright, Error as PlaywrightError
logger = logging.getLogger(__name__)
LOGIN_URL = "https://admin.hri-ras.ie/Account/Login.aspx"
API_BASE = "https://admin.hri-ras.ie/HRIWS/api"
HORSES_PATH = "/HorseReturns/FetchHorsesInMyCare"
OWNERS_PATH = "/AuthorityToAct/GetActiveGridList"
PAGE_SIZE = 50
# Horse status / year-of-foal filters = All (0), exactly as the HRI Horses In My Care screen sends them.
HORSE_FILTERS: dict = {
    "filter[logic]": "and",
    "filter[filters][0][field]": "HORSESTATUSID", "filter[filters][0][operator]": "eq", "filter[filters][0][value]": 0,
    "filter[filters][1][field]": "YEAROFFOAL", "filter[filters][1][operator]": "eq", "filter[filters][1][value]": 0,
    "encClientID": "",
}
OWNER_FILTERS = {"UserRole": "Trainer"}
CHALLENGE_MARKERS = ("captcha", "recaptcha", "hcaptcha", "verification code", "one-time code",
                     "one time password", "security check", "cf-challenge", "verify you are human")
SEL_ACCOUNT = "#MainContent_LoginControl_UserName"
SEL_PIN = "#MainContent_LoginControl_Pin"
SEL_PASSWORD = "#MainContent_LoginControl_Password"
SEL_SUBMIT = "#MainContent_LoginControl_btnLogin"
class HRIError(Exception):
    """Safe-to-display failure (never contains credentials)."""
async def _install_browser() -> None:
    proc = await asyncio.create_subprocess_exec(sys.executable, "-m", "playwright", "install", "chromium",
                                                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    try:
        await asyncio.wait_for(proc.wait(), timeout=280)
    except asyncio.TimeoutError:
        raise HRIError("Downloading the secure browser for HRI login timed out; please try again")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
async def _launch(p):
    try:
        return await p.chromium.launch(headless=True)
    except PlaywrightError as e:
        if "Executable doesn't exist" not in str(e):
            raise HRIError("Could not start the secure browser used for HRI login")
        logger.info("Installing Playwright Chromium for HRI sync")
        await _install_browser()
        return await p.chromium.launch(headless=True)
async def _check_challenge(page) -> None:
    html = (await page.content()).casefold()
    if any(m in html for m in CHALLENGE_MARKERS):
        raise HRIError("HRI showed a security challenge. Automation stopped; no attempt was made to bypass it.")
async def _login(page, creds: dict) -> None:
    await page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=45000)
    await _check_challenge(page)
    try:
        await page.fill(SEL_ACCOUNT, creds["account_number"], timeout=15000)
        await page.fill(SEL_PIN, creds["pin"], timeout=15000)
        await page.fill(SEL_PASSWORD, creds["password"], timeout=15000)
    except PlaywrightError:
        raise HRIError("HRI login page layout has changed; login fields not found")
    await page.click(SEL_SUBMIT)
    try:
        await page.wait_for_load_state("networkidle", timeout=30000)
    except PlaywrightError:
        pass
    await _check_challenge(page)
    if "/account/login" in page.url.casefold():
        raise HRIError("HRI login was not accepted. Automation stopped; check the HRI credentials.")
RETRY_DELAYS_S = (5, 15, 45)
async def _get_with_retry(request, url: str, params: dict, headers: dict, label: str):
    """Read-only GET; retries dropped connections, timeouts and HRI 5xx responses."""
    for attempt in range(len(RETRY_DELAYS_S) + 1):
        try:
            resp = await request.get(url, params=params, headers=headers, timeout=60000)
            if resp.status < 500:
                return resp
            problem = f"HTTP {resp.status}"
        except PlaywrightError as e:
            problem = "connection dropped" if "ECONNRESET" in str(e) else "network error"
        if attempt == len(RETRY_DELAYS_S):
            raise HRIError(f"HRI {label} page {params['page']} failed after {attempt + 1} attempts ({problem})")
        logger.warning("HRI %s page %s: %s, retrying", label, params["page"], problem)
        await asyncio.sleep(RETRY_DELAYS_S[attempt])
async def _fetch_paged(request, path: str, filters: dict, headers: dict, label: str) -> list:
    results, total, page_no = [], None, 1
    while True:
        params = dict(filters, take=PAGE_SIZE, skip=(page_no - 1) * PAGE_SIZE, page=page_no, pageSize=PAGE_SIZE)
        resp = await _get_with_retry(request, API_BASE + path, params, headers, label)
        if resp.status in (401, 403):
            raise HRIError(f"HRI refused access to {label} (HTTP {resp.status})")
        if not resp.ok:
            raise HRIError(f"HRI {label} request failed (HTTP {resp.status})")
        try:
            body = await resp.json()
        except Exception:
            raise HRIError(f"HRI {label} response was not JSON (session may have expired)")
        if not isinstance(body, dict) or not isinstance(body.get("Results"), list) or "Count" not in body:
            raise HRIError(f"HRI {label} response is missing Results/Count")
        count = int(body["Count"])
        if total is None:
            total = count
        elif count != total:
            raise HRIError(f"HRI {label} Count changed during retrieval ({total} -> {count})")
        results.extend(body["Results"])
        if len(results) >= total or not body["Results"]:
            break
        page_no += 1
        if page_no > math.ceil(total / PAGE_SIZE) + 2:
            break
    if len(results) != total:
        raise HRIError(f"HRI {label}: retrieved {len(results)} of {total} records; dataset incomplete")
    return results
async def fetch_all(creds: dict) -> tuple[list, list]:
    async with async_playwright() as p:
        browser = await _launch(p)
        try:
            ctx = await browser.new_context()
            page = await ctx.new_page()
            api_headers: dict = {}
            def capture(req):
                if "/HRIWS/api/" in req.url and req.headers.get("authorization"):
                    api_headers["Authorization"] = req.headers["authorization"]
            page.on("request", capture)
            await _login(page, creds)
            horses = await _fetch_paged(ctx.request, HORSES_PATH, HORSE_FILTERS, api_headers, "horses")
            owners = await _fetch_paged(ctx.request, OWNERS_PATH, OWNER_FILTERS, api_headers, "owners & colours")
            return horses, owners
        finally:
            await browser.close()


DECLARED_PATH = "/NonRunners/FetchDeclaredHorsesForNonRunners"  # every horse this trainer has declared for an upcoming race


async def fetch_declarations(creds: dict) -> list:
    """Read-only: the trainer's declared runners, exactly as the HRI Non-Runners/Reserves screen loads them."""
    async with async_playwright() as p:
        browser = await _launch(p)
        try:
            ctx = await browser.new_context()
            page = await ctx.new_page()
            api_headers: dict = {}
            def capture(req):
                if "/HRIWS/api/" in req.url and req.headers.get("authorization"):
                    api_headers["Authorization"] = req.headers["authorization"]
            page.on("request", capture)
            await _login(page, creds)
            resp = await ctx.request.get(API_BASE + DECLARED_PATH, params={"encTrainerClientID": "", "isCorrespondence": "false"}, headers=api_headers, timeout=60000)
            if resp.status in (401, 403):
                raise HRIError(f"HRI refused access to declarations (HTTP {resp.status})")
            if not resp.ok:
                raise HRIError(f"HRI declarations request failed (HTTP {resp.status})")
            try:
                body = await resp.json()
            except Exception:
                raise HRIError("HRI declarations response was not JSON (session may have expired)")
            rows = body.get("Results") if isinstance(body, dict) else body
            if not isinstance(rows, list):
                raise HRIError("HRI declarations response was not a list")
            await _add_off_times(ctx.request, rows, api_headers)
            return rows
        finally:
            await browser.close()


MEETING_PATH = "/InformationSearch/GetMeetingInformation"  # the Racecards screen: each race of a meeting with its scheduled off-time


async def _add_off_times(request, rows: list, headers: dict) -> None:
    """The declarations list has no race times: read each meeting's racecard once and copy the scheduled off-time onto every
    declared runner, matched by HRI's race id (or the meeting's race letter). A racecard that can't be read leaves the time unknown."""
    for mid in sorted({r.get("EncRaceMeetingID") for r in rows if isinstance(r, dict) and r.get("EncRaceMeetingID")}):
        try:
            meeting = await _get_json(request, MEETING_PATH, {"encRaceMeetingID": mid, "isPast": "false"}, headers, "racecard")
        except HRIError as e:
            logger.warning("HRI racecard for a meeting could not be read: %s", e)
            continue
        races = [x for x in (meeting or {}).get("RacesForMeetingList") or [] if isinstance(x, dict)]
        by_id = {x.get("EncRaceID"): x for x in races if x.get("EncRaceID")}
        by_letter = {(x.get("RaceLetter"), x.get("RaceDivision") or 0): x for x in races if x.get("RaceLetter")}
        for r in rows:
            if r.get("EncRaceMeetingID") != mid:
                continue
            race = by_id.get(r.get("EncRaceID")) or by_letter.get((r.get("RaceLetter"), r.get("RaceDivision") or 0))
            r["_racecard_read"] = True
            if race and not race.get("IsRaceCancelled"):
                r["OffTimeScheduled"] = race.get("OffTimeScheduled")


RESULTS_PATH = "/InformationSearch/GetPastRaces"  # the Irish Race Results screen: meetings and races in a date range
RACE_RESULT_PATH = "/InformationSearch/GetRaceResultDetail"  # one race's placings (incl. non-runners)


async def _get_json(request, path: str, params: dict, headers: dict, label: str):
    resp = await request.get(API_BASE + path, params=params, headers=headers, timeout=60000)
    if resp.status in (401, 403):
        raise HRIError(f"HRI refused access to {label} (HTTP {resp.status})")
    if not resp.ok:
        raise HRIError(f"HRI {label} request failed (HTTP {resp.status})")
    try:
        return await resp.json()
    except Exception:
        raise HRIError(f"HRI {label} response was not JSON (session may have expired)")


async def fetch_results(creds: dict, date_from: str, date_to: str) -> list:
    """Read-only: every Irish meeting in the range with each race's runners and placings, as the Irish Race Results screen shows them."""
    async with async_playwright() as p:
        browser = await _launch(p)
        try:
            ctx = await browser.new_context()
            page = await ctx.new_page()
            h: dict = {}
            page.on("request", lambda req: h.update(Authorization=req.headers["authorization"]) if "/HRIWS/api/" in req.url and req.headers.get("authorization") else None)
            await _login(page, creds)
            meetings = await _get_json(ctx.request, RESULTS_PATH, {"encRaceCourseID": "", "dateFrom": date_from, "dateTo": date_to}, h, "race results")
            if not isinstance(meetings, list):
                raise HRIError("HRI race results response was not a list")
            out = []
            for m in meetings:
                races = []
                for i, r in enumerate(m.get("RacesForMeetingList") or [], 1):
                    base = {"race": str(i), "off_time": r.get("OffTimeString"), "race_name": " ".join(str(r.get("RaceName") or "").split())}
                    if r.get("IsRaceCancelled"):
                        races.append({**base, "cancelled": True, "runners": []})
                        continue
                    rows = await _get_json(ctx.request, RACE_RESULT_PATH, {"encRaceID": r["EncRaceID"]}, h, "race result")
                    races.append({**base, "cancelled": False, "runners": [{"horse_name": x.get("HorseName"), "place": x.get("RacePlace"), "trainer": x.get("TrainerName"),
                                                                           "non_runner": bool(x.get("IsNonRunner"))} for x in rows or [] if x.get("HorseName")]})
                out.append({"date": str(m.get("DateMeeting") or "")[:10], "racecourse": m.get("RaceCourseName"), "races": races})
            return out
        finally:
            await browser.close()

