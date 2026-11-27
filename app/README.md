# app/

FastAPI API: auth, jobs, variants, claims, chat, report endpoints. The API never runs heavy work; it adds a job row and reports status.

Subfolders: api/ (routes), core/ (config, security, rate limits), models/ (DB models), services/ (job logic), report/ (Jinja2 + WeasyPrint).
