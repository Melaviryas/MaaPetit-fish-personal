//! Fishing account identity backed by the game-account index.
use maapetit_storage::{get_app_data_dir, read_json, write_atomic};
use serde_json::{json, Value};
use std::path::Path;

pub(super) fn valid_account_key(key: &str) -> bool {
    key.strip_prefix("CN:").is_some_and(|uid| {
        !uid.is_empty() && uid.len() <= 32 && uid.bytes().all(|c| c.is_ascii_digit())
    })
}

/// Project the selected fishing identity. Do not read or expose other account journals.
fn read_account_identity(root: &Path) -> Result<Value, String> {
    let index = read_json(&root.join("config/accounts/index.json"))?.unwrap_or(json!({}));
    let key = index["active_game_account"]
        .as_str()
        .filter(|key| valid_account_key(key));
    Ok(json!({
        "account_key": key,
        "uid": key.map(|value| &value[3..]),
    }))
}

fn read_account_state() -> Result<Value, String> {
    read_account_identity(&get_app_data_dir()?)
}

pub(crate) fn multi_account_stats_enabled_in(root: &Path) -> bool {
    let cfg_path = root.join("config/mxu-MaaPetit.json");
    let Ok(Some(doc)) = read_json(&cfg_path) else {
        return true;
    };
    doc.get("settings")
        .and_then(|s| s.get("multiAccountStats"))
        .and_then(Value::as_bool)
        .unwrap_or(true)
}

fn remove_file_if_exists(path: &Path) -> Result<(), String> {
    match std::fs::remove_file(path) {
        Ok(()) => Ok(()),
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => Ok(()),
        Err(err) => Err(format!("无法删除统计文件 {}: {err}", path.display())),
    }
}

/// 只删除指定 `CN:<uid>` 的钓鱼统计，并重置匹配的当前 UID 与钓鱼足迹状态。
/// 不读取或修改其他类别的记录。
pub fn delete_stats_account_in(root: &Path, account_key: &str) -> Result<Value, String> {
    let trimmed = account_key.trim();
    if !valid_account_key(trimmed) {
        return Err("无效的账号 UID，仅支持移除指定 UID 记录。".into());
    }
    let uid = &trimmed[3..];

    let fishing_dir = root.join("config/fishing_stats");
    if fishing_dir.is_dir() {
        let lock = std::fs::OpenOptions::new()
            .create(true)
            .truncate(false)
            .read(true)
            .write(true)
            .open(fishing_dir.join("store.lock"))
            .map_err(|_| "无法打开钓鱼统计锁文件。")?;
        lock.lock().map_err(|_| "无法锁定钓鱼统计文件。")?;
        remove_file_if_exists(&fishing_dir.join("CN").join(format!("{uid}.json")))?;
    }

    let state_path = root.join("config/account_state.json");
    if state_path.is_file() {
        let lock = std::fs::OpenOptions::new()
            .create(true)
            .truncate(false)
            .read(true)
            .write(true)
            .open(root.join("config/account_state.lock"))
            .map_err(|_| "无法打开账号状态锁文件。")?;
        lock.lock().map_err(|_| "无法锁定账号状态文件。")?;
        if let Some(mut state) = read_json(&state_path)? {
            let mut changed = false;
            if let Some(obj) = state.as_object_mut() {
                if obj
                    .get("current_uid")
                    .and_then(Value::as_str)
                    .map(str::trim)
                    .is_some_and(|cur| cur == trimmed || cur == uid)
                {
                    obj.insert("current_uid".to_string(), Value::Null);
                    changed = true;
                }
                if let Some(accounts) = obj.get_mut("accounts").and_then(Value::as_object_mut) {
                    for candidate in [trimmed, uid] {
                        let should_remove = if let Some(bucket) =
                            accounts.get_mut(candidate).and_then(Value::as_object_mut)
                        {
                            if bucket.remove("fishing_footprints_scheduled_claim").is_some() {
                                changed = true;
                            }
                            bucket.keys().all(|k| k == "last_seen_at")
                        } else {
                            false
                        };
                        if should_remove && accounts.remove(candidate).is_some() {
                            changed = true;
                        }
                    }
                }
            }
            if changed {
                let bytes =
                    serde_json::to_vec_pretty(&state).map_err(|_| "账号状态编码失败。")?;
                write_atomic(&state_path, bytes).map_err(|_| "无法更新账号状态文件。")?;
            }
        }
    }

    let fishing = super::fishing_stats::build_fishing_stats_response_in_root(root, None)?;
    Ok(json!({
        "fishing": fishing,
    }))
}

/// 读取当前激活账号状态快照的核心实现（不依赖 Tauri）。
pub async fn get_account_state() -> Result<Value, String> {
    tokio::task::spawn_blocking(read_account_state)
        .await
        .map_err(|error| error.to_string())?
}

/// 移除指定 UID 的统计记录并通过回调通知事件总线的核心实现（不依赖 Tauri）。
pub async fn delete_stats_account(
    on_change: impl FnOnce(),
    account_key: String,
) -> Result<Value, String> {
    let result = tokio::task::spawn_blocking(move || {
        let root = get_app_data_dir()?;
        delete_stats_account_in(&root, &account_key)
    })
    .await
    .map_err(|error| error.to_string())??;
    on_change();
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn make_temp_root(tag: &str) -> PathBuf {
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let dir = std::env::temp_dir().join(format!(
            "maapetit_account_state_{tag}_{}_{nanos}",
            std::process::id()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn fishing_identity_does_not_open_or_change_legacy_journals() {
        let root = make_temp_root("identity");
        std::fs::create_dir_all(root.join("config/accounts/CN")).unwrap();
        std::fs::write(
            root.join("config/accounts/index.json"),
            r#"{"active_game_account":"CN:012345678","legacy":{"secret":"do not expose"}}"#,
        )
        .unwrap();
        for name in ["account_state.json", "accounts/CN/012345678.json"] {
            let path = root.join("config").join(name);
            std::fs::write(&path, b"legacy bytes not required for fishing").unwrap();
            assert_eq!(
                read_account_identity(&root).unwrap(),
                json!({"account_key":"CN:012345678","uid":"012345678"})
            );
            assert_eq!(
                std::fs::read(path).unwrap(),
                b"legacy bytes not required for fishing"
            );
        }
        std::fs::write(
            root.join("config/accounts/index.json"),
            r#"{"active_game_account":"external"}"#,
        )
        .unwrap();
        assert_eq!(
            read_account_identity(&root).unwrap(),
            json!({"account_key":null,"uid":null})
        );
        std::fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn multi_account_stats_enabled_defaults_true_and_honors_false() {
        let root = make_temp_root("toggle");
        assert!(multi_account_stats_enabled_in(&root));

        let cfg_dir = root.join("config");
        std::fs::create_dir_all(&cfg_dir).unwrap();
        let cfg_path = cfg_dir.join("mxu-MaaPetit.json");

        std::fs::write(&cfg_path, r#"{"settings":{}}"#).unwrap();
        assert!(multi_account_stats_enabled_in(&root));

        std::fs::write(&cfg_path, r#"{"settings":{"multiAccountStats":true}}"#).unwrap();
        assert!(multi_account_stats_enabled_in(&root));

        std::fs::write(&cfg_path, r#"{"settings":{"multiAccountStats":false}}"#).unwrap();
        assert!(!multi_account_stats_enabled_in(&root));

        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn delete_stats_account_removes_fishing_only_and_keeps_unrelated_state() {
        let root = make_temp_root("delete_uid");
        let fish_cn = root.join("config/fishing_stats/CN");
        let harvest_cn = root.join("config/harvest_stats/CN");
        std::fs::create_dir_all(&fish_cn).unwrap();
        std::fs::create_dir_all(&harvest_cn).unwrap();

        // Seed a bogus 6-digit OCR UID and a valid 9-digit sibling UID.
        std::fs::write(fish_cn.join("102337.json"), r#"{"schema_version":1,"days":{}}"#).unwrap();
        std::fs::write(fish_cn.join("102337275.json"), r#"{"schema_version":1,"days":{}}"#).unwrap();
        std::fs::write(
            harvest_cn.join("102337.json"),
            r#"{"schema_version":1,"kinds":{"shore":{"days":{}},"insect":{"days":{}}}}"#,
        )
        .unwrap();
        std::fs::write(
            harvest_cn.join("102337275.json"),
            r#"{"schema_version":1,"kinds":{"shore":{"days":{}},"insect":{"days":{}}}}"#,
        )
        .unwrap();

        let state_path = root.join("config/account_state.json");
        std::fs::write(
            &state_path,
            serde_json::to_vec_pretty(&json!({
                "current_uid": "CN:102337",
                "accounts": {
                    "CN:102337": {
                        "last_seen_at": "2026-12-16T08:00:00+08:00",
                        "fishing_footprints_scheduled_claim": {"2026-12-16": true}
                    },
                    "CN:102337275": {
                        "last_seen_at": "2026-12-16T09:00:00+08:00",
                        "redeemed_codes": ["CODE_A"],
                        "fishing_footprints_scheduled_claim": {"2026-12-16": true}
                    }
                }
            }))
            .unwrap(),
        )
        .unwrap();

        // Reject default and invalid keys.
        assert!(delete_stats_account_in(&root, "default").is_err());
        assert!(delete_stats_account_in(&root, "CN:../etc").is_err());
        assert!(delete_stats_account_in(&root, "").is_err());

        // Delete bogus 6-digit UID.
        let res = delete_stats_account_in(&root, "CN:102337").unwrap();
        assert!(!fish_cn.join("102337.json").exists());
        assert!(harvest_cn.join("102337.json").is_file());
        assert!(fish_cn.join("102337275.json").is_file());
        assert!(harvest_cn.join("102337275.json").is_file());
        assert_eq!(res["fishing"]["selected_key"], "CN:102337275");
        assert!(res.get("harvest").is_none());

        let state = read_json(&state_path).unwrap().unwrap();
        assert!(state["current_uid"].is_null());
        assert!(state["accounts"].get("CN:102337").is_none());
        assert_eq!(state["accounts"]["CN:102337275"]["redeemed_codes"][0], "CODE_A");

        // Deleting a sibling UID removes only its fishing ledger and fishing-only field,
        // while preserving its redeemed_codes bucket.
        let res2 = delete_stats_account_in(&root, "CN:102337275").unwrap();
        assert!(!fish_cn.join("102337275.json").exists());
        assert!(harvest_cn.join("102337275.json").is_file());
        assert_eq!(res2["fishing"]["selected_key"], "default");
        assert!(res2.get("harvest").is_none());

        let state2 = read_json(&state_path).unwrap().unwrap();
        assert_eq!(state2["accounts"]["CN:102337275"]["redeemed_codes"][0], "CODE_A");
        assert!(state2["accounts"]["CN:102337275"]
            .get("fishing_footprints_scheduled_claim")
            .is_none());

        let _ = std::fs::remove_dir_all(&root);
    }
}
