# DeceptiScan - Dark Pattern Detector for Financial Products

A full-stack ML system that detects manipulative dark patterns in financial product websites (credit cards, loans, insurance apps) in real time.

## Architecture

```
Chrome Extension (MV3)
  ↓  POST /analyze/full
FastAPI Backend
  ├── NLP Service (Legal-BERT)  → classifies T&C clauses
  ├── CV Service  (ResNet-50)   → classifies UI screenshots
  ├── Fusion Service            → risk score 1–10
  ├── MongoDB                   → scan history, reports
  ├── Redis / Celery            → caching, async tasks
  └── Pinecone / ChromaDB       → RAG clause search
Admin UI (React + Vite)
  ├── Dashboard   → all scanned domains + risk scores
  ├── Flag Queue  → approve/reject community reports
  └── Model Metrics → precision/recall/F1 per label
```

---

## Quick Start

### 1. Start Infrastructure

```bash
docker compose up -d mongodb redis
```

This starts MongoDB (port 27017) and Redis (port 6379). Without the two names it
also starts the backend in Docker on port 8000. In that case skip step 2, because
two backends on the same port make scans fail.

---

### 2. Backend Setup

```bash
cd backend

# Copy and edit environment variables
cp .env.example .env

# Create virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS/Linux

# Install dependencies
pip install -r requirements.txt

# Start the API server
uvicorn app.main:app --reload --port 8000
```

API docs available at: http://localhost:8000/docs

---

### 3. ML Model Training (Optional — mock inference works without this)

```bash
cd ml
pip install -r requirements.txt

# NLP model dry-run test
python nlp/train.py --dry-run

# Full NLP training: scores every line by site, then saves to weights/nlp_candidate
# Needs ml/data/external/text_split/train.jsonl (see ml/data/split_text.py)
python nlp/train.py --epochs 5

# CV model dry-run test
python cv/train.py --dry-run

# Full CV training
python cv/train.py --epochs 15 --samples-per-class 200
```

After training, run evaluation:
```bash
python nlp/evaluate.py
python cv/evaluate.py
```

---

### 4. Chrome Extension

1. Open Chrome → `chrome://extensions`
2. Enable **Developer mode** (top right)
3. Click **Load unpacked**
4. Select the `extension/` directory

---

### 5. Admin UI

```bash
cd admin
npm install
npm run dev
```

Open http://localhost:5173 and sign in with the `ADMIN_API_KEY` from `backend/.env`.

---

##  API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/analyze/text` | NLP analysis of T&C text |
| `POST` | `/analyze/screenshot` | CV analysis of UI screenshot |
| `POST` | `/analyze/full` | Full analysis (NLP + CV + fusion) |
| `GET`  | `/rag/ask?q=...` | Similar clauses across scans (admin) |
| `GET`  | `/products` | Scanned domains, `?q=` to search (admin) |
| `GET`  | `/products/export.csv` | Download scans as CSV (admin) |
| `GET`  | `/products/{domain}` | Scan history for a domain (admin) |
| `GET`  | `/stats/overview?days=7` | Dashboard figures (admin) |
| `POST` | `/community/report` | Submit a dark pattern report |
| `GET`  | `/community/summary/{domain}` | Counts of approved reports |
| `GET`  | `/community/reports` | List reports (admin) |
| `PATCH`| `/community/report/{id}/approve` | Approve report (admin) |
| `PATCH`| `/community/report/{id}/reject` | Reject report (admin) |
| `GET`  | `/report/html/{scan_id}` | HTML report |
| `GET`  | `/report/pdf/{scan_id}` | PDF report (needs WeasyPrint's system libraries, included in Docker) |
| `GET`  | `/report/metrics` | NLP + CV model metrics |
| `GET`  | `/health` | Health check |

Admin endpoints need the `X-API-Key` header.

---

##  Security and Privacy

- Set `APP_ENV=production` on a server. The API then refuses to start with weak or published secrets.
- Also set `ALLOWED_HOSTS` and `CORS_ORIGINS` to your own addresses, and serve the API over HTTPS.
- Emails, card, account, phone and PAN numbers are masked before a scan is stored. Screenshots are not stored.
- Anyone who has a report link can open that report, so share links with care.
- The extension does not auto-scan pages that contain a password field.

---

##  ML Models

### NLP: Legal-BERT Multi-label Classifier

- **Base model**: `nlpaueb/legal-bert-base-uncased`
- **Task**: Multi-label classification of T&C clauses
- **Labels**: `fee_burial`, `auto_renewal_trap`, `urgency_language`, `ambiguous_opt_out`, `misleading_free`, `clean`
- **Text rules** add `confirmshaming`, `forced_arbitration`, `unilateral_changes`, `third_party_sharing` (`backend/app/services/pattern_rules.py`)
- **Training**: `ml/nlp/train.py`
- **Weights**: Place in `ml/weights/nlp_model/`

### CV: ResNet-50 Screenshot Classifier

- **Base model**: ImageNet pretrained ResNet-50
- **Task**: Multi-label classification of UI screenshots
- **Labels**: `pre_checked_consent`, `hidden_unsubscribe`, `misleading_cta_color`, `small_print_placement`, `clean`
- **Training**: `ml/cv/train.py`
- **Weights**: Place in `ml/weights/cv_model/cv_model.pt`

Both models fall back to **heuristic mock classifiers** when weights are absent, so the entire system works end-to-end without training.

---

##  Environment Variables

See `backend/.env.example` for all options. Key settings:

| Variable | Default | Description |
|----------|---------|-------------|
| `MONGO_URI` | `mongodb://localhost:27017` | MongoDB connection |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection |
| `USE_LOCAL_VECTOR_DB` | `true` | Use ChromaDB (no Pinecone key needed) |
| `PINECONE_API_KEY` | *(empty)* | Set to use Pinecone instead |
| `USE_LOCAL_STORAGE` | `true` | Use local filesystem (no S3 key needed) |
| `NLP_WEIGHT` | `0.6` | NLP contribution to risk score |
| `CV_ENABLED` | `false` | Use the image model in scans. Off until it is retrained: it scores no better than chance |
| `CV_WEIGHT` | `0.4` | CV contribution to risk score |
| `ADMIN_API_KEY` | `dev-secret-change-me` | Admin endpoint auth key |

---

##  Running Tests

```bash
cd backend
pytest tests/ -v --asyncio-mode=auto
```

---

##  Project Structure

```
dark-pattern-detector/
├── backend/          FastAPI backend
├── ml/               ML training & inference
│   ├── nlp/          Legal-BERT NLP classifier
│   └── cv/           ResNet-50 CV classifier
├── extension/        Chrome Extension (MV3)
├── admin/            React + Vite Admin UI
├── docker-compose.yml
└── README.md
```

---

##  Deployment

This section describes how to host the **Admin UI** (`admin/`) as a static website on AWS S3.

### Build output

| Command | Output folder |
|---------|---------------|
| `npm run build` (inside `admin/`) | `admin/dist/` |

Vite places all compiled assets (HTML, JS bundles, CSS) into `admin/dist/`.

---

### 1 — Create an S3 bucket

```bash
# Replace <YOUR-BUCKET-NAME> with a globally unique name, e.g. deceptiscan-admin-prod
aws s3api create-bucket \
  --bucket <YOUR-BUCKET-NAME> \
  --region us-east-1
```

> For regions **other than** `us-east-1` add `--create-bucket-configuration LocationConstraint=<region>`.

---

### 2 — Disable "Block Public Access"

S3 blocks public access by default. Disable it so the bucket policy in step 3 can take effect.

```bash
aws s3api put-public-access-block \
  --bucket <YOUR-BUCKET-NAME> \
  --public-access-block-configuration \
    "BlockPublicAcls=false,IgnorePublicAcls=false,BlockPublicPolicy=false,RestrictPublicBuckets=false"
```

---

### 3 — Attach a public-read bucket policy

Save the following JSON as `bucket-policy.json` (replace `<YOUR-BUCKET-NAME>`):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "PublicReadGetObject",
      "Effect": "Allow",
      "Principal": "*",
      "Action": "s3:GetObject",
      "Resource": "arn:aws:s3:::<YOUR-BUCKET-NAME>/*"
    }
  ]
}
```

Apply it:

```bash
aws s3api put-bucket-policy \
  --bucket <YOUR-BUCKET-NAME> \
  --policy file://bucket-policy.json
```

>  **Never commit `bucket-policy.json` with a real account ID or bucket ARN into version control.**
> Generate it on the fly or keep it in a gitignored local file.

---

### 4 — Enable static website hosting

```bash
aws s3 website s3://<YOUR-BUCKET-NAME>/ \
  --index-document index.html \
  --error-document index.html
```

Both `--index-document` and `--error-document` point to `index.html` so that React Router's client-side routes work correctly on deep links (e.g. `/flags/123`).

---

### 5 — Deploy

Set credentials in your shell (or use an AWS CLI named profile — never hardcode these):

```bash
export AWS_ACCESS_KEY_ID=<your-access-key-id>
export AWS_SECRET_ACCESS_KEY=<your-secret-access-key>
export AWS_DEFAULT_REGION=us-east-1
export S3_BUCKET=<YOUR-BUCKET-NAME>
```

**Option A — deploy script (recommended):**

```bash
bash admin/scripts/deploy-s3.sh
```

**Option B — manual sync:**

```bash
cd admin
npm run build

# Hashed JS/CSS bundles — long cache
aws s3 sync dist/ s3://<YOUR-BUCKET-NAME>/ \
  --delete \
  --cache-control "public,max-age=31536000,immutable" \
  --exclude "index.html"

# index.html — never cache
aws s3 cp dist/index.html s3://<YOUR-BUCKET-NAME>/index.html \
  --cache-control "no-cache,no-store,must-revalidate" \
  --content-type "text/html"
```

---

### 6 — Access the site

```
http://<YOUR-BUCKET-NAME>.s3-website-<region>.amazonaws.com
```

For HTTPS and a custom domain, attach a **CloudFront distribution** pointed at the S3 website endpoint and issue a certificate via **AWS Certificate Manager**.

---

### IAM permissions required

The IAM user or role running the deploy needs at minimum:

```json
{
  "Effect": "Allow",
  "Action": [
    "s3:PutObject",
    "s3:DeleteObject",
    "s3:ListBucket"
  ],
  "Resource": [
    "arn:aws:s3:::<YOUR-BUCKET-NAME>",
    "arn:aws:s3:::<YOUR-BUCKET-NAME>/*"
  ]
}
```

Add `"cloudfront:CreateInvalidation"` if you use the optional CloudFront cache-invalidation step in `deploy-s3.sh`.
