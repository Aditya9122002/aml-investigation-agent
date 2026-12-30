# Deployment

Everything runs on free plans. Do the steps in order. Put secrets only in `.env` and in Vercel's settings, never in git or in a chat.

## 1. Supabase

1. Create a project at supabase.com and save the database password.
2. Open **Connect**, choose **Session pooler** (port 5432) and copy the address into `DATABASE_ADMIN_URL` in `.env`.
3. Run:

```powershell
uv run python pipelines/build_sample.py
```

```powershell
uv run python pipelines/setup_database.py
```

The second script creates the tables and two weaker logins, and writes `DATABASE_AGENT_URL` and `DATABASE_APP_URL` to `.env`.

## 2. Neo4j Aura (optional)

Without it, the money-flow questions run in PostgreSQL. Create a free instance at console.neo4j.io, copy its three values into `.env` (the username is often the instance ID, not `neo4j`), then run:

```powershell
uv run python pipelines/load_graph.py
```

Aura Free pauses after 3 days without a write. The app keeps working on PostgreSQL.

## 3. RBI rules

Download the current KYC Directions for commercial banks from rbi.org.in as a PDF. Save it as `data/rbi/kyc-2025.pdf`, then run:

```powershell
uv run python pipelines/load_rules.py
```

Without it, the agent reports that no rule passage was available. It does not invent one.

## 4. Groq, Langfuse and the login

1. Create an API key at console.groq.com and set `GROQ_API_KEY`.
2. Optional: create a project at cloud.langfuse.com and set the two Langfuse keys.
3. Make the cookie secret and set `JWT_SECRET`:

```powershell
uv run python -c "import secrets; print(secrets.token_urlsafe(48))"
```

4. Create your login:

```powershell
uv run python pipelines/create_user.py
```

## 5. Check it on your laptop

Start both servers as shown in the README. Investigate one alert before you deploy.

## 6. Vercel

1. Push the repository to GitHub.
2. On vercel.com choose **Add New > Project** and import the repository. Leave the root directory as it is. `vercel.json` describes both parts.
3. In **Settings > Functions**, choose the region closest to your Supabase database (for example Dublin for `eu-west-1`). One investigation asks the database many questions, so distance adds up.
4. In **Settings > Environment Variables**, add these for **Production** only. Vercel cannot read your `.env`. You can paste all the lines at once into the first **Key** box:

| Variable | Needed |
| --- | --- |
| `DATABASE_AGENT_URL`, `DATABASE_APP_URL` | Yes |
| `GROQ_API_KEY`, `JWT_SECRET` | Yes |
| `NEO4J_URI`, `NEO4J_USERNAME`, `NEO4J_PASSWORD` | If you use Neo4j |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | If you use Langfuse |

Do **not** add `DATABASE_ADMIN_URL`: the website never needs it. Do not add `COOKIE_SECURE` either, so the login cookie stays https-only.

5. Deploy, then open `/api/health`, log in and run one alert. If you deployed before adding the settings, use **Redeploy**: new settings only work in a new deployment.

Later pushes to `main` deploy by themselves.

## 7. Before you share the link

1. Investigate and decide 3 to 5 alerts, then publish them with **Show as a public example**.
2. Run the evaluation. Groq's limit is about 100 requests a day and one alert can use 8, so 40 alerts take several days. The script continues where it stopped.

```powershell
uv run python -m evals.run_agent --alerts 40
```

3. Copy the results into the README and push.

## If something stops working

| What you see | Likely reason |
| --- | --- |
| Every page shows a server error | Supabase pauses after a week without use. Restore it in the dashboard. |
| "Groq rate limit reached" | The free daily limit is used up. Try tomorrow. |
| "Daily investigation limit reached" | The app's own limit. Change `DAILY_INVESTIGATION_LIMIT`. |
| The database was deleted | Run the scripts from step 1 again. All data can be rebuilt from `data/`. |
