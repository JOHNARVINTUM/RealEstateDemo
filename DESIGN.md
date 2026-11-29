# RealEstate360+ product interface

## Product and users

RealEstate360+ is a residential property-management portal. Tenants use it to understand what they owe, pay, follow announcements, and request maintenance. Administrators manage occupancy, billing, payments, maintenance, water, and property content. Staff have a deliberately narrower, maintenance-focused workspace.

## Design thesis

The portal uses a **calm operations desk** direction: a warm paper-like workspace, high-contrast ink, and a single indigo action color. Information is structured around the next decision rather than decoration. The signature move is the slim indigo navigation rail and matching left-edge markers on primary information panels; it gives long, data-heavy pages a reliable visual anchor without turning every item into a card.

## Tokens

| Token | Value | Use |
| --- | --- | --- |
| `--re-ink` | `#18223a` | Headings, navigation, primary actions |
| `--re-action` | `#3158b8` | Links, focus, primary actions |
| `--re-canvas` | `#f5f5f1` | Application background |
| `--re-surface` | `#ffffff` | Panels, tables, dialogs |
| `--re-surface-muted` | `#eef0f4` | Table headers, subdued sections |
| `--re-text` / `--re-muted` | `#1f2937` / `#526176` | Body and supporting text |
| `--re-line` | `#d7dde6` | Borders and dividers |
| `--re-success` / `--re-warning` / `--re-danger` | `#157347` / `#a85b00` / `#b42318` | Status only |

Spacing uses a 4px base: 4, 8, 12, 16, 24, 32, 48, 64. The base radius is 8px; panels use 12px. Shadows are restrained and reserved for floating layers. Outfit is used for headings and interface controls; Poppins remains the body font where already loaded.

## Components

- **Primary action:** solid indigo, 44px minimum height, one per task context.
- **Secondary action:** white with an ink border; destructive actions keep a semantic red treatment and use the existing confirmation dialog.
- **Forms:** persistent labels; 44px controls; an indigo focus ring; errors use text and an icon-independent border treatment.
- **Tables:** horizontal scroll is contained within the table wrapper on small screens; headers are compact, numeric cells should be right-aligned by the existing page templates where possible.
- **Status:** compact, sentence-case pills with text labels; color reinforces, never replaces, the label.
- **Empty states:** neutral panel with a precise next step, never fake data.

## Responsive behaviour

At 1024px, dashboard columns collapse before content becomes cramped. At 768px, the admin navigation becomes a dialog-like drawer and page actions wrap. At 640px, metric grids are single-column and primary controls become full width. Tables retain their structure and scroll within their own region rather than forcing the page horizontally.

## Accessibility and motion

All focusable controls use a visible 3px focus ring. Interactive controls have a 44px minimum target where practical. Motion is limited to opacity and small transforms, and disabled under `prefers-reduced-motion`. Native elements carry the semantics; ARIA is used only for the existing navigation drawer and dialog behaviour.
