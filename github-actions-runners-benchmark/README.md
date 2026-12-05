# GitHub Actions runners benchmark

Code for the blog post "I Wasted an Afternoon Tuning My GitHub Actions Runners. The Problem Was Never the YAML."

It's a small S3 browser: a Rust API that lists objects in a bucket and a React UI that shows them. The app is simple on purpose. The **build** is the point. It's slow in the ways real builds are slow:

| Part | What it stresses | Why |
| --- | --- | --- |
| `api/` (Rust: AWS SDK, tokio, axum) | **CPU** | Hundreds of crates to compile, plus thin LTO at link time |
| `web/` (React + TypeScript + Vite) | **Disk I/O** | `npm ci` writes thousands of small files |
| `Dockerfile` (multi-stage) | **Everything + cache** | Both builds in one image, with BuildKit layer caching |

## Layout

```
github-actions-runners-benchmark/
├── api/                    Rust API (GET /healthz, GET /api/buckets/{bucket}/objects)
├── web/                    React UI, served by the API from STATIC_DIR
├── scripts/timing_report.py  Turns a run's job timings into a markdown table
├── Dockerfile
└── README.md
../.github/workflows/runners-benchmark.yml
```

## Run the benchmark

The workflow runs every job twice in parallel, once on a GitHub-hosted runner and once on an Avrea runner, against the same commit. A final `report` job writes a side-by-side timing table to the run's **Summary** page.

1. Install the Avrea GitHub App on this repo. Without it, the Avrea jobs sit in the queue forever.
2. **Actions → Runners benchmark → Run workflow.**

Run it in this order:

| Run | `cache` input | What it measures |
| --- | --- | --- |
| 1. Cold | unticked | Raw hardware. No `actions/cache`, no Docker layer cache |
| 2. Warm-up | ticked | Fills the caches. Ignore these numbers |
| 3. Warm | ticked | Cached build with nothing changed |
| 4. Code change | ticked | Edit one line in `api/src/listing.rs`, commit, run again. This is the build your team actually waits for |

Repeat each run three times and use the median. One run is an anecdote.

### Keep the comparison fair

- **Match the size.** This repo is public, so `ubuntu-latest` gets 4 vCPU / 16 GB, which matches `avrea-ubuntu-latest-4-vcpu`. On a **private** repo, `ubuntu-latest` is 2 vCPU / 8 GB: set `avrea_runner` to `avrea-ubuntu-latest-2-vcpu`.
- **Same cache config on both sides.** Both use `actions/cache` and BuildKit's `type=gha` backend. On Avrea, `actions/cache` is routed to the colocated cache automatically, and the Docker step adds `url_v2=https://cache.avrea.com/` to point BuildKit at it.
- **What "cold" means.** A cold run turns off the caches the workflow controls. Avrea's package proxies for crates.io and npm sit at the infrastructure level and stay on, so call it out if you quote cold numbers.
- **Queue time is reported separately** and kept out of the job durations.

## Run it locally

```bash
# API
cd api
cargo test
AWS_PROFILE=your-profile AWS_REGION=eu-west-1 STATIC_DIR=../web/dist cargo run --release

# UI (dev server proxies /api to :8080)
cd web
npm ci
npm run dev

# Or the whole thing in Docker
docker build -t s3-browser .
docker run --rm -p 8080:8080 -e AWS_REGION=eu-west-1 \
  -e AWS_ACCESS_KEY_ID -e AWS_SECRET_ACCESS_KEY -e AWS_SESSION_TOKEN s3-browser
```

Open http://localhost:8080, type a bucket name, and list its objects. The API only needs `s3:ListBucket`.

## Timing report on its own

```bash
gh api "repos/OWNER/REPO/actions/runs/RUN_ID/attempts/1/jobs?per_page=100" > jobs.json
python3 scripts/timing_report.py jobs.json \
  --baseline ubuntu-latest --candidate avrea-ubuntu-latest-4-vcpu --title "cache off"
```
