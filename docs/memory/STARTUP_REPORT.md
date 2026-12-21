# YardApp startup and screen-restoration report (2026-12-18)

## Bottlenecks found
1. **Reopening went to Chats, not the last screen.** An installed iPhone app always opens at "/", so the chat you were in was never restored.
2. **The saved screen disappeared when React started.** It was painted inside `#root`, so React's first render replaced it. Anything React drew differently (a loading state, a different scroll position) showed as a jump.
3. **Saves only happened every 4 s and when the app was hidden.** A fresh change could be missed.
4. **The startup download was one 1.34 MB JavaScript bundle.** Every page had to be parsed before anything was interactive.
5. **A third-party script delayed the app's code.** `emergent-main.js` was loaded with `defer`, so on a slow network it held up the app's own code.
6. **Fonts were only cached after first use,** and lazy code chunks were never cached in advance.
7. **Cached content wasn't tied to a user.** The early boot paint didn't check who was signed in.

## Changes (frontend only, no redesign)
- **index.html:**
  - The saved screen is painted only for a recognised, still signed-in user. That means `ya_me` exists AND the Clerk `__client_uat` cookie is not "0" (or preview auto-login is on), AND the snapshot belongs to that user.
  - Opening at "/" goes to the last screen (`ya_last`, same user, under 24 h old).
  - The saved screen is a fixed overlay (`#ya-snap`) above the app, with its scroll positions restored.
  - `emergent-main.js` is now `async`.
- **snapshot.js:**
  - Saves on every DOM change or scroll, at most about once a second and when the phone is idle, plus on hide and close. Screens that are still loading are never saved.
  - `reveal()` hands the scroll position to the live screen, then removes the overlay in the same frame. `revealWhenReady()` waits for real content with no loading indicator, 1.5 s at most.
- **App.js:**
  - Every page except Chats and chat threads loads on demand (React.lazy), and all of them are preloaded 2.5 s after start. The main bundle went from 1.34 MB to 0.83 MB.
  - If a different user signs in on the same phone, every saved screen and cache is cleared. Leftovers from before a sign-in are cleared too.
- **sw.js v19:** precaches every JS and CSS chunk (from asset-manifest.json) and the Plus Jakarta Sans font files.
- **Unchanged:** offline queue, uploads, structured data, authentication and notifications.

## Measurements
- **How:** `scripts/startup_bench.py` records a Chrome screencast frame by frame. The app was a local production build (`scripts/serve_build.py`) running at 6× CPU throttle to approximate a phone. Each time is from navigation start.

| Case | Before: meaningful | Before: interactive | Before: opens on | After: meaningful | After: interactive | After: opens on |
|---|---|---|---|---|---|---|
| Reopen at start URL | 301 ms | 1223 ms | Chats (wrong) | 234 ms | 877 ms | last chat |
| Reopen chat URL | 222 ms | 1312 ms | chat | 225 ms | 839 ms | chat |
| Slow network (1.5 s latency) | 251 ms | 1217 ms | Chats | 227 ms | 874 ms | last chat |
| Offline | 251 ms | 1202 ms | Chats | 220–338 ms | 889–1282 ms | last chat |
| Reopen after a new deploy | – | – | – | 250 ms | 896 ms | last chat |

- In every run after the changes: 0 blank frames after content appeared and 0 big jumps. The only blank frame is the browser's own frame before the page loads; on iPhone the launch image covers it.
- The app returning from the background was not unloaded or rebuilt.
- Security checks passed:
  - A device that is signed out gets no saved paint.
  - A snapshot belonging to another user is not shown and is cleared.
  - Signing out clears everything.

## Not yet verified
- A real iPhone home-screen app. All timings above come from a desktop browser with CPU throttling.
