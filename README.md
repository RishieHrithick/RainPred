# ☀ Dhoop (धूप) — where will the winter sun actually land?

In a North-Indian winter, sunshine is a scarce daily resource: dadi's joint pain, vitamin D, wet laundry hanging for three days, damp rooms, and studying on the terrace.

Dhoop pulls **real OpenStreetMap building footprints** around any point you click, computes **NOAA solar position** hour by hour (8:00–17:00 IST), **casts 3D shadows** across a 120 m × 120 m grid (rooftops/terraces included at their building height), and highlights both your clicked spot and the single best sunny corner — plus a **laundry drying forecast** using Open-Meteo cloud cover and humidity.

An **Amazon Bedrock (Nova Lite)** advisor turns those exact computed numbers into warm, grounded advice (e.g., *"where should dadi sit tomorrow morning?"*).

## Features
- **Interactive Satellite + Street map** (Leaflet + Esri World Imagery / OSM) with 120 m study box and pulsing gold best-spot pin.
- **Real-time shadow engine** (`20 × 20` grid, 6 m cells) with height-shaded footprints, sun-path arc, compass rose, scale bar, **Play/Pause shadow animation**, and cell hover tooltip (`Terrace` vs `Ground`, height, sun hours).
- **Contiguous sun windows & surface awareness** — distinguishes rooftops/terraces from ground alleys and never merges two disjoint sunlit stretches into one fake window.
- **Overpass mirror fallback** — tries `overpass-api.de`, then `overpass.kumi.systems`, so live demos stay resilient.
- **Hourly drying timeline** — combines direct sunlit hours with Open-Meteo cloud cover and humidity to estimate the cotton kurta dry-by hour.
- **Live cache observability** — displays `Live OpenStreetMap · Xs` vs `DynamoDB cache hit · X ms`.
- **Grounded Bedrock advisor** — quick-tap prompt chips, source badge (`Amazon Bedrock · Nova Lite` vs `Rule-based fallback`), and strict prompt grounding.

## Architecture
```text
Browser (AWS Amplify Hosting: Leaflet + Canvas)
   │  ├── Open-Meteo API (hourly cloud cover & humidity)
   ▼
Amazon API Gateway (HTTP API: GET /sun, POST /advise)
   ▼
AWS Lambda (Python 3.12 — src/app.py, zero external pip deps)
   ├── Amazon DynamoDB (cache keyed by lat|lon|date, TTL 7 days)
   ├── OpenStreetMap Overpass API (+ fallback mirror)
   └── Amazon Bedrock Runtime (Converse API — apac.amazon.nova-lite-v1:0)
```

## AWS Stack
- **AWS open source tool:** **AWS SAM CLI** (`sam build`, `sam local start-api`, `sam deploy`).
- **AWS services:** AWS Lambda, Amazon API Gateway (HTTP API), Amazon DynamoDB, AWS Amplify Hosting, Amazon Bedrock (Nova Lite), Amazon CloudWatch.
- **Least-privilege IAM:** Scoped via SAM policy templates (`DynamoDBCrudPolicy` + Bedrock `InvokeModel` for the configured Nova Lite model / inference profile).

## Project layout
- `src/app.py` — NOAA solar position, OSM Overpass fetcher with fallback, ray-marching shadow engine, DynamoDB cache, Bedrock advisor.
- `template.yaml` — AWS SAM infrastructure-as-code template.
- `web/index.html` — Zero-build frontend ready for AWS Amplify drag-and-drop hosting.
- `tests/test_app.py` — Zero-dependency `unittest` suite (18 tests).
- `SUBMISSION.md` — Ready-to-paste submission writeup + 3-minute demo video script.

## Run tests locally
```bash
python -m unittest discover -s tests -v
```

## Deploy to AWS
```bash
# 1. Build and deploy in ap-south-1 (Mumbai)
sam build
sam deploy --guided

# 2. Copy the ApiUrl output into web/index.html:
#    const DEFAULT_API = "https://xxxxx.execute-api.ap-south-1.amazonaws.com";
#    (You can also test temporarily with web/index.html?api=https://...)

# 3. Enable Amazon Nova Lite in the Amazon Bedrock console (Model access, ap-south-1).
#    If unavailable, Dhoop gracefully falls back to a deterministic rule-based answer.

# 4. AWS Amplify Console → Create new app → Deploy without Git → drag & drop the web/ folder.
```

## Local API testing (optional)
```bash
sam local start-api
# Open web/index.html?api=http://127.0.0.1:3000
```

## Honest limits
- Buildings without OSM `height` or `building:levels` tags default to `9.0 m` (~3 floors); the UI flags how many heights were estimated.
- Trees, parapet walls, and balconies are not modelled.
- Laundry dry-by hour is a practical heuristic combining direct sun, cloud cover, and relative humidity.

## AI tools disclosure
Built with assistance from **Claude (Anthropic)** for initial scaffolding and **Gemini / Antigravity (Google)** for frontend/backend upgrades, test suite, and deployment hardening — reviewed and deployed by the team.
