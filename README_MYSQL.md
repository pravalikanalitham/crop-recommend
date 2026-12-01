# Crop Recommender — MySQL migration

This package replaces MongoDB/PyMongo with MySQL while keeping the existing frontend API contract and the existing Random Forest model API.

## Architecture

Browser (HTML/CSS/JS) -> FastAPI companion API -> existing Render ML API
                                            -> MySQL

The browser must call FastAPI. Never put MySQL credentials in `app.js`, `fields.js`, or any other frontend file.

## Files in this migration

- `server.py`: MySQL-backed FastAPI API, including recommendations, soil history, summary, Crop Doctor and field CRUD.
- `schema.sql`: MySQL database and table definitions.
- `requirements.txt`: Python dependencies (SQLAlchemy + PyMySQL; no PyMongo).
- `.env.example`: environment variable template.

## 1. Create the MySQL database

Use a MySQL 8+ database. You can use a local MySQL server, a managed MySQL service, or a cloud database provider.

In MySQL Workbench or the MySQL command line, run `schema.sql`.

For a local MySQL installation, the commands are typically:

```bash
mysql -u root -p < schema.sql
```

Create a dedicated database user instead of using the root account:

```sql
CREATE USER 'crop_user'@'%' IDENTIFIED BY 'choose-a-strong-password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX
ON crop_recommender.* TO 'crop_user'@'%';
FLUSH PRIVILEGES;
```

Restrict the host and network access for your deployment provider where possible. Do not expose MySQL publicly without network controls and TLS.

## 2. Configure the backend

Python 3.10+ is recommended.

```bash
python -m venv .venv
```

Activate it:

- Windows PowerShell: `.venv\\Scripts\\Activate.ps1`
- macOS/Linux: `source .venv/bin/activate`

Install dependencies:

```bash
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and set `DATABASE_URL` and `MODEL_API_URL`.

Connection string format:

```text
mysql+pymysql://USERNAME:PASSWORD@HOST:3306/crop_recommender
```

If the password contains reserved URL characters (for example `@`, `:`, `/`, `#`, or `%`), URL-encode the password. Keep `.env` out of Git.

The supplied `server.py` loads the local `.env` file using `python-dotenv`. On a hosting provider, configure the same values in the service's environment-variable settings instead.

Start the backend:

```bash
uvicorn server:app --reload --host 127.0.0.1 --port 8001
```

Check:

- `http://127.0.0.1:8001/`
- `http://127.0.0.1:8001/health`
- `http://127.0.0.1:8001/docs`

The health response should show `"mysql": true` and, once the model service responds, `"model_api": true`.

The API creates missing tables at startup using SQLAlchemy. Running `schema.sql` first is still recommended so the database and permissions are explicit.

## 3. Connect the frontend

Keep `index.html`, `styles.css`, `app.js`, and `fields.js` in the same frontend folder.

Make sure the scripts load in this order near the end of `index.html`:

```html
<script src="fields.js"></script>
<script src="app.js"></script>
```

Serve the frontend rather than opening `index.html` as a `file://` URL:

```bash
python -m http.server 5500
```

Open `http://127.0.0.1:5500`.

The frontend should send requests to the FastAPI base URL, not directly to MySQL and not directly to the ML service. Your existing `fields.js` already defaults to `http://127.0.0.1:8001`. If `app.js` has its own API base setting, set it to the same value. The existing `fields.js` setting is:

```javascript
localStorage.setItem("Crop Recommender_api_base", "http://127.0.0.1:8001");
```

Run that in the browser developer console, then reload the page.

## 4. Request/data flow

1. Farmer enters soil and climate values in the frontend.
2. `app.js` sends JSON to `POST /api/recommend`.
3. FastAPI forwards only the model input fields to `MODEL_API_URL/recommend`.
4. FastAPI returns the prediction to the frontend.
5. If saving is enabled, FastAPI stores the inputs, prediction result, timestamp and optional field ID in MySQL.
6. Soil readings use `POST /api/soil`; farm history reads `GET /api/history` and `GET /api/soil`.
7. Field management uses `GET/POST /api/fields`, `PUT/DELETE /api/fields/{id}`.

## 5. Deploy

Deploy the FastAPI backend as a separate Web Service (for example, on Render):

- Root directory: backend/project folder containing `server.py` and `requirements.txt`
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn server:app --host 0.0.0.0 --port $PORT`

Set these environment variables in the backend service:

- `MODEL_API_URL`: your existing deployed Random Forest model API URL
- `DATABASE_URL`: connection URL supplied by your MySQL provider
- `CORS_ORIGINS`: exact deployed frontend origin, such as `https://your-frontend.example`
- `OPENAI_API_KEY`: optional; only if you want the LLM Crop Doctor
- `OPENAI_MODEL`: optional

Use a managed MySQL provider that permits connections from your backend host. Configure its allowed network/IP access and TLS requirements according to that provider. If the provider offers a private connection URL for services in the same network, prefer it. Do not put the database URL in frontend hosting settings or client-side JavaScript.

Host the static frontend separately (for example, a static site host). Upload `index.html`, `styles.css`, `app.js`, `fields.js`, and `logo.png`.

Update the API base used by both frontend scripts to the deployed FastAPI URL. In `fields.js`, change the fallback base or set this browser key before using the site:

```javascript
localStorage.setItem("Crop Recommender_api_base", "https://YOUR-BACKEND.onrender.com");
```

If `app.js` defines a separate API base, update it to the same backend URL. Then set `CORS_ORIGINS` on the backend to the exact frontend origin (no trailing slash). Redeploy the backend after changing environment variables if required by the host.

## 6. Test after deployment

1. Open `https://YOUR-BACKEND/health`; confirm `mysql: true` and `model_api: true`.
2. Open `https://YOUR-BACKEND/docs`; confirm the endpoints are listed.
3. Open the deployed frontend and create a field.
4. Submit a crop recommendation with saving enabled.
5. Add a soil record.
6. Open Farm History and confirm both records appear.
7. Check the `fields`, `recommendations`, and `soil_records` tables in MySQL Workbench or your provider's SQL console.

## Important notes

- The recommendation model input JSON is passed through unchanged to your existing ML endpoint.
- The `field_id` is stored as a relational foreign key. The field selector can attach it to recommendations and soil readings.
- Deleting a field deletes its soil readings; recommendation history is retained and its `field_id` becomes NULL.
- Existing MongoDB data is not automatically copied. If you need the old records, export them from MongoDB and import them into the corresponding MySQL tables with a one-time migration script.
- This backend uses SQLAlchemy `create_all` for initial table creation. For future production schema changes, use a migration tool such as Alembic rather than relying on `create_all`.
- Before public release, add authentication/authorization if multiple farmers will use the system. The current project description says no login is required, so records are not isolated by user.
- Restrict CORS to your real frontend domain in production.
