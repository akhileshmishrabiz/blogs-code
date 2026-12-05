//! s3-browser: a tiny API that lists objects in an S3 bucket and serves a web UI.
//!
//! The app itself is small on purpose. The point of this repo is the build:
//! the AWS SDK, tokio and axum make for a slow, CPU-bound Rust compile, and the
//! UI adds an npm install that hammers the disk. Perfect for comparing
//! GitHub Actions runners.

mod listing;

use std::net::SocketAddr;

use axum::{
    extract::{Path, Query, State},
    http::StatusCode,
    response::{IntoResponse, Response},
    routing::get,
    Json, Router,
};
use serde::Deserialize;
use serde_json::json;
use tower_http::{services::ServeDir, trace::TraceLayer};
use tracing_subscriber::EnvFilter;

#[derive(Clone)]
struct AppState {
    s3: aws_sdk_s3::Client,
}

#[derive(Debug, Deserialize)]
struct ListParams {
    #[serde(default)]
    prefix: String,
}

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt()
        .with_env_filter(EnvFilter::try_from_default_env().unwrap_or_else(|_| "info".into()))
        .init();

    let config = aws_config::load_from_env().await;
    let state = AppState {
        s3: aws_sdk_s3::Client::new(&config),
    };

    let static_dir = std::env::var("STATIC_DIR").unwrap_or_else(|_| "./static".to_string());
    let port: u16 = std::env::var("PORT")
        .ok()
        .and_then(|p| p.parse().ok())
        .unwrap_or(8080);

    let addr = SocketAddr::from(([0, 0, 0, 0], port));
    let listener = tokio::net::TcpListener::bind(addr)
        .await
        .expect("failed to bind port");
    tracing::info!(%addr, static_dir, "s3-browser listening");

    axum::serve(listener, router(state, &static_dir))
        .await
        .expect("server error");
}

fn router(state: AppState, static_dir: &str) -> Router {
    Router::new()
        .route("/healthz", get(health))
        .route("/api/buckets/{bucket}/objects", get(list_objects))
        .fallback_service(ServeDir::new(static_dir))
        .layer(TraceLayer::new_for_http())
        .with_state(state)
}

async fn health() -> Json<serde_json::Value> {
    Json(json!({ "status": "ok", "version": env!("CARGO_PKG_VERSION") }))
}

async fn list_objects(
    State(state): State<AppState>,
    Path(bucket): Path<String>,
    Query(params): Query<ListParams>,
) -> Response {
    let result = state
        .s3
        .list_objects_v2()
        .bucket(&bucket)
        .prefix(&params.prefix)
        .max_keys(200)
        .send()
        .await;

    match result {
        Ok(output) => {
            let objects = output
                .contents()
                .iter()
                .map(|o| {
                    listing::object(
                        o.key().unwrap_or_default(),
                        o.size().unwrap_or_default().max(0) as u64,
                        o.last_modified().map(|t| t.to_string()),
                    )
                })
                .collect();
            let truncated = output.is_truncated().unwrap_or(false);
            Json(listing::build_listing(
                &bucket,
                &params.prefix,
                truncated,
                objects,
            ))
            .into_response()
        }
        Err(err) => {
            tracing::warn!(bucket, error = ?err, "list_objects_v2 failed");
            (
                StatusCode::BAD_GATEWAY,
                Json(json!({ "error": "could not list bucket", "bucket": bucket })),
            )
                .into_response()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use axum::body::Body;
    use axum::http::Request;
    use http_body_util::BodyExt;
    use tower::ServiceExt;

    fn test_state() -> AppState {
        // Offline client: no credentials or network needed to build the router.
        let config = aws_sdk_s3::Config::builder()
            .behavior_version(aws_sdk_s3::config::BehaviorVersion::latest())
            .region(aws_sdk_s3::config::Region::new("us-east-1"))
            .build();
        AppState {
            s3: aws_sdk_s3::Client::from_conf(config),
        }
    }

    #[tokio::test]
    async fn health_returns_ok() {
        let app = router(test_state(), "./does-not-exist");
        let response = app
            .oneshot(Request::get("/healthz").body(Body::empty()).unwrap())
            .await
            .unwrap();
        assert_eq!(response.status(), StatusCode::OK);

        let body = response.into_body().collect().await.unwrap().to_bytes();
        let value: serde_json::Value = serde_json::from_slice(&body).unwrap();
        assert_eq!(value["status"], "ok");
    }

    #[tokio::test]
    async fn unknown_static_path_is_404() {
        let app = router(test_state(), "./does-not-exist");
        let response = app
            .oneshot(Request::get("/nope.txt").body(Body::empty()).unwrap())
            .await
            .unwrap();
        assert_eq!(response.status(), StatusCode::NOT_FOUND);
    }
}
