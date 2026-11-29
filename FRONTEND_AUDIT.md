# Frontend audit — 20 November 2026

## Scope reviewed

The Django templates implement three surfaces: public marketing/login, tenant self-service, and role-aware administration/staff operations. Shared templates are `templates/base.html`, `templates/tenant_base.html`, and `templates/admin_portal/base.html`; shared presentation is split between inline styles, Tailwind CDN utilities, `admin.css`, `ux-system.css`, and landing/login styles.

## Findings and prioritisation

| Priority | Finding | Resolution |
| --- | --- | --- |
| High | Shared tokens were duplicated and contradicted each other; some pages inherited highly rounded, gradient-heavy treatments. | Added a documented semantic token layer and a final shared stylesheet loaded by both portals. |
| High | Admin navigation was visually dominant and dense, making operations pages feel less task-focused. | Normalized the rail, active state, spacing, and mobile drawer treatment. |
| High | Global validation injected low-contrast inline red/green styling and did not announce errors. | Replaced inline styling with semantic classes and `aria-live` feedback. |
| Medium | Focus treatment was inconsistent across templates and icon buttons could be hard to identify by keyboard users. | Added a robust global `:focus-visible` rule and labelled the mobile navigation control. |
| Medium | Large tables and form layouts needed more predictable small-screen containment. | Standardized table scrolling, action wrapping, grid collapse, and form controls. |
| Medium | The login page used visual effects unrelated to sign-in and client validation could reject valid existing credentials. | Reduced it to essential, server-compatible validation and added accessibility metadata. |
| Low | Tailwind CDN, inline styles, and legacy stylesheet duplicates remain. | Kept them to avoid a risky template-wide rewrite; the new final layer takes precedence. A future migration should compile Tailwind and retire legacy overrides incrementally. |

## Constraints

No backend contract, database, permission, or business-rule changes are made. The audit intentionally does not invent dashboard data or replace current workflows with decorative widgets.

## QA execution — 20 November 2026

### Browser checks completed

- Public home: rendered at desktop and 390px mobile widths. The landing page initially had horizontal overflow from the decorative hero watermark and CTA glow. It was corrected by containing decorative overflow within the landing wrapper and hero.
- Public interactions: carousel next control advances from property image 1 to 2; the mobile navigation opens and updates `aria-expanded` from `false` to `true`.
- Public accessibility smoke test: one `h1`, no images without `alt`, and no unnamed buttons found on the landing page.
- Access control: 31 primary tenant, maintenance, payment, water, administrator, content, reporting, and operations GET routes redirect unauthenticated visitors to `/login/?next=...` rather than exposing protected data or failing.

### Not executable in this environment

Authenticated tenant, administrator, and staff page rendering and end-to-end form submission remain unverified. The active server has no supplied test account, the repository SQLite database contains no tables, and the checked-in virtual environment references an unavailable Python installation. No credentials were guessed or production data modified.

### Outstanding QA risks

| Severity | Item | Next action |
| --- | --- | --- |
| Medium | Authenticated role-specific pages and realistic table/form states are not browser-verified. | Provide disposable tenant, staff, and admin test accounts or a populated local test database. |
| Medium | Tailwind is served by CDN, which emits a production warning in browser console. | Compile Tailwind into the static build before deployment. |
