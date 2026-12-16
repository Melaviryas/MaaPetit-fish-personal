//! Browser adapters for explicit notification tests and new QQ bindings.
use super::*;
use maapetit_notification as notify;

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Test {
    config: notify::NotificationConfig,
    locale: Option<String>,
}

/// Test only a newly supplied complete channel, never substitute stored secrets.
pub(super) async fn test(State(state): State<WebState>, Json(request): Json<Test>) -> impl IntoResponse {
    if !state.app_config.external_notices_allowed() || !matches!(request.config.kind.as_str(), "qqBot" | "customWebhook") {
        return StatusCode::FORBIDDEN.into_response();
    }
    Json(notify::test_external_notification_v2(request.config, request.locale).await).into_response()
}

/// Begin a new scan-to-bind session.
pub(super) async fn start(State(state): State<WebState>) -> impl IntoResponse {
    if !state.app_config.external_notices_allowed() {
        return StatusCode::FORBIDDEN.into_response();
    }
    notify::qq_bind_start()
        .await
        .map(Json)
        .map_err(|_| StatusCode::BAD_GATEWAY)
        .into_response()
}

#[derive(serde::Deserialize)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub(super) struct Binding {
    session_id: String,
}

/// Poll the new binding using the short-lived identifier issued by the provider.
pub(super) async fn poll(State(state): State<WebState>, Json(binding): Json<Binding>) -> impl IntoResponse {
    if !state.app_config.external_notices_allowed() {
        return StatusCode::FORBIDDEN.into_response();
    }
    notify::qq_bind_poll(binding.session_id)
        .await
        .map(Json)
        .map_err(|_| StatusCode::BAD_GATEWAY)
        .into_response()
}
