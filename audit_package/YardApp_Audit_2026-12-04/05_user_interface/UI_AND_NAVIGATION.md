# User interface and navigation

Screenshots were captured on 2026-12-04 from the preview build, with headless Chromium, JPEG quality 20 (compressed for size). Viewports: **mobile 390×844**, **desktop 1440×900**. The preview auto-login user was in the "Trainer (Henry)" view. Data comes from the synthetic replay day (2 Dec 2026) plus one temporary `TEST_` message, created only to show a clarification entry and deleted afterwards. Full-page captures show the floating bottom nav over content; that is a capture artefact of a fixed element.

## Navigation structure
```
Bottom nav (always visible): Chats | Dailies | Horses | You      (Tasks tab hidden: feature disabled; /tasks redirects to /)
Chats (/)                 → header: ⋯ menu, camera, + new chat · "Ask YardApp or Search" bar → Ask panel · filter chips · Archived · group list
  └ Chat thread (/chat/:id) → messages, reply, reactions, attach, camera, voice
Dailies (/dailies)        → date nav, barn filter, Mark reviewed, print · Needs attention · category accordions · Accounts
Horses (/horses)          → search, barn chips, status filter · Horse page (/horses/:id): overview, quick record, timeline filters
You (/you)                → profile, "View app as" (preview only), Modules:
                              Treatments (/treatments) · Services (/services) · Racing (/racing) · Travel (/travel)
                              Incidents (/incidents) · Accounts (/accounts) · Invoice inbox (/invoices)
                            Notifications, inbox, install; permission-gated: Roster import (/imports, perm import.roster), Administration (/admin, perm users.manage)
                            (each module link is shown only if the role has its permission)
```

## Screenshot index
### Mobile (`mobile_390px/`)
| File | Screen |
|---|---|
| m_01_chats | Chats landing, 7 groups |
| m_02_chat_work | Work group: replayed day (WhatsApp-style, no AI cards) |
| m_03_dailies_collapsed | Dailies today: Needs attention + collapsed accordions |
| m_03b_dailies_2026-12-02 | Dailies for the replay day (full page) |
| m_04_dailies_section_expanded | One accordion open (dark-green state) |
| m_04b_dailies_2026-12-02_expanded | Replay day with all non-empty sections expanded, incl. Farriery, Injuries & observations, Accounts |
| m_05_needs_attention_collapsed | Needs attention, collapsed entries |
| m_06_needs_attention_expanded | Expanded clarification: original message, "Understood", "Still need", reply + voice |
| m_06b_needs_attention_advanced | "Edit details (advanced)": structured form, shows raw field names and confidence |
| m_07_horses / m_08 / m_09 | Horse register; horse profile and timeline |
| m_10_accounts | Accounts queue |
| m_11_ask_open | Ask/Search bar |
| m_12_ask_answer | Ask: "Has Knockeen Lantern been shod?" → **incorrect "Nothing recorded"** (see TESTING_REPORT §5) |
| m_12b_ask_answer_vet | Ask: "Did the vet see Copper Tide?" → UNKNOWN / PLANNED with source evidence |
| m_13_you | You page |

### Desktop (`desktop_1440px/`)
d_01 Chats, d_02 Work thread, d_03 Dailies, d_07 Horses, d_08 Horse profile (Knockeen Lantern), d_10 Accounts, d_13 You, d_14 Invoices, d_15 Treatments (draft course), d_16 Services, d_17 Racing, d_18 Travel, d_19 Incidents, d_20 Admin, d_21 Imports, d_22 `/tasks` (redirects to Chats because the feature is disabled).

## UI observations a reviewer should know (current defects)
1. **Desktop** is the mobile column centred on the screen; there is no desktop-specific layout.
2. **Date inputs** are native browser controls and show US format (`12/04/2026`) under Irish-format headings (Dailies, advanced form).
3. **You page** still shows "Demonstration environment — all horses, staff, charges and trips are fictional". That is now inaccurate: preview holds replay data.
4. **Author display name** for the owner account is the email prefix ("[owner]"), not a real name.
5. **Technical text in the normal UI** still appears in places: horse page "Internal ID" (UUID); Treatments "Cannot activate — missing: times_local, prescriber"; the advanced form shows confidence %, model name and field names (accepted as advanced-only).
6. **Horse timeline:** a "Farrier requested · planned" line remains beside "Farrier completed · confirmed". Staff-reported items show the chip "confirmed", which conflicts with the reported vs verified language used elsewhere.
7. **Horses page** shows hard-coded "Barn A–D" filter chips while no barns exist in the database, and horses have no barn.
8. **Accounts summary** in Dailies reads "1 to check · 0 pending · known €0.00 · 0 unknown" while the Accounts page lists 1 item with an unknown amount. The counters are inconsistent.
9. Clarification questions can be odd when the source is odd: the AI asked whether a `TEST_`-prefixed message was a real instruction (m_06).
10. Search is a literal substring search, so natural-language questions in the search box return "No matching messages".
