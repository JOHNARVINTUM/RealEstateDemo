# Payment QR image storage

Payment-account QR images use a dedicated Supabase Storage bucket named `payment-qr-codes`. The bucket should be **public**, because tenants need to display the payment QR image. The bucket contains only the payment QR images; payment proofs remain in the existing `user-files` bucket.

Create the bucket with this name in each Supabase project used by the app (testing and production). Existing QR images may need to be uploaded again through the admin payment-account form if their old file was stored only on the server's local filesystem.

The application uses the existing `SUPABASE_URL` and server-side `SUPABASE_KEY` settings to upload QR images. No new environment variable is required. Apply the new `payments.0020_qr_storage_and_payment_rejection_reason` migration before deploying the code.

## Local testing against the test bucket

Local development continues to use local PostgreSQL and local filesystem storage for all uploads by default. To send only payment-account QR images from the local app to the test project's bucket, add these entries to the ignored `.env.local` file:

```dotenv
LOCAL_PAYMENT_QR_STORAGE_BACKEND=supabase_test
SUPABASE_TEST_STORAGE_URL=https://vizgzxritdfgssyodlgh.supabase.co
SUPABASE_TEST_STORAGE_KEY=<test project's server-side secret key>
```

Do not put the production key in `SUPABASE_TEST_STORAGE_KEY`. Tenant attachments, payment proofs, unit photos, and maintenance photos remain on the local filesystem. Existing local QR images are not copied automatically; re-upload the QR image from the admin payment-account page after enabling this option.
