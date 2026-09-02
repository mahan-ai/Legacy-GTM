# web-uploader

Browser UI for the ingest pipeline: drag in a lead CSV, watch the run's
stations stream by, read the finished report. Deployed on Vercel.

TanStack Start + shadcn. The browser never talks to AWS — the Vercel functions
in `api/` hold the credentials and shared password and invoke the `gtm-ingest`
Lambda directly (see `api/_lambda.ts`); the Lambda itself has no public
endpoint.

```bash
npm install
npm run dev      # local, against the deployed Lambda
npm run build    # Vercel runs this on deploy
```

Env (set in Vercel): `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`,
`AWS_REGION`, `INGEST_FUNCTION`, `APP_PASSWORD`.
