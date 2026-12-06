<div align="center">

# High-Precision Bond Pricing Engine

Deterministic fixed-income pricing, risk sensitivities, vectorized 100k-bond batch valuation, and demand elasticity modeling — wrapped in a **Ledger Paper** analytical workbench.

[![Live Demo](https://img.shields.io/badge/Live_Demo-Railway-1d5c4a?style=for-the-badge)](https://bond-pricer-production.up.railway.app)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-1e2320?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-1d5c4a?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 18](https://img.shields.io/badge/React_18-TypeScript-1e2320?style=for-the-badge&logo=react&logoColor=6fb59d)](https://react.dev/)

**[Live App](https://bond-pricer-production.up.railway.app)** · **[API Docs (`/docs`)](https://bond-pricer-production.up.railway.app/docs)** · **[UI Preview](#ui-preview)** · **[Benchmarks](#measured-benchmarks)** · **[Quick Start](#quick-start-make-run)** · **[Architecture](#architecture)**

</div>

---

## Overview

Built with **Python 3.12**, **NumPy**, **Pydantic v2**, **FastAPI**, and **React 18**, the engine provides dual-path valuation across 6 instrument types (`fixed`, `zero`, `callable`, `step_up`, `amortizing`, `floating`) and 6 institutional day-count conventions (`30/360 US`, `30E/360`, `ACT/360`, `ACT/365`, `ACT/ACT ISDA`, `ACT/ACT ICMA`):

- **34-Digit `Decimal` Reference Engine:** Exact scalar pricing, safeguarded Newton-Raphson + bisection YTM solver (`tol = 1e-12`), accrued interest, workout-to-worst callable handling, and `dirty = clean + accrued` invariants.
- **100k-Bond Vectorized Batch Engine:** Shape-bucketed, chunked `float64` NumPy matrix engine achieving **11,352 bonds/s pricing** and **11,625 bonds/s yield solving** — matching scalar `Decimal` within `3e-12` across 10,000 random bonds.
- **Risk & Key-Rate Analytics:** Effective duration/convexity under parallel shifts, 9-tenor Key-Rate Durations (`0.5y`–`30y`) via tent bumps, Z-spread solving, and live `-300..+300 bps` curve visualization.
- **Demand Elasticity & Proceeds Trade-Off:** Constant-elasticity (log-log) and linear OLS fits with exact pure-Python Student-$t$ 95% confidence bands, revenue-maximizing price bounds, and issuer raise-vs-yield feasibility curves.

---

## UI Preview

Designed in a quiet **"Ledger Paper"** fixed-income desk theme (`IBM Plex Sans` + tabular `IBM Plex Mono`) with opt-in dark mode.

### Pricer (Light & Dark Themes)

| Light Theme (`#/pricer`) | Dark Theme (`#/pricer`) |
| :---: | :---: |
| ![Pricer Light Theme](docs/screenshots/01-pricer-light.png) | ![Pricer Dark Theme](docs/screenshots/02-pricer-dark.png) |

### Cash Flows & Risk Sensitivities

| Cash-Flow Schedule (`#/cashflows`) | Risk, Price-Yield Curve & KRDs (`#/risk`) |
| :---: | :---: |
| ![Cash Flows](docs/screenshots/03-cashflows.png) | ![Risk and KRDs](docs/screenshots/04-risk.png) |

### Batch Valuation & Benchmarks

| Vectorized Batch Runner (`#/batch`) | Benchmarks & Invariant Suite (`#/benchmarks`) |
| :---: | :---: |
| ![Batch Valuation](docs/screenshots/05-batch.png) | ![Benchmarks and Invariants](docs/screenshots/07-benchmarks.png) |

<details>
<summary><strong>Price Elasticity &amp; Issuer Trade-Off Workbench (<code>#/elasticity</code>)</strong> — click to expand</summary>
<br />

![Price Elasticity and Trade-Off](docs/screenshots/06-elasticity.png)

</details>

---

## Measured Benchmarks

All metrics recorded in [`benchmarks/results.json`](benchmarks/results.json) (`seed=42`, `valuation_date=2026-12-05`, Python `3.12.14`, NumPy `2.5.5`, 12-CPU Windows 11):

| Workload | Metric | Result |
| :--- | :--- | ---: |
| **Scalar `Decimal` Price** (`500` bonds) | Median / p95 / p99 latency | `1.82 ms` / `6.65 ms` / `9.62 ms` |
| **Scalar `Decimal` YTM** (`500` bonds) | Median / p95 / p99 latency | `10.97 ms` / `42.04 ms` / `59.51 ms` |
| **1,000-Bond Batch** | Price / Yield throughput | `16,586` / `9,273 bonds/s` |
| **10,000-Bond Batch** | Price / Yield throughput | `11,752` / `12,125 bonds/s` |
| **100,000-Bond Batch** | Total time (Price / Yield) | `8.81 s` (`11,352/s`) / `8.60 s` (`11,625/s`) |
| **Vectorized Speedup** (`500` bonds) | Price / Yield vs scalar | **`33.98x`** / **`170.42x`** |
| **100k Yield Solver Convergence** | Converged / Mean / Max iters | `100,000 / 100,000` (`3.728` mean, `6` max) |

---

## Quick Start (`make run`)

```bash
make run
```

`make run` builds the multi-stage Docker image (Node stage builds `/frontend/dist`, Python 3.12 slim stage installs pinned runtime dependencies), runs the bundled 30-bond sample pricing and invariant suite via `python -m bondengine run-samples --valuation-date 2026-12-05`, prints the summary report, and starts FastAPI on `http://localhost:8000` (UI at `/`, OpenAPI docs at `/docs`).

### Local Development (without Docker)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
PYTHONPATH=src python -m bondengine run-samples --valuation-date 2026-12-05
PYTHONPATH=src uvicorn bondengine.api:app --reload --port 8000
```

In a second terminal for frontend hot-reload:

```bash
cd frontend && npm ci && npm run dev
```

---

## Architecture

```mermaid
flowchart LR
  UI["React UI (/frontend)"] -->|HTTP JSON| API["FastAPI (api.py)"]
  CLI["CLI (__main__.py)"] --> Samples["samples.py / invariants.py"]
  API --> Scalar["Decimal Scalar (pricing.py, risk.py)"]
  API -->|"anyio.to_thread"| Batch["Vectorized NumPy (batch.py)"]
  API --> Elast["Elasticity OLS (elasticity.py)"]
  Scalar --> Sched["Schedule & DayCount (schedule.py, daycount.py, calendar.py)"]
  Batch --> Sched
  Samples --> Scalar
  Samples --> Batch
```

<details>
<summary><strong>Project Layout</strong> — click to expand directory tree</summary>

```text
yubi-challenge-bond-pricing/
  README.md
  SUBMISSION.md
  Dockerfile
  Makefile
  requirements.txt            # Pinned runtime deps (==)
  requirements-dev.txt        # Pinned test/dev deps (pytest, hypothesis, QuantLib)
  docs/
    screenshots/              # Live UI screenshots embedded in README
  data/
    holidays/                 # US, UK, TARGET, IN, weekend_only JSON calendars
    samples/                  # 30 sample term sheets + market_inputs.json (no expected prices)
  benchmarks/
    results.json              # Real measured latency, throughput, and speedup numbers
  src/bondengine/
    config.py                 # Env-driven limits, paths, CORS
    daycount.py               # 30/360 US, 30E/360, ACT/360, ACT/365, ACT/ACT ISDA & ICMA
    calendar.py               # Weekends + JSON holidays; Following, Mod Following, Preceding
    models.py                 # Pydantic v2 BondTermSheet, CashFlow, RateCurve
    schedule.py               # Backward schedules, stubs, EOM, lag, 6 bond types
    pricing.py                # 34-digit Decimal pricer, safeguarded NR+bisection YTM, risk
    risk.py                   # Effective duration/convexity, KRDs, Z-spread
    batch.py                  # Shape-bucketed, chunked float64 NumPy engine
    elasticity.py             # Constant-elasticity & linear OLS, CI, proceeds optimum, trade-off
    invariants.py             # Seeded invariant verification suite
    samples.py                # Sample loader & ASCII report formatter
    api_models.py             # Strict FastAPI request/response schemas
    api.py                    # Thin FastAPI routes, middleware, static UI mount
    __main__.py               # CLI: run-samples, bench
  tests/                      # Pytest + Hypothesis + QuantLib cross-check suite (73 tests)
  frontend/                   # React 18 UI: Pricer, Cash Flows, Risk, Batch, Elasticity, Benchmarks (20 Vitest tests)
```

</details>

---

## API Examples (`curl`)

<details>
<summary><strong>Sample requests for all endpoints</strong> (<code>/health</code>, <code>/samples</code>, <code>/price</code>, <code>/yield</code>, <code>/schedule</code>, <code>/risk</code>, <code>/price/batch</code>, <code>/elasticity/*</code>, <code>/benchmark</code>, <code>/invariants</code>)</summary>

```bash
# 1. Health & Samples
curl -s http://localhost:8000/health
curl -s http://localhost:8000/samples | head -c 400
curl -s http://localhost:8000/samples/IN-GSEC-2034

# 2. Price a bond from yield
curl -s -X POST http://localhost:8000/price \
  -H "Content-Type: application/json" \
  -d '{
    "valuation_date": "2026-12-05",
    "ytm": 0.05,
    "term_sheet": {
      "id": "UST-2030", "issuer": "US Treasury", "currency": "USD",
      "face_value": 1000, "issue_date": "2025-01-15", "maturity_date": "2030-01-15",
      "coupon_type": "fixed", "coupon_rate": 0.045, "frequency": 2,
      "day_count": "ACT/ACT ICMA", "business_day_convention": "Modified Following",
      "calendar": "US", "settlement_days": 1
    }
  }'

# 3. Solve YTM from clean price
curl -s -X POST http://localhost:8000/yield \
  -H "Content-Type: application/json" \
  -d '{
    "valuation_date": "2026-12-05",
    "price": 98.5,
    "price_type": "clean",
    "term_sheet": {
      "id": "UST-2030", "issuer": "US Treasury", "currency": "USD",
      "face_value": 1000, "issue_date": "2025-01-15", "maturity_date": "2030-01-15",
      "coupon_type": "fixed", "coupon_rate": 0.045, "frequency": 2,
      "day_count": "ACT/ACT ICMA", "business_day_convention": "Modified Following",
      "calendar": "US", "settlement_days": 1
    }
  }'

# 4. Cash-flow schedule, Risk, and Batch
curl -s -X POST http://localhost:8000/schedule \
  -H "Content-Type: application/json" \
  -d '{"valuation_date":"2026-12-05","ytm":0.05,"term_sheet":{"id":"UST-2030","issuer":"US Treasury","currency":"USD","face_value":1000,"issue_date":"2025-01-15","maturity_date":"2030-01-15","coupon_type":"fixed","coupon_rate":0.045,"frequency":2,"day_count":"ACT/ACT ICMA","business_day_convention":"Modified Following","calendar":"US","settlement_days":1}}'

curl -s -X POST http://localhost:8000/risk \
  -H "Content-Type: application/json" \
  -d '{"valuation_date":"2026-12-05","ytm":0.05,"shift_bps":25,"term_sheet":{"id":"UST-2030","issuer":"US Treasury","currency":"USD","face_value":1000,"issue_date":"2025-01-15","maturity_date":"2030-01-15","coupon_type":"fixed","coupon_rate":0.045,"frequency":2,"day_count":"ACT/ACT ICMA","business_day_convention":"Modified Following","calendar":"US","settlement_days":1}}'

curl -s -X POST http://localhost:8000/price/batch \
  -H "Content-Type: application/json" \
  -d '{"valuation_date":"2026-12-05","yields":[0.05],"bonds":[{"id":"UST-2030","issuer":"US Treasury","currency":"USD","face_value":1000,"issue_date":"2025-01-15","maturity_date":"2030-01-15","coupon_type":"fixed","coupon_rate":0.045,"frequency":2,"day_count":"ACT/ACT ICMA","business_day_convention":"Modified Following","calendar":"US","settlement_days":1}]}'

# 5. Elasticity fit, Trade-off curve, Benchmarks, Invariants
curl -s -X POST http://localhost:8000/elasticity/fit \
  -H "Content-Type: application/json" \
  -d '{"prices":[95,98,100,102,105],"volumes":[552,520,500,480,453],"model":"constant_elasticity","price_range":[90,110]}'

curl -s -X POST http://localhost:8000/elasticity/curve \
  -H "Content-Type: application/json" \
  -d '{"demand":{"model_type":"constant_elasticity","q0":500,"p0":100,"elasticity":2.0,"r_squared":0.99,"n":5},"valuation_date":"2026-12-05","target_raises":[400000,500000],"price_range":[80,120],"term_sheet":{"id":"UST-2030","issuer":"US Treasury","currency":"USD","face_value":1000,"issue_date":"2025-01-15","maturity_date":"2030-01-15","coupon_type":"fixed","coupon_rate":0.045,"frequency":2,"day_count":"ACT/ACT ICMA","business_day_convention":"Modified Following","calendar":"US","settlement_days":1}}'

curl -s http://localhost:8000/benchmark
curl -s http://localhost:8000/invariants
```

</details>

---

## Tests & Benchmarks

```bash
make test     # Python pytest + Hypothesis + QuantLib cross-checks + Vitest
make bench    # Benchmarks 1k/10k/100k bonds into benchmarks/results.json (<30s)
make lint     # Python bytecode compile check + ESLint + TypeScript + Vite build
```

---

## Key Design Decisions

- **Dual-path precision:** Single-bond endpoints run in a 34-digit `Decimal` context (`ROUND_HALF_EVEN`, rounded to `1e-12` with `clean = dirty - accrued`); `/price/batch` runs in vectorized `float64` NumPy matching the `Decimal` path within `3e-12` across 10,000 random bonds.
- **Unadjusted accrual vs adjusted payment:** Accrual periods remain unadjusted (preserving par at `yield == coupon_rate` on coupon dates), while payment dates adjust by `business_day_convention`.
- **Street fractional-period discounting:** Uses remaining period fraction `w` and unit increments (`w + i`) rather than QuantLib's payment-date `yearFraction(settle, cf_date)` discounting.
- **Pure-Python Student-$t$ CIs:** Incomplete-beta bisection computes exact `t_{0.975, n-2}` quantiles without adding SciPy to the runtime image.
