# Crop Recommender — Crop decision support

A simple HTML/CSS/JavaScript frontend that calls your existing Render crop model API through a small FastAPI companion server. The companion server stores submitted field inputs, predictions and soil records in MongoDB Atlas.

## Included
- Crop recommendation form using the exact 11 model input fields.
- Dataset category dropdowns for Soil, Season and Secondary_Season.
- Observed dataset range warnings for numeric inputs.
- Top-three prediction cards and model confidence display.
- Profit calculator using farmer-entered yield, price and cost assumptions.
- Dataset-boundary screening radar (explicitly not a crop-failure probability).
- Soil reading history stored in MongoDB (not a fabricated future forecast).
- What-if scenario runner.
- Recommendation history stored in MongoDB.
- Crop Doctor with optional LLM responses when `OPENAI_API_KEY` is configured; safe rule-based fallback when no key is set.

## Important architecture note
A browser-only HTML page must not connect directly to MongoDB because that would expose database credentials. The included `server.py` is the secure middle layer:
Browser -> companion FastAPI -> your existing Render model API
                         -> MongoDB Atlas

The Render URL you supplied is used as `MODEL_API_URL`. The existing model API response format is expected to contain:
`{"recommendations":[{"crop":"...","confidence":12.34}, ...]}`

## Run locally
1. Install Python 3.10+.
2. Open a terminal in this folder.
3. Create and activate a virtual environment (optional but recommended).
4. Install packages:
   `pip install -r requirements.txt`
5. Copy `.env.example` to `.env`, then set your real MongoDB Atlas URI.
6. Load environment variables before running. On macOS/Linux:
   `export $(grep -v '^#' .env | xargs)`
   Do not commit `.env` or share it.
7. Start the companion server:
   `uvicorn server:app --reload --port 8001`
8. Open `index.html` with a local static server. For example:
   `python -m http.server 5500`
   Then visit `http://127.0.0.1:5500`.

The frontend defaults to `http://127.0.0.1:8001`. To use a deployed companion API instead, open browser developer console and run:
`localStorage.setItem("Crop Recommender_api_base", "https://YOUR-COMPANION-API.onrender.com")`
Then reload the page.

## Deploy
Deploy the companion API (not just the static frontend) to Render as a separate Web Service:
- Root directory: this project folder
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn server:app --host 0.0.0.0 --port $PORT`
- Environment variables: `MODEL_API_URL`, `MONGO_URI`, `DB_NAME`

Host the static files (`index.html`, `styles.css`, `app.js`) on any static hosting service. Set `Crop Recommender_api_base` to the deployed companion API URL as shown above. Restrict CORS `allow_origins` in `server.py` to your actual frontend domain before public release.

## Optional LLM Crop Doctor\nSet `OPENAI_API_KEY` as a secret environment variable on your companion API host to enable LLM-generated general guidance. Optionally set `OPENAI_MODEL`. Never place the key in `app.js` or any frontend file. Without a key, the Crop Doctor uses the built-in rule-based checklist and reports that mode in its API response. The assistant is not a substitute for local agronomic diagnosis.\n\n## MongoDB collections
Database: `Crop Recommender`
- `recommendations`: submitted model inputs, model recommendations and timestamp.
- `soil_records`: dated N/P/K/pH/Carbon readings.

## Dataset ranges used for warnings
These are min/max values observed in the uploaded 3,100-row CSV. They are not universal safe agronomic limits:
- Temperature: 9.944994759 to 54.77993503
- Humidity: 10.19958939 to 99.64634809
- Rainfall: 20.75707821 to 385.086491
- PH: 3.686161562 to 9.407343312
- Nitrogen: 50.58 to 96.1975
- Phosphorous: 32.8965 to 149.099313
- Potassium: 41.8415 to 149.22425
- Carbon: 0.5 to 2.5

Categories:
- Soil: Acidic Soil, Alkaline Soil, Loamy Soil, Neutral Soil, Peaty Soil
- Season: Kharif, Perennial, Rabi, Year-round, Zaid
- Secondary_Season: Kharif, Rabi, Zaid

## Honest limitations
- Confidence is the model's `predict_proba` output, not a guarantee of accuracy.
- Profit estimates depend entirely on user-entered yield, selling price and costs.
- Risk radar only screens proximity to observed training-data boundaries; it does not estimate actual crop failure.
- Soil tracker shows stored measurements; it does not predict future soil health.
- Crop Doctor uses an LLM only when the server-side API key is configured; otherwise it falls back to a transparent rule-based checklist. LLM output is general guidance, not a verified diagnosis.
- The existing model endpoint may take time to wake on a free hosting tier. Check `/health` and `/docs` if requests fail.
