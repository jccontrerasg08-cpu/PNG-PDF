# Anything into PDF

Send a photo, Word file, spreadsheet, SVG, or note and get a PDF back. Use the website, API, CLI, or Telegram. Files are not persisted.

GitHub repo: [PNG-PDF](https://github.com/jccontrerasg08-cpu/PNG-PDF) · Python package: `anythingintopdfbot` · container: `ghcr.io/jccontrerasg08-cpu/anythingintopdfbot`


## Quick start

On Debian/Ubuntu, install python3-venv first (sudo apt install python3-venv). SVG needs libcairo2; old .doc files and layout-faithful Office conversion need LibreOffice.

~~~bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[test]'
uvicorn app.main:app --reload
~~~

Open http://localhost:8000, drop files on the form, and click **Convert to PDF**.

Or skip the server:

~~~bash
python -m app photo.png notes.txt
~~~

## Telegram

Copy .env.example to .env (gitignored) and add your BotFather token:

~~~bash
cp .env.example .env
# TELEGRAM_BOT_TOKEN=123456:ABC
# TELEGRAM_BOT_USERNAME=YourBot
python -m app.telegram
~~~

Then message the bot a photo or file. It uses the same converter as the website.

For a public host, configure the webhook with a strong TELEGRAM_WEBHOOK_SECRET. The secret is required when a bot token is configured:

~~~bash
export TELEGRAM_BOT_TOKEN=123456:ABC
export TELEGRAM_WEBHOOK_SECRET="$(openssl rand -hex 32)"
curl "https://api.telegram.org/bot$TELEGRAM_BOT_TOKEN/setWebhook" \
  --data-urlencode "url=https://YOUR_HOST/telegram/webhook" \
  --data-urlencode "secret_token=$TELEGRAM_WEBHOOK_SECRET"
~~~

Without TELEGRAM_BOT_TOKEN, /telegram/webhook returns 404 and the web UI still works. If a token is configured but the shared secret is missing, the endpoint fails closed with HTTP 503; a missing or incorrect Telegram secret header returns HTTP 403. If processing an authenticated update fails, the webhook returns HTTP 500 rather than acknowledging it, allowing Telegram to retry. Delivery is at-least-once: duplicate side effects remain possible until a durable `update_id` idempotency ledger is implemented.

## What it converts

| Kind | Extensions | Behavior |
| --- | --- | --- |
| PDF | .pdf | Passes through files that contain %PDF- in the first 1KB. |
| Images | .png .jpg .jpeg .webp .bmp .tiff .tif .gif .heic .heif | JPEG bytes stay JPEG inside the PDF. Other rasters are lossless Flate. EXIF, 96 DPI, alpha onto white. A .heic name that is not HEIC is rejected. |
| SVG | .svg .svgz | CairoSVG (LibreOffice Draw if CairoSVG is missing). |
| Text | .txt .md | UTF-8 as A4 pages. Markdown is source text, not rendered. |
| Office | .doc .docx .xls .xlsx .ppt .pptx .odt .ods .odp .rtf | LibreOffice PDF when soffice is installed. Else .docx/.xlsx/.pptx text on A4. |

## API

- POST /api/convert: multipart field file (one or many)
- GET /api/supported-types
- GET /healthz and /readyz

~~~bash
curl -F 'file=@IMG_1234.JPG' http://localhost:8000/api/convert -o IMG_1234.pdf
~~~

## Tests

~~~bash
python -m pip install -r requirements-dev.txt
python -m compileall -q app tests
python -m pip check
python -m pytest -q
docker build --pull -t anythingintopdfbot:test .
~~~

## Docker

~~~bash
docker build --pull -t anythingintopdfbot:local .
docker run --rm -p 8000:8000 \
  -e TELEGRAM_BOT_TOKEN \
  -e TELEGRAM_BOT_USERNAME \
  anythingintopdfbot:local
~~~

## Production deployment

There is one supported automated release path: **GitHub Actions → GitHub Container Registry (GHCR) → Kubernetes**. The old Tencent Kubernetes Engine workflow has been retired. No Tencent credentials are needed.

### Release behavior

1. A push to main starts the reusable test workflow.
2. If tests, dependency checks, and the container build pass, GitHub Actions builds and publishes an immutable image tagged with the commit SHA:
   ghcr.io/jccontrerasg08-cpu/anythingintopdfbot:<commit-sha>.
3. The deployment job runs in the GitHub environment named production.
4. If KUBE_CONFIG is configured, the job validates and applies the Kubernetes manifests, then waits up to three minutes for the Deployment rollout.
5. If KUBE_CONFIG is absent, the image is still published, but the Kubernetes deployment is explicitly skipped and reported in the Actions summary.

The deployment workflow only runs on pushes to main. It does not deploy feature branches or pull requests. It does not publish a mutable latest release tag.

### One-time configuration

Create the namespace once with an administrator account:

~~~bash
kubectl apply -f k8s/namespace.yaml
~~~

Then configure these GitHub Actions settings:

| Setting | Type | Value |
| --- | --- | --- |
| KUBE_CONFIG | Secret, preferably scoped to the production environment | Kubeconfig for the target cluster |
| INGRESS_HOST | Variable, preferably scoped to the production environment | Real public DNS hostname for the service |

The kubeconfig should belong to a dedicated deployment identity with only the permissions needed to manage the Deployment, Service, and Ingress in the anythingintopdfbot namespace. Avoid a permanent cluster-admin credential. Protect the production environment with required reviewers if the account supports it.

### Optional Telegram credentials in Kubernetes

The web converter works without Telegram credentials. If you enable the Telegram webhook in the cluster, create the namespace first and then store the bot token and webhook secret in a Kubernetes Secret. Do not commit either value to Git.

~~~bash
read -rsp "Telegram bot token: " TELEGRAM_BOT_TOKEN
echo
read -rsp "Telegram webhook secret: " TELEGRAM_WEBHOOK_SECRET
echo

kubectl create secret generic anythingintopdfbot \
  --namespace anythingintopdfbot \
  --from-literal=TELEGRAM_BOT_TOKEN="$TELEGRAM_BOT_TOKEN" \
  --from-literal=TELEGRAM_WEBHOOK_SECRET="$TELEGRAM_WEBHOOK_SECRET" \
  --dry-run=client -o yaml | kubectl apply -f -

unset TELEGRAM_BOT_TOKEN TELEGRAM_WEBHOOK_SECRET
~~~

Configure Telegram's webhook URL with the same secret using the Bot API instructions above. For managed production environments, prefer an external secret manager or External Secrets Operator over manually managed long-lived secrets.

The Kubernetes cluster must have an NGINX Ingress Controller and DNS for INGRESS_HOST pointing to its ingress endpoint. TLS termination should be configured at the ingress controller or added through a cert-manager-managed Ingress before exposing the service publicly.

The GHCR package must be public for cluster nodes to pull it without credentials. If it remains private, configure an image-pull Secret in the namespace and reference it from the Deployment before enabling automatic deployment.

### Rollback

Use the previous immutable image tag, not latest. First inspect the rollout history:

~~~bash
kubectl rollout history deployment/anythingintopdfbot -n anythingintopdfbot
~~~

If the previous ReplicaSet is known to be healthy:

~~~bash
kubectl rollout undo deployment/anythingintopdfbot -n anythingintopdfbot
kubectl rollout status deployment/anythingintopdfbot -n anythingintopdfbot --timeout=180s
~~~

For an image-specific rollback, set the container image to the previously recorded GHCR commit-SHA tag and verify the rollout.

## Health checks

- /healthz is used for Kubernetes liveness.
- /readyz is used for Kubernetes readiness.
- GitHub Actions waits for the Deployment rollout and prints the Deployment, Service, and Ingress state.

Never put Telegram tokens, kubeconfigs, or other credentials in Git. Store them in GitHub Actions secrets or the cluster's secret manager.

## Alternative platform deployment (Kuberns)

The repository also retains its lightweight `Procfile` and `requirements.txt` for a manual Kuberns deployment, if that platform is still part of your hosting setup. This is an alternative deployment path, not part of the automated GHCR → Kubernetes release workflow above.

- Connect the GitHub repository in Kuberns.
- Build from `requirements.txt` and use the repository's `Procfile`.
- Configure the optional variables `TELEGRAM_BOT_TOKEN` and `TELEGRAM_BOT_USERNAME` only if Telegram is enabled.
- If the platform asks for a run command, use:

~~~bash
gunicorn app.main:app --worker-class uvicorn.workers.UvicornWorker --workers 2 --bind 0.0.0.0:$PORT
~~~

Do not run the same Telegram bot in polling mode on multiple replicas. For public production traffic, configure the webhook and its secret. Keep this platform deployment separate from the Kubernetes release to avoid two systems competing to publish the same release.
