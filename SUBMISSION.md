# Submission copy (paste into the form)

> Replace `<GITHUB_URL>` and `<AMPLIFY_URL>` below before submitting!

## What does your project do?
Dhoop (धूप) answers a question every North-Indian household asks every winter morning: *"Where will the sun actually land today?"*

Starting from one real moment — dadi at 9 AM looking for a sunny corner of the terrace while the laundry stays damp for a third day running — pick any building on a street or satellite map. Dhoop pulls real building footprints from OpenStreetMap (with automatic Overpass mirror fallback), computes the sun's exact position hour by hour for the chosen date, casts 3D shadows across a 120 m × 120 m grid (treating rooftops and terraces as elevated surfaces), and paints an interactive sunlight and shadow map.

You immediately see:
- The **best sunny corner** (both on the shadow canvas and pinned directly on the satellite map), its contiguous sun window, total sun hours, and whether it is a terrace or ground level.
- Your **clicked spot's** sun window right next to it, so you can compare your terrace against nearby roofs.
- A **laundry drying forecast** with an hourly timeline combining direct sunlit hours with Open-Meteo cloud cover and humidity to estimate when light cotton clothes will dry.
- An **Ask Dhoop** advisor powered by Amazon Bedrock (Nova Lite) that answers questions like *"where should dadi sit tomorrow morning?"* using only the computed numbers — never inventing times or data.

Who it's for: families with elders (joint warmth, vitamin D), hostel/PG residents hanging laundry, students picking a sunny study corner, and anyone dealing with damp winter clothes. Why it's different: it models the real 3D geometry of your neighbourhood, not a city-wide forecast — so two terraces 40 m apart get different answers.

Built during Winter Hacks (Dec 17–20, 2026). Repo: <GITHUB_URL> · Live: <AMPLIFY_URL>

## How did you use AWS?
- **AWS open source tool:** **AWS SAM CLI** — `sam build`, `sam local start-api` for local testing, and `sam deploy --guided` to ship the entire backend as infrastructure-as-code (`template.yaml`).
- **AWS services:**
  - **AWS Lambda (Python 3.12)** — runs the NOAA solar position math, ray-marching shadow engine, Overpass fetcher, and advisor with zero external pip dependencies.
  - **Amazon API Gateway (HTTP API)** — exposes `GET /sun` and `POST /advise` with CORS configured.
  - **Amazon DynamoDB** — caches computed sunlight grids keyed by `lat|lon|date` with a 7-day TTL, cutting repeat queries from ~8–10 s (live Overpass) to tens of milliseconds.
  - **AWS Amplify Hosting** — serves the zero-build Leaflet + Canvas frontend (`web/`).
  - **Amazon Bedrock (Nova Lite)** — powers the grounded advisor via the `converse` API (`apac.amazon.nova-lite-v1:0`), with a clean rule-based fallback if model access isn't enabled.
  - **Amazon CloudWatch** — Lambda logs and troubleshooting.
- **IAM:** Least-privilege via SAM `DynamoDBCrudPolicy` and a scoped Bedrock `InvokeModel` policy for the configured inference profile and Nova Lite foundation model.
- **Testing:** 18 automated offline unit tests (`python -m unittest discover -s tests -v`) covering solar geometry, shadow direction, caching, error handling, and Bedrock mocking.

**AI tools used:** Claude (Anthropic) for initial code scaffolding; Gemini / Antigravity (Google) for backend/frontend enhancements, test suite, and deployment review.

## 3-minute video script (stay under 3:00!)
- **0:00–0:20 (Problem & moment):** Dadi at 9 AM looking for winter sun, laundry damp for the third day. Show why city weather forecasts can't tell you *which corner of your terrace* gets dhoop.
- **0:20–1:10 (Live demo):** Open `<AMPLIFY_URL>` → switch to **Satellite view** → pick your terrace (or Delhi quick-jump) → click **Find my dhoop** → note the amber `Live OpenStreetMap · Xs` badge. Hit **Play** to watch winter shadows sweep north as the sun arrow moves along the arc. Point out the gold best-spot pin on the map, hover tooltip (`Terrace`), clicked-spot comparison, and green **dry-by hour** in the hourly timeline.
- **1:10–1:30 (Cache hit proof):** Click **Find my dhoop** a second time on the same spot → highlight the green `DynamoDB cache hit · XX ms` badge (dramatically faster!).
- **1:30–1:55 (Ask Dhoop / Bedrock):** Tap `"Where should dadi sit?"` → show the grounded answer and the `Amazon Bedrock · Nova Lite` badge.
- **1:55–2:40 (AWS Console & SAM CLI):** Show `template.yaml` briefly, then flip quickly through AWS Console tabs: Lambda (`DhoopFn`), API Gateway (`GET /sun`, `POST /advise`), DynamoDB (`Items` showing cached `lat|lon|date` entry with TTL), Amplify app, and Bedrock model access.
- **2:40–3:00 (Learnings & next steps):** Winter sun geometry (38° elevation due south in Delhi), keeping Lambda well inside the 29 s HTTP API limit with Overpass fallback + DynamoDB caching, and what's next (Strands Agents multi-step planner, tree canopy shadows, balcony modelling).
