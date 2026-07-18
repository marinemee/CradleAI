# Cradle AI Frontend

A responsive dashboard for baby monitor video analysis.
Connects to the FastAPI backend via REST API with CORS.

## Color Palette

- Night blues: `#060B1A`, `#0B1330`, `#121C43`, `#1B2A5C`
- Sky blues: `#35529E`, `#6FA8DC`
- Baby blues: `#A9D8F5`, `#E4F3FC`
- Accents: `#F5B8C4` (cry), `#C9B6F2` (move), `#8FE3C0` (adult)
- White: `#FBFDFF`

## Running locally

```bash
cd frontend
python -m http.server 8001
```

Visit `http://localhost:8001`. By default the frontend calls the backend at
`http://localhost:8000`; set `window.CRADLE_API_URL` before `js/api.js` loads
to point at a different backend (for example, a deployed Render URL).

See `/docs` at the repo root for API documentation and setup instructions.
