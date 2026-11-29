# Lease Extension Workflow

## Purpose

Tenants can ask to extend an **active** lease. An extension request is not a
lease change: the lease end date, unit occupancy, billing records, and payment
state remain unchanged until an administrator approves the request.

The implementation is deliberately split between HTTP handling and business
rules. Keep lease-extension validation and mutations in `rentals/services.py`;
tenant and admin views should only collect input, display messages, and
redirect.

## User workflow

1. A tenant opens the lease-extension page from the tenant dashboard and
   supplies a date later than the current lease end date plus a reason.
2. `submit_lease_extension_request` verifies that the logged-in tenant owns an
   active lease with an end date, creates a request, and notifies administrators.
3. An administrator reviews the request at **Lease extension requests** in the
   admin portal. The review endpoint accepts POST requests only.
4. The administrator chooses one of these outcomes:

   - **Approve** — changes `Lease.end_date` and records the prior and approved
     dates on the request.
   - **Ask for an update** — marks the request `NEEDS_REVISION`; a note is
     required. The tenant may submit a replacement request.
   - **Decline** — marks the request `DECLINED`; a note is required.

5. The tenant receives a lease notification for the decision and can see the
   request history in the tenant portal.

## Integrity rules

- Only an active lease can be requested or approved for extension.
- A requested date must be after the lease end date and cannot be in the past.
- At most one `PENDING` or `NEEDS_REVISION` request may exist for a lease. This
  is enforced in the service and by the database constraint
  `one_open_lease_extension_per_lease`.
- A resubmission after `NEEDS_REVISION` supersedes the earlier request rather
  than erasing it.
- Approval fails if the lease end date changed after the tenant submitted the
  request, or if the longer lease would overlap another active or pending lease
  for the same unit.
- A request can be reviewed only once. A stale, missing, or previously reviewed
  request returns a validation message instead of changing data.
- Extension history is retained: a lease with extension-request history cannot
  be deleted through the admin lease delete flow.

## Data and routes

The `LeaseExtensionRequest` model and migration
`rentals/migrations/0034_leaseextensionrequest.py` hold the request, review
metadata, and approval audit fields. It protects the referenced lease from
deletion.

| Audience | Route name | URL | Method |
| --- | --- | --- | --- |
| Tenant | `tenant_lease_extension_request` | `/rentals/leases/<lease_id>/extension/` | GET, POST |
| Admin list | `admin_lease_extension_requests` | `/admin/leases/extensions/` | GET |
| Admin review | `admin_review_lease_extension_request` | `/admin/leases/extensions/<request_id>/review/` | POST |

The precise URL prefix depends on the project-level URL includes; use the named
routes in templates and redirects rather than hard-coding a prefix.

## Safe change protocol

The extension feature touches migrations, service rules, tenant pages, admin
pages, and tests. To prevent one contributor from damaging another's work:

1. Agree on a single owner before editing a shared file area. In particular,
   assign migration, service, URL/view, template, and test ownership separately.
2. Discuss any change to request statuses, validation rules, or approval side
   effects before implementation. These are the workflow contract consumed by
   both portals.
3. Do not duplicate validation in a template or view. Add or modify a rule in
   `rentals/services.py`, then cover it with a focused test.
4. Do not edit an existing migration after it has been applied outside a local
   disposable database. Add a new migration for schema changes and review its
   dependency chain.
5. Keep commits narrow: avoid broad reformatting, unrelated cleanup, generated
   files, or changes to another specialist's files in the same commit.
6. Before handing off, share the files changed, migration name (if any), test
   result, and any verification limitation. Resolve overlapping edits together
   instead of overwriting them.

## Verification checklist

Run these checks in a functioning Django environment before merge or deploy:

- Apply the rentals migration and confirm `0034_leaseextensionrequest` is
  recorded.
- Run the focused `rentals` and `accounts` test suites.
- Submit a request as its owning tenant; verify a different tenant cannot access
  the lease request route.
- Verify duplicate pending requests are rejected and a revision request can be
  replaced while preserving history.
- Verify approval changes only the lease end date, records the audit dates, and
  creates a tenant notification.
- Verify overlapping unit occupancy, a changed lease end date, an invalid
  decision, a review without a required note, and a nonexistent request ID all
  fail safely without changing the lease.
- Check that an admin review requires POST and a CSRF token.
- Run `git diff --check` before handoff.

At the time this documentation was added, the local system Python and the
checked-in virtual-environment launcher fail before Django starts with “A
specified logon session does not exist.” Static review and whitespace checks can
still run, but runtime tests and migration checks need to be repeated in a
working environment.
