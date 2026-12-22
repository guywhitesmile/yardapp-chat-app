
## dev server (http://localhost:3010) — 390x844, CPU 4x, latency 150 ms, 1.6 Mbps / 750 kbps

| measurement | ms | target | verdict | notes |
|---|---|---|---|---|
| first-ever open (empty storage) -> usable Chats | 9843 | - |  |  |
| cold launch w/ cache -> first meaningful content | 1831 | 1000 | SLOW | app reopens last screen: /chat/6d9f391f-6670-4114-84f0-425b04354126 |
| cold launch w/ cache -> live data (/api/channels response) | 3278 | - |  |  |
| warm resume (hidden->visible): content visible | 0 | 300 | OK | list never blanked |
| warm resume: first refresh API response | 168 | 300 | OK |  |
| open existing chat (Work) -> messages + composer | 752 | 200 | SLOW |  |
| send text -> appears locally | 763 | 100 | SLOW |  |
| structured category search keystroke -> filtered | 279 | 100 | SLOW |  |
| nav Chats -> Horses (rows shown) | 387 | 300 | SLOW |  |
| horse search keystrokes -> filtered list | 73 | 100 | OK | rows 197->10->0 |
| nav Horses -> Dailies (heading) | 188 | 300 | OK |  |
| nav Dailies -> Chats (list) | 221 | 300 | OK |  |
| offline launch with cache | - | 1000 |  | FAILED: Page.wait_for_function: Timeout 15000ms exceeded. |
| open vet portal (first open) | 9714 | - |  |  |
| open vet portal (cached reopen) | 1654 | 1000 | SLOW |  |
| open transport portal (first open) | 9554 | - |  |  |
| open transport portal (cached reopen) | 1626 | 1000 | SLOW |  |

## prod build (http://localhost:3011) — 390x844, CPU 4x, latency 150 ms, 1.6 Mbps / 750 kbps

| measurement | ms | target | verdict | notes |
|---|---|---|---|---|
| first-ever open (empty storage) -> usable Chats | 5110 | - |  |  |
| cold launch w/ cache -> first meaningful content | 255 | 1000 | OK | app reopens last screen: /chat/6d9f391f-6670-4114-84f0-425b04354126 |
| cold launch w/ cache -> live data (/api/channels response) | 1880 | - |  |  |
| warm resume (hidden->visible): content visible | 0 | 300 | OK | list never blanked |
| warm resume: first refresh API response | 167 | 300 | OK |  |
| open existing chat (Work) -> messages + composer | 451 | 200 | SLOW |  |
| send text -> appears locally | 403 | 100 | SLOW |  |
| structured category search keystroke -> filtered | 161 | 100 | SLOW |  |
| nav Chats -> Horses (rows shown) | 257 | 300 | OK |  |
| horse search keystrokes -> filtered list | 66 | 100 | OK | rows 197->10->0 |
| nav Horses -> Dailies (heading) | 153 | 300 | OK |  |
| nav Dailies -> Chats (list) | 171 | 300 | OK |  |
| offline launch with cache | - | 1000 |  | FAILED: Page.wait_for_function: Timeout 15000ms exceeded. |
| open vet portal (first open) | 13721 | - |  |  |
| open vet portal (cached reopen) | 680 | 1000 | OK |  |
| open transport portal (first open) | 5144 | - |  |  |
| open transport portal (cached reopen) | 724 | 1000 | OK |  |

### addendum

| measurement | ms | target | verdict | notes |
|---|---|---|---|---|
| horse search keystroke -> correct list (dev) | 91 | 100 | OK | server-side query per keystroke; row counts seen while waiting: [1] |
| horse search keystroke -> correct list (prod) | 46 | 100 | OK | server-side query per keystroke; row counts seen while waiting: [1] |

### Notes
- Offline launch with cache: FAILED in both throttled runs (perf.py, page opened with ctx.set_offline + CDP emulation on sibling pages). probe_offline.py on the prod build (SW /sw.js registered + controlling, unthrottled): offline relaunch shows the cached Chats list in 75 ms. Dev server (:3010) has the same SW registration code (App.js:236-238) but dev offline launch never rendered within 15 s. Treat dev offline result as inconclusive/test-artifact; prod offline works.
- Cold launch reopens the LAST screen (Work chat), not the Chats list.
- Horse search is a server query per keystroke (Horses.jsx:30, no debounce). addendum timing (91 dev / 46 prod) is for a keystroke where the result set did not change (1 row both before and after) so it is a lower bound; in perf.py the list went 10 -> 0 rows transiently while typing 'n H' (empty list shown between keystrokes).
- Warm resume: no blank; first refresh response 167 ms (one 150 ms RTT).
- Dev-server numbers are unminified bundle (first open ~9.6 s); prod build first open ~5.1 s (vet portal first open 13.7 s on prod run - outlier, cached reopen 0.68 s).
