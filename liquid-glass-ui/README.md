# ARGUS — Liquid Glass UI

A second, independent frontend for ARGUS built with the
[Liquid Glass](https://liquidglass.onemorethink.dev/docs) component kit (React 19 + Tailwind v4 + WebGL2).
It talks to the **unchanged** Python backends; nothing outside this folder was modified.

| Page | Replaces | Backend |
|---|---|---|
| `/` (Ask · Schema · Graph · Memory · Pipeline) | `argus/web/static/index.html` | `python run.py` → :8000 |
| `/demo.html` (Explorer · Schema Graph · Drift Detection) | `demo/static/index.html` | `python demo/run.py` → :7860 |

Vite proxies `/api/*` → :8000 and `/demo-api/*` → :7860 (rewritten to `/api/*`), so the backends need no CORS changes.

## Run

```bash
# 1. backends (from the repo root, as before)
pip install -r requirements.txt
python run.py                 # main backend, :8000
python demo/run.py            # demo backend, :7860  (Windows + redirected output: set PYTHONIOENCODING=utf-8)

# 2. this UI
cd liquid-glass-ui
npm install
npm run dev                   # http://127.0.0.1:5173/  and  /demo.html
npm run build && npm run preview   # production build, served on :4173 with the same proxy
```

Optional `.env` (see `.env.example`): `ARGUS_API_TARGET`, `ARGUS_DEMO_API_TARGET`, `PORT`, `PREVIEW_PORT`.
LLM keys etc. stay in the backend's own `.env`, as before.

## Layout

```
src/components/liquid-glass/   the kit, copied verbatim (commit 54339a3, MIT) — do not edit
src/lib/                       API client, types (from the Python models), formatting, theme, hash routing
src/ui/                        design system: plain panels/pills/tables + glass StatTile/ThemeToggle
src/apps/argus/                main app: useArgus (all API calls) + one file per view
src/apps/demo/                 demo app: useDemo (API calls + SSE) + one file per view
```

Liquid Glass components used: GlassButton, GlassActionButton, GlassTabs, GlassCard, GlassButtonGroup,
GlassInput (+ GlassInputError), GlassSelect, Checkbox, GlassDialog, GlassToaster/toast.
