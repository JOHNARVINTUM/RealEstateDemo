# Admin Informations CMS

The **Admin Informations** entry in the administrator sidebar is the single
CMS area for public contact information and tenant-facing manual-payment
accounts. The page is restricted to administrators.

## First-time setup

Deploy the payment-account schema before using this area:

```bash
python manage.py migrate
```

This applies the `payments` migrations that add payment accounts and store the
receipt uploaded with a manual GCash or bank-transfer submission.

## Public contact information

Open **Admin Informations** and update the contact form. It controls these
public business-profile fields:

- contact title
- contact description
- email address
- phone number
- address

The **Public contact preview** updates while values are typed. It is a preview
only until **Save contact information** is selected; saving publishes the
updated business-profile values used by the public contact card.

## Payment information

Select **Add payment account** to create a tenant-facing account. Each account
has the following fields:

| Field | Purpose |
| --- | --- |
| Method | Select **GCash** or **Bank Transfer**. |
| Label | Short tenant-facing name, such as `Main GCash`. |
| Account name and account number | The payment coordinates shown to tenants. |
| Bank name | Required for a Bank Transfer account. It is cleared when the account is changed to GCash. |
| QR code | Optional image displayed with the account. |
| Instructions | Optional tenant-facing payment notes. |
| Enabled | Determines whether the account is available to tenants. |
| Display order | Lower values are shown first. Accounts with the same value retain a stable ID-based order. |

Use **Edit** to change an account or **Delete** to remove it. Deleting is
immediate; disable an account instead when it may need to be restored later.

The page lists every account, including hidden accounts, and marks each as
**Enabled** or **Hidden**. Only enabled accounts appear in the tenant payment
experience.

## Preview and tenant behavior

The CMS contains a **Tenant payment preview** for enabled accounts. When more
than one is enabled, it initially shows the first account and exposes Previous
and Next arrow buttons. It does not advance automatically.

Tenant payment pages use the same static, arrow-driven interaction, but show
accounts for the chosen method only:

- **Pay via GCash** shows enabled GCash accounts.
- **Pay by Bank Transfer** shows enabled bank-transfer accounts.

Accounts are ordered by **Display order**, then by their record ID. Review each
method from the tenant payment flow after changing account details, especially
when both methods are enabled: the CMS preview contains all enabled records,
while tenant pages filter the records to the selected payment method.

If no enabled account exists for the selected method, the tenant page uses its
configured fallback payment details. This is a fallback only; add and enable
the intended account before asking tenants to use a new payment coordinate.

## Manual-payment receipt requirements

For GCash and bank transfer, tenants must enter a reference number and upload
a payment proof before submission. Accepted proof formats are PDF, PNG, JPG,
or JPEG, with a maximum size of 10 MB. The payment remains pending until an
administrator reviews it.

