//! Opt-in receipts for this personal edition. Imports cannot grant notification consent.
use crate::AppConfigState;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{collections::BTreeMap, fs, path::Path};

const EDITION: &str = "MaaPetit-fish-personal/v0.6.0";
const FILE: &str = "personal-fishing-notices-v1.json";
const DORMANT_KEYS: [&str; 2] = ["externalNotification", "runResultWebhook"];

#[derive(Default, Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
struct Receipt {
    edition: String,
    local: bool,
    external: bool,
    channels: BTreeMap<String, String>,
    weixin: Option<String>,
}

fn read(root: &Path) -> Receipt {
    fs::read(root.join("config").join(FILE))
        .ok()
        .and_then(|data| serde_json::from_slice::<Receipt>(&data).ok())
        .filter(|state| state.edition == EDITION)
        .unwrap_or_default()
}

fn update(root: &Path, apply: impl FnOnce(&mut Receipt) -> Result<(), String>) -> Result<(), String> {
    let dir = root.join("config");
    fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let lock = fs::File::options().create(true).truncate(false).read(true).write(true)
        .open(dir.join("personal-fishing-notices.lock")).map_err(|e| e.to_string())?;
    lock.lock().map_err(|e| e.to_string())?;
    let mut value = read(root);
    value.edition = EDITION.into();
    apply(&mut value)?;
    let bytes = serde_json::to_vec_pretty(&value).map_err(|e| e.to_string())?;
    maapetit_storage::write_atomic(&dir.join(FILE), bytes).map_err(|e| e.to_string())
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct PersonalNoticeSettings {
    pub local: bool,
    pub external: bool,
    pub automatic_channels: Vec<String>,
    pub weixin_automatic: bool,
}

#[derive(Deserialize)]
#[serde(rename_all = "camelCase")]
pub enum NoticeScope {
    Local,
    External,
}

fn channel_identity(channel: &Value) -> Option<(String, String)> {
    let id = channel["id"].as_str().filter(|s| valid_id(s))?;
    let kind = channel["type"].as_str()?;
    if !matches!(kind, "customWebhook" | "qqBot") {
        return None;
    }
    // Only the confirmed destination and template, never a raw credential, goes in the receipt.
    let data = serde_json::json!([
        kind, channel["url"], channel["headers"], channel["body"], channel["appId"],
        channel["appSecret"], channel["userOpenid"], channel["format"],
    ]);
    let sig = format!("{:x}", Sha256::digest(serde_json::to_vec(&data).ok()?));
    Some((id.into(), sig))
}

fn valid_id(s: &str) -> bool {
    !s.is_empty() && s.len() <= 256 && !s.chars().any(char::is_control)
}

impl AppConfigState {
    pub fn notice_settings(&self) -> PersonalNoticeSettings {
        let value = read(self.data());
        PersonalNoticeSettings {
            local: value.local,
            external: value.external,
            automatic_channels: if value.external {
                let snapshot = self.snapshot();
                snapshot.value["settings"]["externalNotification"]["configs"]
                    .as_array().into_iter().flatten()
                    .filter_map(channel_identity)
                    .filter_map(|(id, sig)| (value.channels.get(&id) == Some(&sig)).then_some(id))
                    .collect()
            } else {
                Vec::new()
            },
            weixin_automatic: value.external && value.weixin.is_some(),
        }
    }

    pub fn external_notices_allowed(&self) -> bool {
        read(self.data()).external
    }

    pub fn set_notice_master(&self, scope: NoticeScope, enabled: bool) -> Result<(), String> {
        update(self.data(), |receipt| {
            match scope {
                NoticeScope::Local => receipt.local = enabled,
                NoticeScope::External => {
                    if !enabled || !receipt.external {
                        receipt.channels.clear();
                        receipt.weixin = None;
                    }
                    receipt.external = enabled;
                }
            }
            Ok(())
        })
    }

    pub fn may_read_notice_channel(&self, id: &str) -> bool {
        let value = read(self.data());
        value.external && value.channels.contains_key(id)
    }

    pub fn notice_channel_allowed(&self, channel: &Value) -> bool {
        let value = read(self.data());
        value.external && channel_identity(channel)
            .is_some_and(|(id, sig)| value.channels.get(&id) == Some(&sig))
    }

    /// The caller is a deliberate approval in the desktop settings, never a config import.
    pub fn set_notice_channel(&self, id: &str, enabled: bool) -> Result<(), String> {
        if !valid_id(id) || !self.external_notices_allowed() {
            return Err("请先手动开启外部通知".into());
        }
        let signature = if enabled {
            let snapshot = self.snapshot();
            let channel = snapshot.value["settings"]["externalNotification"]["configs"]
                .as_array().into_iter().flatten().find(|c| c["id"] == id)
                .ok_or("请先保存此通知渠道")?;
            let (_, signature) = channel_identity(channel).ok_or("不支持的通知渠道")?;
            Some(signature)
        } else {
            None
        };
        update(self.data(), |receipt| {
            if !receipt.external { return Err("外部通知已关闭".into()); }
            if let Some(signature) = signature {
                receipt.channels.insert(id.into(), signature);
            } else {
                receipt.channels.remove(id);
            }
            Ok(())
        })
    }

    pub fn approved_notice_weixin(&self) -> Option<String> {
        let value = read(self.data());
        if value.external { value.weixin } else { None }
    }

    pub fn set_notice_weixin(&self, id: Option<String>) -> Result<(), String> {
        update(self.data(), |receipt| {
            if !receipt.external { return Err("请先手动开启外部通知".into()); }
            if id.as_deref().is_some_and(|s| !valid_id(s)) {
                return Err("无效的通知绑定".into());
            }
            receipt.weixin = id;
            Ok(())
        })
    }
}

pub(crate) fn take_dormant_notice_settings(config: &mut Value) -> Vec<(&'static str, Value)> {
    let Some(settings) = config.get_mut("settings").and_then(Value::as_object_mut) else {
        return Vec::new();
    };
    DORMANT_KEYS.iter().filter_map(|&key| settings.remove(key).map(|v| (key, v))).collect()
}

pub(crate) fn restore_dormant_notice_settings(config: &mut Value, archived: Vec<(&'static str, Value)>) {
    for (key, value) in archived {
        config["settings"][key] = value;
    }
}

/// Preserve opaque legacy bindings separately, without reading or reactivating them.
pub(crate) fn old_notice_channels(config: &Value) -> (Option<Value>, Vec<Value>) {
    let settings = &config["settings"];
    let old = settings["externalNotification"]["configs"].as_array().into_iter()
        .flatten().filter(|c| c["type"] == "legacyWebhook").cloned().collect();
    (settings.get("runResultWebhook").cloned(), old)
}

pub(crate) fn restore_old_notice_channels(
    config: &mut Value,
    archive: (Option<Value>, Vec<Value>),
) {
    let (old_url, mut old) = archive;
    if let Some(value) = old_url { config["settings"]["runResultWebhook"] = value; }
    if !old.is_empty() {
        let slot = &mut config["settings"]["externalNotification"]["configs"];
        if !slot.is_array() { *slot = Value::Array(Vec::new()); }
        if let Some(channels) = slot.as_array_mut() { channels.append(&mut old); }
    }
}

/// Do not silently invalidate a confirmation on unrelated edits: if the complete
/// approved config is semantically unchanged, retain its authenticated envelope.
pub(crate) fn preserve_unchanged_notice_envelopes(
    state: &AppConfigState, original: &Value, next: &mut Value,
) {
    if !state.external_notices_allowed() { return; }
    let Some(channels) = next["settings"]["externalNotification"]["configs"].as_array_mut() else { return };
    let previous = original["settings"]["externalNotification"]["configs"].as_array()
        .into_iter().flatten();
    let project = state.loaded_project_name().unwrap_or_default();
    for old in previous {
        if !state.notice_channel_allowed(old) { continue; }
        let Some(new) = channels.iter_mut().find(|value| value["id"] == old["id"]) else { continue };
        let (Ok(old_open), Ok(new_open)) = (crate::notification(project, old), crate::notification(project, new)) else { continue };
        if channel_identity(&old_open) != channel_identity(&new_open) { continue; }
        if let Some(object) = new.as_object_mut() {
            for field in ["url", "headers", "body", "appSecret"] {
                if let Some(value) = old.get(field) {
                    object.insert(field.into(), value.clone());
                }
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn legacy_flags_and_future_receipts_do_not_grant_consent() {
        let base = std::env::temp_dir().join(format!("personal-notice-{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        fs::create_dir_all(base.join("config")).unwrap();
        fs::write(
            base.join("config/mxu-MaaPetit.json"),
            r#"{"version":"1","instances":[],"settings":{"externalNotification":{"delivery":{"enable":true}},"fishingOverlayIslandRareToast":true}}"#,
        ).unwrap();
        assert!(!read(&base).external);
        assert!(!read(&base).local);
        fs::write(base.join("config").join(FILE), br#"{"edition":"old","local":true,"external":true,"channels":{},"weixin":"fake"}"#).unwrap();
        assert!(!read(&base).external);
        assert!(!read(&base).local);
        update(&base, |receipt| { receipt.local = true; Ok(()) }).unwrap();
        assert!(read(&base).local);
        assert!(!read(&base).external);
        let _ = fs::remove_dir_all(base);
    }
}
