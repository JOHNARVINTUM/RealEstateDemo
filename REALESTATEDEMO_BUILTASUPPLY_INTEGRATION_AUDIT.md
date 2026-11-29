# RealEstateDemo / BUILTASUPPLY Integration Audit

**Audit type:** Read-only architecture and workflow discovery  
**Audited project:** `C:\Users\John Arvin\Downloads\RealEstateDemo`  
**Date:** 2026-11-14  
**Scope note:** This report is the only artifact created for the audit. No application code, settings, environment files, database records, migrations, or integrations were changed.

## A. Executive summary

RealEstateDemo is a Django rental/property-management application, not a procurement system. It has a real, tested staff-side maintenance workflow: a tenant reports an issue; an administrator reviews, schedules, and assigns it; the assigned staff member updates progress and may suggest a labor/material *cost*; an administrator reviews that amount and may add it to the tenant's RealEstateDemo bill.

That workflow makes the maintenance request update screen the best future BUILTASUPPLY entry point. However, the current `material_cost` is a single aggregate currency amount. There is no materials-list model, supplier/catalog/inventory feature, purchase process, quote process, project/renovation workflow, or procurement order workflow to hand off today.

**Recommended first integration:** an administrator/staff-only outbound “Browse supplies on BUILTASUPPLY” redirect from an accepted, assigned maintenance request. It should carry no request, tenant, unit, cost, or personal data in the URL. This provides a useful operational link while preserving complete independence.

**Recommended second stage:** add a RealEstateDemo-owned, structured maintenance material-requirement list and a deliberate handoff action after authorization. BUILTASUPPLY would receive only a minimized list of descriptions, quantities, units, optional non-sensitive notes, and opaque external references. BUILTASUPPLY would own product selection, pricing, suppliers, inventory, cart, checkout, orders, delivery, refunds, and payouts.

## B. Confirmed RealEstateDemo architecture

### VERIFIED application structure

- The project is Django 6.0.2 with custom authentication (`AUTH_USER_MODEL = "accounts.User"`), PostgreSQL configuration, Django sessions/authentication middleware, CSRF middleware, and WhiteNoise static-file middleware: `RealEstateDemo/settings.py`.
- Installed local apps are `accounts`, `rentals`, `billing`, `announcements`, `maintenance`, `water`, and `payments`, in addition to Django built-ins: `RealEstateDemo/settings.py`.
- The root URL configuration mounts the tenant rental area under `/tenant/`, tenant maintenance under `/maintenance/`, payments under `/payments/`, water under `/water/`, Django admin under `/admin/`, and the staff/admin portal under `/admin-portal/`: `RealEstateDemo/urls.py`.
- The staff portal has role-bearing users (`ADMIN`, `STAFF`, `TENANT`): `accounts/models.py:User`.
- Templates are project-level (`templates/`) with app templates; static assets are project-level (`static/`) and include the admin portal stylesheet/scripts. No procurement-specific static asset was found.
- No `serializers.py` files were found. The only confirmed API-style routes are two unit-data endpoints: `accounts/admin_portal_urls.py` (`api/unit/<str:unit_number>/` and `api/unit/by-id/<int:unit_id>/`). No maintenance or procurement API view was verified.

### Domain ownership in the existing system

| Area | Confirmed responsibility | Status |
|---|---|---|
| Users, roles, sessions, passwords | Custom Django user, Django auth/session stack | VERIFIED |
| Property units and leases | `rentals.Unit`, `rentals.Lease`, admin portal unit/lease views | VERIFIED |
| Maintenance operations | Request, scheduling, assignment, progress, cost suggestion/review | VERIFIED |
| Tenant billing | Monthly bills and maintenance line items | VERIFIED |
| Tenant payments | RealEstateDemo payment models/services, including PayMongo checkout support | VERIFIED |
| Notifications/audit-like history | In-app notifications, Resend email calls, lease contract events, tests | PARTIAL (not a general immutable audit log) |
| Supplier/catalog/inventory/cart/order/delivery/refund/payout | No models, services, URLs, templates, or tests found | MISSING |

## C. Staff-side workflow map

```text
Tenant (TENANT)
  /maintenance/report/
  -> MaintenanceRequest (issue, schedule preference, photo; lease/unit context)
  -> admin notification

Administrator (ADMIN/superuser)
  /admin-portal/maintenance/
  -> review / accept / schedule / assign a STAFF user
  -> accepted work is visible to the assigned staff member

Assigned staff (STAFF)
  /admin-portal/maintenance/<req_id>/update/
  -> set IN_PROGRESS or RESOLVED
  -> optionally suggest diagnosis, repair notes, labor cost and aggregate material cost

Administrator
  same update page
  -> approve, adjust, or reject charge
  -> approved charge is posted to a RealEstateDemo monthly tenant bill
```

The code enforces staff visibility to accepted requests assigned to that staff user (`_visible_maintenance_queryset_for_user`) and locks cost suggestions after review. Administrators retain broader maintenance access.

## D. Maintenance, repairs, renovation, and procurement-related inventory

| Feature | Evidence and actual behavior | Completeness |
|---|---|---|
| Tenant maintenance reporting | Tenant submits title, description, preferred visit time, and optional photo. The app links the active lease where available, auto-classifies category/priority if NLP is available, and creates an admin notification. | VERIFIED |
| Review, schedule, assignment | Admin can accept/reject, choose priority/category, schedule/reschedule, and assign an active staff user. An accepted request requires an assignee. | VERIFIED |
| Staff work execution | Assigned staff can see only accepted assigned work and change progress to `IN_PROGRESS`/`RESOLVED`. | VERIFIED |
| Repair diagnosis and cost suggestion | Staff can store diagnosis, repair notes, labor cost, and one aggregate `material_cost`; `suggested_total` is computed. | VERIFIED |
| Admin repair-charge review | Admin can approve as-is, approve a changed total, or mark no charge. Approved amounts are posted/queued against tenant billing. | VERIFIED |
| Repair materials list | Only a scalar `material_cost` exists. No individual item, quantity, unit, SKU, catalog match, selected supplier, or procurement state exists. | MISSING |
| Repair/renovation management | “Repair” is maintenance terminology and cost messaging; no renovation model, screen, workflow, or test was found. | MISSING |
| Work order | Assignment/progress resembles an operational work order, but there is no distinct work-order model or workflow. | PARTIAL |
| Contractor/vendor management | No contractor or vendor model, view, route, template, or service was found. | MISSING |
| Expenses/budgets/estimates/quotations | A repair cost suggestion exists; it is not a supplier quote, budget, expense ledger, or line-item estimate. | PARTIAL (aggregate internal cost only) |
| Property repair materials list | Units have descriptions/amenities and maintenance is lease/unit-linked, but no property-level repair-material workflow exists. | MISSING |
| Construction/project materials list | No construction or project concept was found. | MISSING |
| Procurement/checkout | No supplier, product, inventory, cart, order, checkout, delivery, refund, wallet, or payout implementation was found. | MISSING |

## E. File and function inventory

| Path | Relevant classes/functions | What is verified |
|---|---|---|
| `RealEstateDemo/settings.py` | `INSTALLED_APPS`, `AUTH_USER_MODEL`, middleware, session/CSRF settings | App composition and separate local session/auth domain. |
| `RealEstateDemo/urls.py` | `urlpatterns` | Root routes and admin portal mounting. |
| `accounts/models.py` | `User`, `User.Role` | ADMIN/STAFF/TENANT roles and custom email login user. |
| `accounts/decorators.py` | `admin_required`, `tenant_required`, `staff_or_admin_required` | Role gate behavior. |
| `accounts/admin_portal_urls.py` | maintenance/staff/unit routes | Staff/admin portal route map. |
| `accounts/admin_maintenance_views.py` | `admin_maintenance`, `admin_update_maintenance`, `_visible_maintenance_queryset_for_user`, `_staff_can_edit_charge`, `_admin_can_review_charge` | Admin/staff list/detail behavior, data visibility, cost authorization, notification triggers. |
| `maintenance/models.py` | `MaintenanceRequest`, `MaintenanceCharge` | Request lifecycle and a one-to-one aggregate repair-cost record. |
| `maintenance/forms.py` | `MaintenanceRequestForm`, `AdminMaintenanceUpdateForm`, `StaffMaintenanceUpdateForm`, `StaffMaintenanceChargeSuggestionForm`, `AdminMaintenanceChargeReviewForm` | Form fields and validation/locking rules. |
| `maintenance/views.py` | `_current_maintenance_lease`, `report_issue`, `maintenance_list` | Tenant report and request-history behavior. |
| `maintenance/urls.py` | `report_issue`, `maintenance_list` routes | Tenant maintenance URLs. |
| `maintenance/services.py` | `select_target_bill_for_maintenance_charge`, `post_maintenance_charge_to_billing` | Posting approved charge to a RealEstateDemo tenant bill. |
| `rentals/models.py` | `Unit`, `Lease`, `Notification`, `LeaseContractEvent` | Property/lease ownership, notifications, limited event history. |
| `billing/models.py` | `MonthlyBill`, `BillLineItem.LINE_TYPE_MAINTENANCE` | Tenant billing and maintenance line item. |
| `payments/models.py`, `payments/services.py` | payment/PayMongo checkout fields and services | Existing payment boundary belongs to RealEstateDemo tenant payments, not procurement. |
| `maintenance/admin.py`, `rentals/admin.py`, `billing/admin.py`, `payments/admin.py`, `accounts/admin.py` | Django `ModelAdmin` registrations | Operational data is also exposed through Django admin. |
| `templates/admin_portal/maintenance.html` | maintenance list UI | Staff/admin maintenance list. |
| `templates/admin_portal/maintenance_update.html` | maintenance update UI | Staff/admin request update and charge-review UI. |
| `templates/maintenance/report_issue.html`, `templates/maintenance/my_requests.html` | tenant UI | Tenant reporting/history screens. |
| `templates/admin_portal/includes/sidebar.html` | staff/admin navigation | Maintenance is a portal navigation entry. |
| `maintenance/tests.py` | workflow, permissions, charge/billing tests | Maintenance charge, assignment, authorization, and billing behavior are tested. |

## F. Feature completeness matrix and candidate extension points

| Candidate | Existing now | Partial | Missing | Best future extension point assessment |
|---|---|---|---|---|
| Maintenance request update | Request, assignment, staff progress, aggregated material cost, admin charge review | No material rows | Procurement handoff | **Best.** `accounts/admin_maintenance_views.py:admin_update_maintenance`, rendered by `templates/admin_portal/maintenance_update.html`; staff sees assigned accepted records; admins see all. Suitable for a neutral redirect now and a later materials-list handoff. |
| Maintenance dashboard | List/filter/search/counts | No per-request procurement context | Material selection/handoff | Good secondary navigation link only. `accounts/admin_maintenance_views.py:admin_maintenance`, `templates/admin_portal/maintenance.html`. It is less precise than the request detail. |
| Unit/property detail | Unit and lease management exist | Units can provide a non-sensitive display reference | Repair/renovation materials workflow | Not preferred. `accounts/admin_portal_urls.py` exposes unit detail, but no work/material context is present. |
| Repair cost workflow | Diagnosis/notes/labor + material total; billing link | Aggregate costs only | Itemized estimates, quotes, sourcing | Candidate for stage two only after requirements exist. It must not turn RealEstateDemo into a checkout or supplier system. |
| Renovation/project workflow | None found | N/A | Models, screens, authorization, workflow | Not a valid current integration target. |

### Candidate data boundary

For a maintenance request, the safe future context is an opaque external request reference, an optional opaque property/unit reference, a display label, and staff-entered material requirements. Tenant name, email, phone, photos, free-text issue description, lease details, bill/payment state, and cost approvals should not be included by default.

## G. Recommended first integration option

Implement **option 1: a redirect button only**, after approval.

Place it on the staff/admin maintenance update page for an accepted request. The first version should open BUILTASUPPLY's general browse endpoint in a new tab/window and should not encode the RealEstateDemo request identifier, user identity, tenant/unit details, price, or any other sensitive value in the URL. RealEstateDemo should only render the link after its own `staff_or_admin_required` control and request-visibility filter have run.

This is the smallest useful connection: it helps operational staff source supplies while treating BUILTASUPPLY as an independent destination. It does not represent, initiate, synchronize, or pay for an order.

## H. Recommended second-stage option

Add a small, RealEstateDemo-owned `MaintenanceMaterialRequirement` concept only after the first redirect is accepted and business rules are agreed. It should belong to a maintenance request and contain a plain requirement label, quantity, unit, and optional non-sensitive note. Do not store BUILTASUPPLY products, supplier records, inventory, cart identifiers, checkout URLs, payment IDs, delivery records, or order records in RealEstateDemo.

Provide an explicit “Find these supplies on BUILTASUPPLY” handoff action restricted to the assigned staff member and administrators, and only for accepted requests. The action should call a future BUILTASUPPLY-owned HTTPS endpoint or create a signed, short-lived, one-time exchange token. The receiving service may then build a temporary shopping context; its catalog selection, prices, cart, checkout, orders, and delivery lifecycle remain exclusively in BUILTASUPPLY.

## I. Explicit items that must not be integrated

- No shared database, cross-database query, replication, or direct database access.
- No shared Django session cookie, SSO-by-cookie, copied password hash, or copied password.
- No embedded BUILTASUPPLY checkout in RealEstateDemo.
- No RealEstateDemo payment collection, COD handling, procurement order creation, order-status source of truth, delivery tracking, refund handling, supplier wallet, or payout logic.
- No supplier/product/catalog/inventory/cart rules in RealEstateDemo.
- No tenant contact information, photos, payment/billing details, detailed free-text issue reports, or other sensitive context in URL query parameters.
- No assumption that a BUILTASUPPLY endpoint, API, authentication model, or handoff contract already exists.

## J. Proposed future handoff payload example

This is a proposed server-to-server JSON contract, not an existing endpoint and not a URL payload:

```json
{
  "source_system": "realestate360",
  "handoff_id": "uuid-or-signed-one-time-reference",
  "external_request_reference": "RE360-MR-1042",
  "property_reference": "RE360-UNIT-12B",
  "display_label": "Kitchen plumbing repair — Unit 12B",
  "material_requirements": [
    {
      "label": "PVC elbow fitting",
      "quantity": 2,
      "unit": "piece",
      "note": "For 1/2-inch drain line"
    }
  ],
  "notes": "Confirm compatibility before purchase."
}
```

The opaque references must not be inherently identifying. BUILTASUPPLY must treat this as sourcing context only; it is not proof of an authorized purchase or a payment instruction.

## K. Security and authorization considerations

- Preserve the existing role checks in `accounts/decorators.py`; do not expose a staff/admin sourcing link to tenants by default.
- Reuse `_visible_maintenance_queryset_for_user` in `accounts/admin_maintenance_views.py` so a staff member cannot source against another staff member's request by guessing an ID.
- Require accepted assignment state for staff; administrator access remains governed by `admin_required`/`staff_or_admin_required` as currently designed.
- Use POST plus CSRF protection for a future handoff-creation action, not a state-changing GET link. A simple first-stage browse link may remain a harmless GET redirect.
- If contextual handoff is added, use a short-lived signed token or server-to-server request, allowlisted HTTPS destination, replay protection, audit event, and minimum required fields. Never place contextual data in query strings, browser history, logs, or referrer headers.
- Do not trust a request reference returned from BUILTASUPPLY without signature/authorization validation. No incoming order/payment state should modify a maintenance request or billing record automatically.
- Existing notification/email functions should notify operational users only after a business decision; they are not a replacement for integration audit logging.

## L. Database/migration impact for a future implementation

The recommended first redirect button requires **no database change and no migration**.

The second stage would require a RealEstateDemo migration for a maintenance-material-requirement table and, if desired, a minimal handoff/audit table. The data model should use opaque handoff IDs and status metadata only. It must not mirror BUILTASUPPLY catalog, suppliers, carts, pricing, orders, or payment data. Those migrations should be designed and approved separately.

## M. Risks and unanswered business questions

- Who is allowed to buy: assigned staff, an administrator, a property owner, or a separate procurement role?
- Is a materials list a planning request, a purchase request, or authorization to purchase? These are different controls.
- Will the buyer authenticate independently in BUILTASUPPLY, and how will organization/branch authorization be established without sharing credentials?
- Should an accepted maintenance request be required before sourcing, or can staff browse generally?
- Are material requirements internal/non-sensitive, and are there categories where labels/notes could disclose tenant information?
- How should a completed BUILTASUPPLY order be referenced operationally, if at all, without making RealEstateDemo an order system?
- Does the business want to bill a tenant for a repair? The existing maintenance charge workflow bills an aggregate amount; it must not be conflated with supplier purchase cost, invoice, or order total.
- `admin_maintenance` invokes `_archive_orphaned_requests`, which can close orphaned records during normal portal use. Any later integration must not rely on a request staying eligible without an explicit lifecycle rule.

## N. Recommended implementation sequence

1. Approve the independence boundary and choose the authorized BUILTASUPPLY destination URL.
2. Add the staff/admin-only no-context browse redirect on the maintenance update page; do not add models or API calls.
3. Test that tenant and unauthorized users cannot see/use it, and that it sends no context in the URL.
4. Gather the business decisions above and define BUILTASUPPLY's receiving endpoint/authentication strategy.
5. Design the minimum itemized material-requirements schema, authorization rules, retention policy, and audit event.
6. Implement a signed/contextual handoff with contract tests across the two independently deployed systems.
7. Keep all purchase/order/payment/delivery lifecycle behavior in BUILTASUPPLY; optionally display only a manually entered, non-authoritative external reference in RealEstateDemo if later approved.

## O. Acceptance criteria for the first small integration

- An authenticated administrator or staff member viewing an eligible maintenance request can select “Browse supplies on BUILTASUPPLY.”
- The link opens the approved BUILTASUPPLY browse destination and carries no request ID, tenant/unit data, email, phone, description, photo URL, costs, login token, session information, or payment information.
- Tenant users cannot access the staff/admin maintenance update route or obtain the browse control.
- A staff user cannot obtain the control for a request not accepted and assigned to them.
- No new migrations, database tables, external database access, API credentials, shared cookies, or payment/checkout behavior are introduced.
- Existing maintenance charge/billing and payment workflows continue unchanged.
- Tests cover visibility/authorization and confirm the redirect destination is allowlisted/configured rather than user-supplied.

## Final determination

RealEstateDemo already has a useful **maintenance workflow**, including an aggregate internal material-cost field, but it does **not** already have a materials/procurement workflow. The correct first change is **1. redirect button only**. A maintenance materials list is the appropriate later extension; renovation/project materials lists are not supported by existing project concepts and should not be inferred.
