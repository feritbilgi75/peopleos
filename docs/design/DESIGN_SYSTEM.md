# PeopleOS Design System

Implemented as CSS custom properties in [`frontend/src/styles/tokens.css`](../../frontend/src/styles/tokens.css) and exposed to Tailwind v4 through `@theme` in [`frontend/src/styles/index.css`](../../frontend/src/styles/index.css). Pages use the tokens, never raw hex values.

## 1. Design plan (first pass, review, second pass)

Subject. An HR operating system for a company of 1–20 k employees. Its users spend the day in tables, queues and profiles. Trust and legibility matter more than spectacle. The central idea in this domain is the reporting line: who reports to whom, and who may see what. That shapes the brand mark (people placed on a ring, the "O" of OS). It also shapes the login visual (a reporting tree drawn as a precise line diagram).

First-pass plan and what the review changed:

| Axis | First pass | Review verdict | Final |
|---|---|---|---|
| Background | Warm cream `#F4F1EA` | Generic generated-page default; reads as "editorial", not "enterprise system". | Cool paper `#F5F6F3` with a faint green-grey cast that sits well next to navy. |
| Type | Inter for everything | The default choice for every dashboard. | **Instrument Sans** (variable weight *and width*). Width axis is the type treatment: page titles set slightly condensed (`wdth 88`) and heavier, body at normal width. One family, two voices. |
| Overview page | Four KPI cards with big numbers | SaaS-card kit; and we have no honest numbers for unimplemented modules. | A *scope ledger*: one structured list of the four modules and their features with honest status, plus "what you can access" in plain language. |
| Labels | Uppercase tracked eyebrows over each section | Template chrome. | Sentence-case section titles; status communicated by small pills with a dot, not by labels. |
| Accent use | Blue on buttons, links, charts, icons | Dilutes meaning. | Blue only for the primary action, focus ring, current navigation item and links. |

The strong elements are the dark navigation rail and the login reporting-tree panel. Everything else is quiet: hairline borders, white surfaces and small radii.

## 2. Colour tokens

| Token | Value | Use | Contrast |
|---|---|---|---|
| `--color-paper` | `#F5F6F3` | App background | — |
| `--color-surface` | `#FFFFFF` | Panels, tables, dialogs | — |
| `--color-surface-sunken` | `#EEF0EC` | Table header, input hover | — |
| `--color-ink` | `#172033` | Primary text | 15.3:1 on paper |
| `--color-ink-muted` | `#4D5869` | Secondary text | 7.0:1 on paper (AA, AAA large) |
| `--color-ink-subtle` | `#5F6A79` | Placeholder, meta only | 5.5:1 on white, 4.8:1 on the sunken surface (AA); darkened from #6B7584, which was 4.1:1 on the sunken surface (axe, QA-USE-001) |
| `--color-line` | `#DCE0E4` | Borders, dividers | — |
| `--color-line-strong` | `#C4CAD1` | Input borders | 3:1 non-text vs white |
| `--color-rail` | `#111A2B` | Navigation rail ("night ledger") | — |
| `--color-rail-ink` | `#C9D1DE` | Rail text | 11.6:1 on rail |
| `--color-rail-active` | `#1E2A40` | Active rail item background | — |
| `--color-accent` | `#2F5BEA` | Primary action, focus, links | 5.1:1 on white |
| `--color-accent-hover` | `#2349C8` | — | — |
| `--color-accent-soft` | `#E8EEFD` | Selected rows, info pills | — |
| `--color-success` | `#1F7A4D` / soft `#E5F3EC` | Implemented, approved | 5.4:1 |
| `--color-warning` | `#9A5A06` / soft `#FBF0DF` | Awaiting confirmation | 5.3:1 |
| `--color-danger` | `#B42318` / soft `#FDECEA` | Errors, denied | 6.3:1 |
| `--color-neutral-pill` | `#5A6576` / soft `#EDEFF2` | Neutral states such as draft, closed, hidden or retired. The "Architecture only" scope label also uses it, but no module has that status since 2026-11-28. | 6.0:1 |

The contrast ratios use the WCAG 2.2 relative-luminance formula for the token pairs listed.

## 3. Typography

Family: Instrument Sans Variable, self-hosted via `@fontsource-variable/instrument-sans`. There is no third-party font CDN, so no visitor data leaves the deployment. Fallback: `ui-sans-serif, system-ui`.

Scale: ratio 1.200 (minor third), 16 px base. Line heights follow guidance from *The Elements of Typographic Style*: tighter for display text, about 1.5 for running text.

| Token | Size / line-height | Weight | Width | Use |
|---|---|---|---|---|
| `display` | 32 / 38 | 640 | 88 | Login headline |
| `title` | 24 / 30 | 620 | 90 | Page title |
| `heading` | 18 / 26 | 600 | 95 | Section title |
| `body` | 15 / 23 | 420 | 100 | Running text, table cells |
| `small` | 13 / 19 | 450 | 100 | Meta, helper text |
| `micro` | 12 / 16 | 520 | 100 | Pills, keyboard hints |

Numerals in tables use `font-variant-numeric: tabular-nums`. Running text is capped at `68ch`.

## 4. Spacing, radius, elevation, layout

- Spacing: 4 px base — `1=4, 2=8, 3=12, 4=16, 5=20, 6=24, 8=32, 10=40, 12=48, 16=64`.
- Radius: `--radius-sm 4px` (pills, inputs), `--radius-md 6px` (buttons, panels), `--radius-lg 10px` (dialogs). The radius depends on the element type. It is not one value everywhere.
- Borders: 1 px `--color-line`; inputs `--color-line-strong`.
- Shadows: `--shadow-pop 0 8px 24px -8px rgba(17,26,43,.22), 0 0 0 1px rgba(17,26,43,.06)` for floating layers only (menus, dialogs, palette). Panels have no shadow.
- Layout: rail 248 px (collapsed 64 px) + top bar 56 px + content (`max-width 1180px`, padding 32 px desktop / 16 px mobile). Content is left-aligned.
- Breakpoints: `sm 640`, `md 768` (rail becomes an overlay drawer below), `lg 1024`, `xl 1280`, `2xl 1536`.

## 5. Components (in `frontend/src/components/ui`)

- Button (primary / secondary / ghost / danger; sm, md)
- TextField
- PasswordField (visibility toggle)
- Select (native, styled)
- Dialog
- ConfirmDialog
- DropdownMenu
- Tooltip
- Tabs
- DataTable (sortable header, pagination)
- StatusPill
- Skeleton
- EmptyState
- ErrorState
- Toast
- PwaDock (2026-12-11, FR-ESS-010): a small area at the bottom left (beside the side menu on a wide screen, so it stays away from the toasts on the right) that holds two notices. `UpdateToast` says "Update available" and a tap on it, never a timer, starts the new service worker. `OfflineBanner` says "You are offline" (pages that need data can't load, changes can't be saved) until the connection returns, then "Back online" for a few seconds; online it shows nothing. Both use the shared `.enter` settle and have text, not only an icon. A full offline page replaces the app when nobody is signed in, and then the banner stays quiet.
- CommandPalette (⌘K / Ctrl+K)
- Breadcrumbs
- Kbd

## 6. Interaction states

| State | Treatment |
|---|---|
| Hover | Background shift one step (surface → sunken); no movement |
| Focus | 2 px `--color-accent` ring with 2 px offset, always visible for keyboard (`:focus-visible`) |
| Active / pressed | Background one step darker |
| Disabled | 50 % opacity, `cursor: not-allowed`, still announced |
| Loading | Skeleton matching the final layout; buttons show spinner + keep width |
| Error | Inline message under the field in `--color-danger`, `aria-describedby` linked |

## 7. Icons

Icons come from Lucide: 16 px in tables and buttons, 18 px in navigation, `stroke-width 1.75`. Icons accompany labels. Icon-only buttons have an `aria-label` and a tooltip.

## 8. Motion

Durations: 120 ms (hover and press), 180 ms (menus, rail collapse), 220 ms (dialogs). Easing: `cubic-bezier(.2,.8,.2,1)`. Motion only answers a user action (open, expand, confirm). There is one animated moment: the login reporting tree draws its lines once on load. `prefers-reduced-motion: reduce` turns off all transitions and the draw-in.

## 9. Accessibility requirements

The target is WCAG 2.2 AA. The requirements are:

- Text contrast of at least 4.5:1.
- Visible focus.
- Every input has a label.
- Errors are announced (`role="alert"`).
- A skip-to-content link.
- Landmarks (`nav`, `main`, `header`).
- Dialogs trap focus (Radix).
- Touch targets of at least 36 px (44 px in the mobile navigation).
- No information by colour alone. Pills carry text.

Checks so far are a manual review and Testing Library queries by role. No automated axe audit has been run (see PROJECT_STATUS).

## 10. Brand

Assets are in [`frontend/public/brand/`](../../frontend/public/brand/): `peopleos-mark.svg` (compact mark), `peopleos-wordmark-light.svg`, `peopleos-wordmark-dark.svg` and `favicon.svg`. The mark shows three people placed on a ring, the "O" of OS. One person is highlighted in accent blue. It stands for the employee.
