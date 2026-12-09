# FleetOps pitch page verification

Work is on `feat/pitch-page`, based on `2aa7cba5b3f06361d07fa1904c7bbc1b173a55c4`.
Nothing has been committed or pushed. The source checkout was
`/Users/manthannimodiya/Coding/Polaris/OJT_sem3`; implementation uses a separate checkout
so the source checkout's existing changes are untouched.

## Numerical claims

Measurements were collected on 5 December 2026 (Asia/Kolkata). No evaluation datasets or
backend algorithms were edited for the pitch. Files below contain the captured output.

| Number shown in page copy | Meaning | Command or source |
| --- | --- | --- |
| 0.80 / Recall@1 | Relevant passage ranked first | `cd backend && venv/bin/python -m app.services.rag.evaluation`, **test set** block, `recall_at_1`; see `rag-evaluation.txt` |
| 0.925 / Recall@3 | Relevant passage among the top three | Same run/block, `recall_at_3` |
| 0.87 / MRR | Mean reciprocal rank of the first relevant passage | Same run/block, `mrr` |
| 0.077 ms / p95 | Local search latency at the 95th percentile | Same run/block, `p95_latency_ms`. Excludes network and index build; machine/run dependent. |
| 40 answerable, 5 unanswerable | Untouched test-set composition | Same run/block, `answerable` and `unanswerable`; `backend/app/services/rag/eval_test.json` |
| 426 | Passing backend tests | `cd backend && venv/bin/python -m pytest -q`; see `backend-tests.txt`. No failures or skips; one existing dependency deprecation warning. |
| 53.2% | Kilometres saved in the seeded Mumbai demo scenario | `cd backend && PYTHONPATH=. venv/bin/python ../documentation/pitch/measure_demo.py`; see `demo-savings.json` |
| 71.188 km | Total distance returned by `solve()` | Same scenario, `total_distance_km` |
| 152.240 km | Separate round trips to the same served customers | Same scenario, `baseline_distance_km` (raw output: 152.24). Savings = `100 × (1 − 71.188 / 152.240)`, rounded to one decimal. |
| 454 kg | Project SOP placard threshold; not a universal legal claim | `backend/app/services/optimizer/hazmat.py`, `PLACARD_KG = 454.0`; `backend/app/services/rag/corpus/sop_hz_001_hazmat_transport.md` §3 |
| SOP-HZ-001 §5 | Document identifier and segregation clause | Same SOP corpus file §5; `hazmat.py` and `vrptw_solver.py` enforce segregation |
| 2-opt | Algorithm name, not a measured improvement multiplier | `backend/app/services/optimizer/vrptw_solver.py`, `_two_opt()` and module description |
| m³ | Cubic metre unit, not a metric | `Stop.volume_m3`, `VehicleSpec.capacity_m3`, and capacity checks in `vrptw_solver.py` |
| One-truck-per-customer | Comparison baseline definition | `vrptw_solver.py`, `_separate_trips_km()`; `backend/app/api/v1/routes.py` |
| 50 orders / 50! possibilities; 50 × 49 × … × 1 | Permutations of distinct visits before operational constraints | `python3 -c "import math; print(math.factorial(50))"`; standard permutation product, explained by the hero disclosure. This is not a solver benchmark or an optimality guarantee. |

The demo script uses the seeded Mumbai depot's complete order set before dispatch, both
seeded vehicles and their actual driver shift limits, departure at 08:00, and the existing
traffic model. All six stops are served. It deliberately uses the repository's deterministic
estimated distance model (`ROAD_ROUTING = 'estimate'`), not OSRM. The page labels this explicitly.
This is a scenario comparison, not observed customer savings.

## Feature claims

- Route construction, insertion, 2-opt, payload/volume/windows/shifts:
  `backend/app/services/optimizer/vrptw_solver.py`.
- OSRM and fallback distances: `backend/app/services/optimizer/distance_matrix.py`;
  time-of-day ETAs: `backend/app/services/optimizer/traffic.py`.
- Hazmat segregation and endorsements: `backend/app/services/optimizer/hazmat.py`
  and `backend/app/services/dispatch_plan.py`. Placard reminders: `optimizer/documents.py`.
- Exact policy excerpts: `backend/app/api/v1/rag.py`; confidence-based copilot refusal:
  `backend/app/services/copilot/guardrails.py`. Retrieval is not a guarantee of correctness.
- Breakdown proposals, validated tool arguments, optional LLM, human approval:
  `backend/app/services/copilot/optimization_agent.py`.
- Driver stops, delivery codes and GPS: `frontend/src/components/driver/MobileDriverCockpit.tsx`
  and the corresponding transit/proof/GPS backend services.
- Reports, filters and exports: `frontend/src/components/reports/ReportsSection.tsx`;
  audit: `backend/app/services/audit_service.py`.
- GitHub URL: `git remote -v` → `https://github.com/abhayrajjais01/fleet-route-opt.git`.

## Page behavior

Site map (December 2026, `frontend/src/main.tsx`):

| Path | Page |
| --- | --- |
| `/` | This product page (`PitchPage`); the old `/pitch` and any unknown path redirect here |
| `/demo` | "Explore demo" form (`DemoRequestPage`): name, email, phone, optional company, the areas they're interested in (optional, any number), consent. Saved through `POST /api/v1/demo-requests`, which emails the team (`DEMO_REQUEST_NOTIFY_TO`, reply goes to the visitor) and deletes requests older than 12 months; then the demo opens at `/app`: as that profile when every ticked area belongs to one profile, otherwise as the admin |
| `/privacy` | Privacy notice (`PrivacyPage`). Linked from the form's consent line and the footer. Keep it true of the code: it states what the form stores, who is emailed, the 12-month retention and which outside services load |
| `/login` | Sign in (`App` while signed out) |
| `/app` | The workspace (`App` while signed in or in demo mode) |

The public pages never import or mount `App`. Demo requests are listed under Governance → Demo requests
for real administrator accounts only; the shared demo accounts (published password) are refused by the
server and do not see the section. The existing Google Fonts import is moved into `src/app-fonts.css`,
loaded only for `/login` and `/app`. The pitch reuses the DM Sans font stack with local system fallbacks and makes no
external font, analytics or tracker requests. No dependencies were added.

The page sets its document title and restores the prior title on unmount. Navigation and
calls to action use ordinary links. The workflow anchor works without animation; reduced
motion disables transitions and delivery playback. Images reserve their intrinsic aspect ratios.
All product screenshots are below the opening map and lazy-loaded.

## Screenshot provenance and visual checks

All images are real browser captures of the local application, compressed to WebP without
altering the screen content. No synthetic screenshots are used. Captures use the isolated
SQLite database `/tmp/fleetops-pitch-demo.db`, populated with `SEED_DEMO_DATA=true`.
The seeded admin and driver accounts were used; no production data was changed.

| Asset in `frontend/src/assets/pitch/` | Screen captured | Dimensions | Bytes |
| --- | --- | --- | --- |
| `route-planner.webp` | Mumbai road route generated by the optimiser for three sample orders | 1440 × 900 | 138286 |
| `compliance.webp` | Oxidizer/flammable segregation search with SOP-HZ-001 §5 | 1440 × 900 | 140390 |
| `policy-search.webp` | Placard policy search with SOP-HZ-001 §3 citation | 1440 × 900 | 149612 |
| `live-tracking.webp` | Seeded fleet telemetry and trip progress | 1440 × 900 | 122068 |
| `optimization-agent.webp` | Actual breakdown proposal, cropped to the copilot panel | 480 × 900 | 44580 |
| `driver-app.webp` | Mobile driver route, next stop and handover action | 375 × 812 | 29112 |
| `reports.webp` | Operational reports from seeded trips and export controls | 1440 × 900 | 70844 |

Every image is below 200 KB. Route planning uses the built-in sample-order action and a real
local optimisation response. The screenshot scenario differs from the independently
reproducible proof benchmark above. The planner still shows its unresolved driver/dispatch
checks; the route was not approved or dispatched. The breakdown proposal was not accepted.
The driver gate check-in was recorded only in the isolated demo database to show the next
handover action; no delivery was completed, GPS permission enabled, or consignee contacted.

Numbers embedded in screenshots are captured application output, not additional measured
claims. The accompanying `screen-captures/*.txt` files preserve the screen text, including
its numeric values (the accessibility tree can also contain off-screen drawer text). Sources:

| Screenshot numbers | Reproducible source |
| --- | --- |
| Order counts, IDs, weights, vehicle payloads, locations and shifts | `backend/app/services/demo_data.py` and the sample-order action in `frontend/src/components/routes/RoutePlannerSection.tsx` |
| Planned distance/time, separate-trip baseline, savings, costs, emissions and stop timing | Real local `POST /api/v1/routes/optimize` response; `backend/app/services/optimizer/vrptw_solver.py`, `distance_matrix.py`, `traffic.py`, and `backend/app/api/v1/routes.py` |
| Policy clause numbers, 454 kg threshold and retrieval scores | `backend/app/services/rag/corpus/sop_hz_001_hazmat_transport.md`, `backend/app/api/v1/rag.py`, and `screen-captures/compliance.txt` / `policy-search.txt` |
| Tracking clock, vehicle/trip IDs, progress, speeds and locations | Seeded demo records; `frontend/src/components/tracking/LiveTrackingSection.tsx` and the local telemetry simulation |
| Breakdown before/after distances, durations and cost changes | Local solver-backed proposal in `backend/app/services/copilot/optimization_agent.py`; `screen-captures/optimization-agent.txt` |
| Driver route/stop numbers, ETA and payload | Seeded trip records and the gate check-in above; `frontend/src/components/driver/MobileDriverCockpit.tsx`; `screen-captures/driver-app.txt` |
| Report counts, dates, distance, efficiency, costs and emissions | Seeded trip data and `frontend/src/components/reports/ReportsSection.tsx`; `screen-captures/reports.txt` |

Visual/browser checks: public `/pitch`, normal `/` login, the About FleetOps link,
How it works anchor, both disclosure controls, and keyboard focus were exercised.
All images loaded. No horizontal overflow at 375, 768 or 1440 px, including expanded
disclosures. One h1, ordered heading levels, image alt text and reserved image dimensions
were inspected. The public page had no remote font stylesheet. Reduced motion is handled
by scoped CSS and a media-query listener; the map plays only when motion is allowed.

Viewport captures are in `previews/`. Production build output is saved in
`frontend-build.txt`; `pnpm exec tsc --noEmit` also passes. Backend tests and evaluation
outputs above were retained from the verification run; no backend source was changed.

## Customer page and presentation content

The current page uses blue and slate, with customer-focused navigation and “Explore FleetOps”
actions. Team names, work assignments, college attribution and OJT wording stay off the page.
The footer retains the truthful working-prototype description.

Source: the supplied `FleetOps Final Presentation.pptx`, read visually and through speaker notes.

| Slide | Customer point adopted | Implementation evidence |
| --- | --- | --- |
| 3 | “One button plans the day. A person approves.”; propose, explain, approve | Existing dispatch review and `backend/app/services/copilot/optimization_agent.py` |
| 5 | Visible departure blockers with exact policy references | Compliance UI, `backend/app/services/dispatch_plan.py`, SOP corpus |
| 6 | Compare the impact of a breakdown proposal before accepting | Existing Optimization Agent and captured proposal screenshot |
| 7 | Signature or verified delivery code; queued actions sync; GPS while app is open and enabled | `frontend/src/components/delivery/ProofOfDelivery.tsx`, `frontend/src/components/driver/MobileDriverCockpit.tsx` |
| 8 | Reports from recorded trips, with fuel/cost assumptions and exports | `frontend/src/components/reports/ReportsSection.tsx` |

The opening headline is “Every delivery. A smarter way forward.” The previous “50 orders.
50! possibilities. One smarter plan.” statement is preserved directly below the hero. Its
permutation explanation is available in the adjacent disclosure; it does not promise a
mathematical optimum. Exact calculation output is in `factorial-verification.txt`.
Unverified timing and savings figures from the slides were not added. Existing measured
proof figures above are unchanged; the backend was not modified.

## Real-map opening

`RouteNetwork.tsx` uses **Leaflet 1.9.4**, already installed in this frontend, and native
`requestAnimationFrame`. No dependencies were added. The map uses ordinary browser requests
to OpenStreetMap tiles, with visible linked attribution. No geolocation, backend request,
account access, font service, analytics or tracker is involved in the opening.

The road geometry is captured OSRM driving geometry through anonymous Mumbai demo
coordinates from `backend/app/services/demo_data.py`: Andheri, Bandra, BKC, Powai and
Ghatkopar. It is stored in `frontend/src/assets/pitch/mumbai-routes.json`, generated with:

```sh
python3 documentation/pitch/capture_map_routes.py
```

The map's two route colours and stop labels **1 / 2** are presentation fixtures defined by
that script, not performance metrics. They are independent of both the 50-order permutation
example and the measured savings scenario. No real customer names appear in the map data.
The page explicitly labels deliveries as simulated and playback as accelerated. These road
paths are illustrative, not a claim that the solver chose these particular routes.

Vehicles move along captured road geometry and pause at delivery stops. Completed stops
change to check marks. Playback ends instead of looping indefinitely. Pause/Play and Replay
controls are provided. All routes / West route / East route buttons focus the map without
camera animation. The map does not intercept touch or wheel scrolling. Its height is reserved
before tiles load; an unavailable-map message preserves the road overlay if tiles fail.

Reduced-motion preferences disable automatic playback and playback buttons while retaining
route focus controls. Media-query changes are observed. Playback also pauses while offscreen
or when the browser document is hidden. Timers, observers, animation frames and the Leaflet
map are cleaned up on unmount, including React Strict Mode's development remount.

Provider guidance: <https://operations.osmfoundation.org/policies/tiles/>. Tiles are loaded
normally for the visible map, with attribution; there is no bulk download or prefetch.

## Interactive controls and verification

- Plan / Check / Run / Report buttons reveal inputs, outputs and the operator's decision.
- Product screens open in a native dialog with Escape/backdrop dismissal and restored focus.
- The comparison switches between the measured baseline and plan without inventing projections.
- Navbar and footer use ordinary links; only `/login` and `/app` load the authenticated application.

The latest review covers 375, 768 and 1440 px widths, map tile loading, route focus controls,
Pause/Play/Replay, completion, scrolling, public access and the existing login path. The
reduced-motion branch was reviewed in code; no operating-system preferences were changed.
Build and TypeScript checks passed after the real-map revision. Backend tests and evaluation
results were retained because their source and inputs did not change.

Final browser observations: the map loaded all visible tiles, Pause held every marker position,
route focus buttons updated pressed state and viewport, offscreen progress stayed fixed,
and playback reached completed states for both routes. The mobile menu dismissed with
Escape and returned focus. `/` showed the existing login screen; About FleetOps returned to
the public pitch. No errors were reported by the browser console.

## Full-width map correction

The map now fills the entire opening hero edge to edge. Headline, description and calls to
action sit directly over the map, with a navy gradient for readable text. The route selector,
progress and playback controls float above its lower edge. Leaflet bounds use the measured
text and control heights to keep delivery paths visible between them, including on mobile.
The desktop hero follows viewport height; smaller screens keep enough height for the map
and accessible controls. The rest of the customer page and measured claims are unchanged.

Full-map verification: TypeScript and the production build pass. Browser checks at
375, 768 and 1440 px confirm that the map spans the document width without horizontal
overflow. Overlay headline and both actions remain readable; route focus, Pause/Replay
and the workflow link work. The browser reported no console errors.
