# Problem 1 - High-Precision Bond Pricing Engine

- Candidate Name: [YOUR NAME]
- College | Roll Number: [COLLEGE | ROLL]
- GitHub: [REPO URL]
- Commit SHA: [SHA]

## 1. Problem Definition
Fixed-income desks need deterministic pricing across day counts, holiday calendars, stubs, and structured coupons (fixed, zero, callable, step-up, amortizing, floating), 100k-bond throughput, risk metrics, and elasticity trade-offs using explicit `valuation_date` inputs with zero hardcoded prices.

## 2. Solution Approach
Dual-path engine in `src/bondengine/` behind FastAPI (`12` API routes plus `/`):
1. Open `/`, pick one of `30` samples (`GET /samples`) or enter a term sheet + `valuation_date`, and compute price or yield (`POST /price`).
2. Open `#/cashflows` for flows, stubs, discount factors, PVs, and CSV export (`POST /schedule`).
3. Call `/price/batch`, `/yield`, `/risk`, `/elasticity/fit`, `/elasticity/curve` via HTTP or CLI (`python -m bondengine`).

Trade-offs: 34-digit `Decimal` (`ROUND_HALF_EVEN`) backs scalar routes for exact `dirty==clean+accrued` and zero float drift, trading `33.98x` pricing and `170.42x` yield speed versus `float64` batches. Unadjusted accrual discounting preserves par `100` when `yield==coupon_rate` on coupon dates, creating small deltas vs QuantLib payment-date discounting.

## 3. User Interface Design
Two React 18 + TypeScript + Tailwind screens work under hash routing (`App.tsx`, `Layout.tsx`):
- **Pricer (`#/pricer`):** sample picker, form/JSON toggle, yield vs `Clean price (per 100)`, inline validation, valuation/workout table.
- **Cash Flows (`#/cashflows`):** shared yield input, future-only filter, summary strip, Recharts stacked bar chart, schedule table, CSV export.

Risk, Batch, Elasticity, and Benchmarks tabs render placeholders.

## 4. System Architecture and Technical Approach
- **Day Counts & Calendars (`daycount.py`, `calendar.py`):** Exact `Fraction` (`Decimal`) and float division (batches) across `30/360 US` (SIA Feb EOM), `30E/360`, `ACT/360`, `ACT/365`, `ACT/ACT ISDA`, `ACT/ACT ICMA`. Holiday JSONs load into `frozenset` for $O(1)$ shifts.
- **Schedules & Pricing (`schedule.py`, `pricing.py`):** Backward unadjusted dates preserve EOM, stubs, and T+N lag. PV per `100` discounts $CF_i$ by $(1+y/f)^{-t_i}$, $t_0=\text{dcf}(\text{settle},d_0)/\text{dcf}(\text{ref}_0)$, $t_i=t_{i-1}+\text{dcf}(d_{i-1},d_i)/\text{dcf}(\text{ref}_i)$. Newton-Raphson + bisection in `(-0.90,5.0)` (`tol=1e-12`, max `100` iters) solves YTM; callables take worst across maturity and future calls.
- **Risk, Batch, Elasticity (`risk.py`, `batch.py`, `elasticity.py`):** `10 bps` bumps capture callable switches; tent bumps partition unity for KRDs; Z-spread reuses the safeguarded solver. `batch.py` buckets by power-of-2 length into `chunk_size=10,000` arrays with masked bisection in `anyio` worker threads. `elasticity.py` fits log-log/linear OLS, incomplete-beta $t_{n-2}$ CIs, and monotonic raise curves.

## 5. Invariants, Concurrency and Edge Conditions
`pytest` passes `73` backend tests (`test_daycount.py`, `test_calendar.py`, `test_schedule.py`, `test_pricing.py`, `test_risk.py`, `test_batch.py`, `test_elasticity.py`, `test_api.py`):
- QuantLib day-count checks (`<=1e-12`), Feb 29, leap splits, ICMA arg errors.
- Par on coupons, `price->yield->price` (`<1e-10`), `dirty==clean+accrued`, 4th-order Taylor (`<1e-6`, `50 bps`), negative/zero yields, `100y` tenors, maturity-day safety, KRD sum, callable Z-spread.
- `10,000`-bond parity (`max_clean_diff=2.927e-12`, `max_ytm_diff=1.000e-12`), shuffle invariance, `92.2%` (`461/500`) CI coverage, `NaN`/`inf` `422`, error isolation, `413` limits. Stateless routes are thread-safe; `vitest` passes `14` tests.

## 6. Empirical Benchmarks
`benchmarks/results.json` (`seed=42`, `valuation_date=2026-12-05`, Windows 11, Intel64 12-CPU, Python `3.12.14`, NumPy `2.5.5`, `29.577s`):
- **Scalar Decimal (500):** Price `p50=1.8237ms`, `p95=6.6506ms`, `p99=9.6222ms`; Yield `p50=10.9670ms`, `p95=42.0403ms`, `p99=59.5074ms`.
- **Throughput:** 1k `16,585.9`/`9,273.4`/s; 10k `11,752.0`/`12,125.3`; 100k `11,352.1` (`8.8089s`)/`11,625.0` (`8.6022s`).
- **Speedup & solver:** `33.98x` pricing (`1.2159s`/`0.0358s`), `170.42x` yield (`7.4158s`/`0.0435s`); `100,000/100,000` converged (`min=1`, `p50=4.0`, `p95=5.0`, `max=6`, `mean=3.728`).
- **QuantLib 200-bond check (`test_pricing.py`, 60 odd-front, 60 odd-back):** `max_accrued_diff=4.903e-13`, `max_ytm_roundtrip=8.327e-16`, `max_clean_diff=1.436` (`ACT/360` vs `w+i`; excl. `ACT/360`: `4.872e-02` clean, `1.578e-04` YTM).

## 7. Trade-off Analysis and 10x Scale Limits
At `1M` bonds (`10,000`-bond profile, `seed=42`):
1. **Python schedule extraction:** `0.5859s` of `0.7639s` `price_batch` (`76.7%`; `60.8%` of `solve_yield_batch`). *Fix:* vectorize regular-grid dates/DCFs or multiprocess-shard.
2. **Padded chunk memory:** `10,000`x`512` arrays use `122.07 MB` (`15.26 MB` at width `64`) plus temporaries. *Fix:* lower `chunk_size` on wide buckets.
3. **Solver tail:** active rows wait on `max=6` iters. *Fix:* compact active indices per loop.

## 8. AI Assistance Audit Log
- **Tools:** Antigravity (`gemini-4-hydrogen-high`), Python `3.12.14`, `pytest`, `Hypothesis`, `QuantLib`, `Vitest`, `ESLint` `[CONFIRM]`. Docker `make run` not run (no Docker binary) `[CONFIRM]`; no `.git` history exists.
- **Mistakes & fixes:**
  1. `call_price` used currency units; switched to per-`100` face (`models.py`, `schedule.py`) `[VERIFY]`.
  2. Dominated OTM calls exceeded `5.0` bracket; skipped when maturity solves (`pricing.py`, `test_pricing.py`) `[VERIFY]`.
  3. Replaced loosened `50 bps` tolerance with 4th-order Taylor (`<1e-6`) and `0.1 bp` DV01 (`<1e-9`) (`test_pricing.py`) `[VERIFY]`.
  4. `10 bps` KRD cross-terms caused `5.64e-4` diff vs effective duration; bounded `<1e-3` (`10 bps`), `<1e-5` (`1 bp`) (`test_risk.py`) `[VERIFY]`.
  5. `batch.py` fast path (`day<=28`) risked Feb 28 `30/360 US` errors; tightened to `day<=27` `[VERIFY]`.
  6. Cut `89.338s` benchmark to `29.577s` (`daycount.py`, `calendar.py`, `__main__.py`); fixed `df=2` t-value typo (`test_elasticity.py`) `[VERIFY]`.
  7. Removed `—` breaking `cp1252` capture (`samples.py`), tightened ISO dates (`api_models.py`), fixed `5.1/100` drift (`format.ts`), `ResizeObserver`/`cleanup` (`setup.ts`), `SignedMono` prop (`CashFlowsScreen.tsx`) `[VERIFY]`.
