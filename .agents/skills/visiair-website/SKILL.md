---
name: visiair-website
description: Modify and verify VisiAir pages, shared branding, dashboard widgets, camera controls and user management in this repository.
---

# VisiAir website

Start from the repository root. Read `AGENTS.md`, then query `graphify` for the page or component you are changing. For frontend work, also read `frontend/AGENTS.md` and the relevant Next.js guide in `frontend/node_modules/next/dist/docs`.

## Where to edit

- `frontend/src/app` groups routes. Authenticated pages sit under `(office)` and use `components/office-shell.tsx` for navigation and layout. Page behavior lives in `src/features`.
- `components/brand.tsx` provides the VisiAir name and reusable pulse logo. Next.js loads `src/app/icon.png`, `apple-icon.png` and `favicon.ico` for browser icons. `styles/visiair.css` provides the current colors, layout refinements and responsive styles.
- `features/landing/product-preview.tsx` renders the illustrated CO₂ and temperature chart on the landing and login pages. Keep its demo label. Live and stored sensor readings use the separate monitoring components.
- `components/camera-panel.tsx` shares selection and preview between monitoring and the vision dataset. The Flask worker owns the capture device. Device discovery and selected camera live under `/api/camera/`, with the choice stored through `backend/settings_store.py`. When no camera delivers frames, show the waiting state.
- `/users` renders `features/auth/user-management.tsx`. Flask routes in `backend/member_accounts.py` and `backend/admin_auth.py` enforce administrator permissions and CSRF. Keep local administrator credentials managed through `backend/manage_admin.py`. Use isolated account data when testing mutations.

## Verify the affected flow

- Run `npm.cmd run typecheck` from `frontend`. Use `npm.cmd run test:e2e` for browser checks and `python -m unittest discover -s tests` from `backend` for backend changes.
- Check page layout at a narrow and wide viewport. Verify keyboard operation for menus and dialogs. Keep the sidebar scrollable through the wheel, touch, and keyboard focus while the scrollbar is hidden.
- Use `npm.cmd run build:compat` for a Windows host where native SWC is blocked. Compose uses PostgreSQL and MQTT and builds with `docker compose up -d --build` from the repository root. A camera must be accessible to the Flask process in the runtime you are checking.
- Run `.\graphify.cmd update .` after code changes.
