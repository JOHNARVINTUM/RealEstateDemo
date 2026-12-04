# Payment Checkout and Amount Resolution

This document describes the tenant billing checkout flow and the administrator
move-in checkout flow. It is intended for maintainers changing payment forms,
views, or PayMongo integration code.

## Tenant billing payments

Tenants start from the advance-payment preview at `/tenant/pay/`. The preview submits
only these selection fields to a payment method:

- `bill_ids`: a comma-separated list of selected monthly-bill IDs
- `payment_type`: `full`, `rent_only`, `water_only`, or `maintenance_only`

Forms must not submit or rely on a client-provided amount. On every handoff and
submission, the server resolves the selection again through
`billing.services.resolve_tenant_payment_selection`.

The resolver:

1. Parses and de-duplicates bill IDs while preserving their submitted order.
2. Verifies that every selected bill belongs to the authenticated tenant.
3. Validates the payment type.
4. Calculates the payable amount from the current unpaid line-item balances.
5. Rejects an empty selection, a bill outside the tenant's lease, an invalid
   payment type, or a selection with no remaining balance.

The checkout views also enforce a maximum of six distinct billing months per
transaction. A tenant must split a longer advance payment into separate
transactions.

This resolution is used for all tenant payment methods:

| Payment method | Route | Request behavior |
| --- | --- | --- |
| Manual GCash | `/payments/gcash/manual/` | Accepts the preview handoff, presents enabled GCash accounts, and submits a reference and payment proof for admin verification. |
| Bank transfer | `/payments/bank/manual/` | Accepts the preview handoff, presents enabled bank-transfer accounts, and submits a reference and payment proof for admin verification. |
| Face-to-face cash | `/payments/cash/f2f/` | Accepts the preview handoff and schedules a cash appointment. |
| PayMongo | `/payments/paymongo/checkout/` | Accepts **POST only**, creates a hosted checkout from the server-derived amount, then redirects to PayMongo. |

All payment forms include Django CSRF protection. A GCash or bank-transfer
submission additionally requires a reference code and payment proof. The proof
must be a PDF, PNG, JPG, or JPEG no larger than 10 MB. A cash request requires a
valid office schedule.

Manual-transfer account coordinates are administered in **Admin Informations**.
Only enabled accounts are visible to tenants; GCash and bank-transfer pages each
show accounts for their own method, ordered by `display_order` and then ID. If a
page has multiple accounts, it is a static carousel: the tenant changes cards
only by selecting a previous or next arrow. See
[`docs/admin_information.md`](admin_information.md) for the CMS workflow and
preview behavior.

## PayMongo draft behavior

Starting a tenant PayMongo checkout creates (or refreshes) a pending
`ManualPayment` record with `payment_method="PAYMONGO"`. Refreshing a checkout
can update only a prior pending PayMongo draft for the same tenant and bill
selection.

A pending manual GCash submission is never repurposed into a PayMongo draft.
Its payment method and reference remain available for administrator review.
This protects submitted proof of payment if a tenant later opens an online
checkout for the same bills.

This is a record-preservation rule, not a cross-method exclusivity rule: the
current implementation can still retain separate pending payment attempts for
the same bills when they use different methods.

## Administrator move-in checkout

Administrators create a move-in checkout from the pending lease payment page.
The form sends only `lease_id` to `/payments/paymongo/admin-checkout/` using
POST. The endpoint is restricted to administrators and calculates the amount
from `Lease.total_move_in_cost`; it ignores any submitted amount or tenant ID.

The lease must still have `PENDING_PAYMENT` status and must have a tenant. A
zero or negative move-in balance is rejected. The resulting payment record is
owned by the lease's tenant and records the generating administrator in its
metadata.

The lease payment page uses JavaScript to switch the form target between the
cash-recording endpoint and the PayMongo checkout endpoint. Cash recording is
handled by the lease payment view and requires the administrator's password.

## Maintainer checklist

When adding or changing a payment method:

- Reuse the server-side tenant selection resolver; do not accept an `amount`
  field as authoritative.
- Keep CSRF protection on browser-submitted checkout routes.
- Use POST for routes that create checkout sessions or payment records.
- Preserve the selected bill IDs and payment type returned by the resolver,
  rather than the raw request values.
- Do not broaden PayMongo draft updates to include GCash or cash records.
- Add regression coverage for authorization, server-derived totals, and
  pending-payment preservation.

Relevant tests are in `payments/tests.py`; run the payment test module with:

```bash
python manage.py test payments
```
