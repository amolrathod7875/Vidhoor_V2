# Backend Deployment — Oracle Cloud VM (no registry)

This deploys the backend stack on an OCI Compute VM **without OCIR** (no registry
cost). GitHub Actions SSHes into the VM, pulls the latest code, builds the image
locally, and recreates only the backend container.

Stack:
- FastAPI backend container (built on the VM)
- Qdrant container
- Nginx reverse proxy container (HTTPS on 443 → backend:8000)

## 0) OCI credentials you actually need

Because we skip OCIR, the deploy pipeline needs **only SSH access** to the VM:
nothing from OCI's API, no Auth Token, no Namespace.

- `OCI_VM_HOST` — the VM's public IP (or DNS)
- `OCI_VM_USER` — e.g. `ubuntu`
- `OCI_VM_SSH_KEY` — the **private** key (PEM) whose public half is on the VM
- `OCI_VM_SSH_PORT` — optional, default `22`

> You still need an OCI account to *create* the VM, but those tenancy/user OCIDs
> are not used by the deploy pipeline.

## 1) Create the VM (OCI Console)

Recommended (free-tier eligible):
- **Image:** Ubuntu **22.04 LTS** (aarch64). (24.04 also works; 22.04 is safest
  for the torch/spacy ARM wheels.)
- **Shape:** `VM.Standard.A1.Flex` (ARM Ampere) — choose **2 OCPUs / 12 GB RAM**.
  (Always-Free cap is 4 OCPUs / 24 GB total in the tenancy.)
- **Networking:** assign a **public IP**; create/attach a VCN.
- **SSH:** paste your **public** key (generate with `ssh-keygen -t ed25519`).
- **Security Lists / Ingress:** allow `443/tcp`, `80/tcp` (certificate renewal only)
  and `22/tcp` from your own address. Do not open the backend or Qdrant ports.
- Note the **public IP** — that is `OCI_VM_HOST`.

> Boot volume is 200 GB free-tier, plenty for the ~10–11 GB image + Qdrant data.

## 2) One-time setup on the VM

```bash
ssh ubuntu@<VM_IP>

# install docker + compose plugin
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-plugin git
sudo usermod -aG docker $USER   # re-login after this

# clone the (public) repo
sudo git clone https://github.com/amolrathod7875/Vidhoor.git /opt/vidhoor
sudo chown -R $USER:$USER /opt/vidhoor
```

`.env`, `wallet/`, and `public_legal/` are **not in git** — copy them from your machine
once (and again if they change):

```bash
# from your local machine
scp backend/.env ubuntu@<VM_IP>:/opt/vidhoor/backend/.env
scp -r backend/wallet ubuntu@<VM_IP>:/opt/vidhoor/backend/wallet
# Public statutes only. Never copy backend/data: it holds the chat database and OCR text.
scp -r backend/public_legal ubuntu@<VM_IP>:/opt/vidhoor/backend/public_legal
# Firebase Admin service-account JSON (gitignored; NOT in the image — mounted at runtime)
scp backend/*firebase*admin*.json ubuntu@<VM_IP>:/opt/vidhoor/backend/
```

> The Firebase service-account key is intentionally excluded from the image (see
> `.dockerignore`). `deploy/docker-compose.oci.yml` bind-mounts it into the
> container at `/app/<filename>` matching `FIREBASE_SERVICE_ACCOUNT_PATH` in
> `.env`. Re-scp the key (and update `FIREBASE_SERVICE_ACCOUNT_PATH`) whenever you
> switch Firebase projects, then `docker compose up -d --no-deps --force-recreate backend`.

Only files listed in `public_corpus_manifest.txt` are served from `public_legal/`.

### HTTPS certificate

Browsers and Vercel need a certificate for a hostname, so point a DNS name at the VM first.
Let's Encrypt certificates are free. Issue the first one before starting nginx, while port
80 is unused, then put the folder holding `fullchain.pem` and `privkey.pem` in `VIDHOOR_TLS_DIR`:

```bash
sudo apt-get install -y certbot
sudo certbot certonly --standalone -d <HOSTNAME>
sudo install -d -m 700 /opt/vidhoor/tls
sudo cp -L /etc/letsencrypt/live/<HOSTNAME>/{fullchain,privkey}.pem /opt/vidhoor/tls/
echo "VIDHOOR_TLS_DIR=/opt/vidhoor/tls" | sudo tee /opt/vidhoor/backend/deploy/.env
```

Certificates expire after 90 days. To renew, stop nginx, run `sudo certbot renew`, copy the
files again and start nginx. Compose refuses to start without `VIDHOOR_TLS_DIR`.

First deploy (builds the image on the VM; ~15–40 min on first run, fast after):

```bash
cd /opt/vidhoor/backend
bash deploy/deploy_backend_oci.sh
```

## 3) GitHub Actions auto-deploy

The workflow `.github/workflows/backend-auto-deploy.yml` runs on push to `main`
(backend changes). It SSHes into the VM and does:

1. `git fetch --all && git reset --hard origin/main`
2. `docker compose build backend`
3. `docker compose up -d --no-deps --force-recreate backend`
4. prune images older than 7 days

Add these **repository secrets** (Settings → Secrets → Actions):
- `OCI_VM_HOST`
- `OCI_VM_USER`
- `OCI_VM_SSH_KEY` (private key PEM content)
- `OCI_VM_SSH_PORT` (optional, default `22`)

> `git reset --hard` only touches tracked files; your untracked `.env`, `wallet/`,
> and `public_legal/` stay intact on the VM.

## 4) Verify

```bash
curl https://<HOSTNAME>/
curl -o /dev/null -w "%{http_code}\n" http://<HOSTNAME>/   # expect 403
docker compose -f deploy/docker-compose.oci.yml ps
```

Then open `https://<HOSTNAME>/` in a browser.

## 5) Frontend (Vercel)

- Set the Vercel build variable `VITE_API_BASE_URL` to `https://<HOSTNAME>`. The app
  rejects plain HTTP except on localhost.
- In `backend/.env`, add the frontend origin to `CORS_ALLOW_ORIGINS` and set
  `LEGAL_SOURCE_BASE_URL=https://<HOSTNAME>/legal` and `APP_PUBLIC_BASE_URL` to the
  frontend origin, which share links use.

## Notes
- Nginx listens on `443` and proxies to backend on `8000` internally.
- Qdrant data persists in the Docker volume `qdrant_data`.
- Image is built for `linux/arm64` (A1 shape). If you ever use an x86 shape
  (`VM.Standard.E2.1.Micro`), rebuild natively on that VM (no cross-arch needed).

## Production
- The frontend calls the backend's HTTPS hostname directly. An earlier setup used plain
  HTTP to the VM address; do not restore it.
- Legal documents are ingested once into Qdrant (persistent volume); re-run
  `ingest_legal_resources.py` only to refresh the corpus.
