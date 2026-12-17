//! Only the local desktop main window can reach this via personal_release.
//! Never take a filesystem path or an arbitrary helper operation from a package.
use super::personal::{helper, Maintenance};
use maapetit_maa::MaaState;
use serde::Deserialize;
use serde_json::{json, Value};
use std::path::Path;
use std::sync::Mutex;
use std::time::{Duration, Instant};

const EXPIRED: &str = "确认已失效，请刷新扩展列表后重试";
const LIFETIME: Duration = Duration::from_secs(600);

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "camelCase", deny_unknown_fields)]
pub(super) enum Action {
    List,
    Preview { archive: Vec<u8> },
    Cancel,
    Install { token: String },
    Enable { id: String, revision: String, enabled: bool },
    Save { id: String, revision: String, data: Value },
    Uninstall { id: String, revision: String, erase: bool },
    Erase { id: String, revision: String },
}

enum Review {
    Install { archive: Vec<u8>, token: String, revision: String, started: Instant },
    Erase { id: String, revision: String, started: Instant },
}

impl Review {
    fn install(self, approved: &str) -> Result<Value, String> {
        match self {
            Self::Install { archive, token, revision, started }
                if token == approved && started.elapsed() <= LIFETIME =>
                Ok(json!({"type":"install","archive":archive,"token":token,"revision":revision})),
            _ => Err(EXPIRED.into()),
        }
    }

    fn erase(self, selected: &str, approved: &str) -> Result<Value, String> {
        match self {
            Self::Erase { id, revision, started }
                if id == selected && revision == approved && started.elapsed() <= LIFETIME =>
                Ok(json!({"type":"erase","id":id,"revision":revision})),
            _ => Err(EXPIRED.into()),
        }
    }
}

// Separate from release review: startup metadata and the sidebar may load concurrently.
static PENDING: Mutex<Option<Review>> = Mutex::new(None);

pub(super) fn execute(root: &Path, state: &MaaState, action: Action) -> Result<Value, String> {
    let run = |params: Value| helper(root, json!({"op":"extensions","action":params}));
    let mut pending = PENDING.try_lock().map_err(|_| "请等待上次扩展操作完成")?;
    match action {
        Action::List => run(json!({"type":"list"})),
        Action::Cancel => {
            *pending = None;
            Ok(Value::Null)
        }
        Action::Preview { archive } => {
            *pending = None;
            if archive.is_empty() || archive.len() > 16 * 1024 {
                return Err("请选择不超过 16 KB 的扩展 ZIP".into());
            }
            let preview = run(json!({"type":"preview","archive":archive}))?;
            if preview["reason"] == "" {
                *pending = Some(Review::Install {
                    archive,
                    token: preview["token"].as_str().ok_or(EXPIRED)?.to_string(),
                    revision: preview["revision"].as_str().ok_or(EXPIRED)?.to_string(),
                    started: Instant::now(),
                });
            }
            Ok(preview)
        }
        change => {
            if !maapetit_maa::try_begin_storage_maintenance(state)? {
                return Err("请先停止钓鱼、做菜、辅助和测试，或等待更新完成".into());
            }
            let _guard = Maintenance(state);
            let consent = pending.take();
            match change {
                Action::Install { token } => run(consent.ok_or(EXPIRED)?.install(&token)?),
                Action::Erase { id, revision } => run(consent.ok_or(EXPIRED)?.erase(&id, &revision)?),
                Action::Enable { id, revision, enabled } =>
                    run(json!({"type":"enable","id":id,"revision":revision,"enabled":enabled})),
                Action::Save { id, revision, data } =>
                    run(json!({"type":"save","id":id,"revision":revision,"data":data})),
                Action::Uninstall { id, revision, erase } => {
                    // Always commit the uninstall FIRST, retaining all settings.
                    let result = run(json!({"type":"uninstall","id":id,"revision":revision}))?;
                    if erase {
                        *pending = Some(Review::Erase {
                            id,
                            revision: result["revision"].as_str().ok_or(EXPIRED)?.to_string(),
                            started: Instant::now(),
                        });
                    }
                    Ok(result)
                }
                _ => Err("未知扩展操作".into()),
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn pending_erase() -> Review {
        Review::Erase { id: "ext.a".into(), revision: "new".into(), started: Instant::now() }
    }

    #[test]
    fn erase_requires_the_same_extension_and_after_uninstall_revision() {
        assert!(pending_erase().erase("ext.b", "new").is_err());
        assert!(pending_erase().erase("ext.a", "old").is_err());
        assert!(pending_erase().install("new").is_err());
        assert_eq!(pending_erase().erase("ext.a", "new").unwrap()["id"], "ext.a");
    }

    #[test]
    fn install_uses_only_previewed_bytes_and_rejects_stale_consent() {
        let preview = |age| Review::Install { archive: vec![123], token: "seen".into(),
            revision: "old".into(), started: Instant::now() - age };
        assert!(preview(Duration::ZERO).install("changed").is_err());
        assert!(preview(LIFETIME + Duration::from_secs(1)).install("seen").is_err());
        assert_eq!(preview(Duration::ZERO).install("seen").unwrap()["archive"][0], 123);
        assert!(serde_json::from_value::<Action>(json!({"type":"install","token":"seen","archive":[]})).is_err());
        assert!(serde_json::from_value::<Action>(json!({"type":"erase","id":"ext.b"})).is_err());
    }
}
