# High-Precision Bond Pricing Engine

A deterministic, high-throughput fixed-income analytics engine and web workbench built with Python 3.12, NumPy, Pydantic v2, FastAPI, and React 18. It implements institutional day-count fractions, JSON-backed holiday calendars, backward cash-flow schedules, a 34-digit `Decimal` reference pricer and yield solver, a chunked vectorized NumPy batch engine (100k+ bonds), risk analytics (effective duration/convexity, key-rate durations, Z-spread), and bond demand elasticity modeling.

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

## Project Layout

```text
yubi-challenge-bond-pricing/
  README.md
  SUBMISSION.md
  Dockerfile
  Makefile
  requirements.txt            # Pinned runtime deps (==)
  requirements-dev.txt        # Pinned test/dev deps (pytest, hypothesis, QuantLib)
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

## API Examples (`curl`)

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

## Tests & Benchmarks

```bash
make test     # Python pytest + Hypothesis + QuantLib cross-checks + Vitest
make bench    # Benchmarks 1k/10k/100k bonds into benchmarks/results.json (<30s)
make lint     # Python bytecode compile check + ESLint + TypeScript + Vite build
```

## Key Design Decisions

- **Dual-path precision**: Single-bond endpoints run in a 34-digit `Decimal` context (`ROUND_HALF_EVEN`, rounded to `1e-12` with `clean = dirty - accrued`); `/price/batch` runs in vectorized `float64` NumPy matching the `Decimal` path within `3e-12` across 10,000 random bonds.
- **Unadjusted accrual vs adjusted payment**: Accrual periods remain unadjusted (preserving par at `yield == coupon_rate` on coupon dates), while payment dates adjust by `business_day_convention`.
- **Street fractional-period discounting**: Uses remaining period fraction `w` and unit increments (`w + i`) rather than QuantLib's payment-date `yearFraction(settle, cf_date)` discounting.
- **Pure-Python Student-t CIs**: Incomplete-beta bisection computes exact `t_{0.975, n-2}` quantiles without adding SciPy to the runtime image.
