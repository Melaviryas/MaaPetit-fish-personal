//! Explicit local cleanup for the user’s old OS credential entries.
use super::keychain::{normalize_project, CredentialStore, OsCredentialStore};

/// 系统凭据清理报告：区分枚举命中的账户与兜底尝试删除的已知键。
#[derive(Debug, Default, PartialEq, Eq)]
pub struct ClearCredentialsReport {
    pub enumerated_deleted: Vec<String>,
    pub fallback_attempted: Vec<String>,
    pub failed: Vec<(String, String)>,
}

/// 清理系统凭据库中的 MaaPetit 凭据条目。
///
/// - `project == None`：枚举 `com.maapetit.mxu` 下全部账户并逐项删除。
/// - `project == Some(p)`：按 `:{normalize_project(p)}` 精确匹配枚举项，并合并已知兜底键
///   （`mirrorchyan-cdk`、`github-pat`、`config-v2`）；即使 `list_accounts()` 失败也不短路，
///   继续尝试删除已知兜底键，最后汇总所有错误。
pub(crate) fn clear_credentials(
    store: &dyn CredentialStore,
    project: Option<&str>,
) -> Result<ClearCredentialsReport, String> {
    use std::collections::BTreeSet;

    let mut report = ClearCredentialsReport::default();
    let mut errors: Vec<String> = Vec::new();

    match project {
        None => {
            let accounts = store.list_accounts()?;
            let unique: BTreeSet<String> = accounts.into_iter().collect();
            for account in unique {
                match store.delete(&account) {
                    Ok(()) => report.enumerated_deleted.push(account),
                    Err(err) => {
                        errors.push(format!("{account}: {err}"));
                        report.failed.push((account, err));
                    }
                }
            }
        }
        Some(raw_project) => {
            let norm = normalize_project(raw_project);
            let mut enumerated = BTreeSet::new();
            match store.list_accounts() {
                Ok(accounts) => {
                    for account in accounts {
                        if account
                            .split_once(':')
                            .is_some_and(|(_, proj)| proj == norm)
                        {
                            enumerated.insert(account);
                        }
                    }
                }
                Err(err) => {
                    errors.push(format!("list_accounts: {err}"));
                }
            }

            let fallback_keys = [
                format!("mirrorchyan-cdk:{norm}"),
                format!("github-pat:{norm}"),
                format!("config-v2:{norm}"),
            ];

            for account in &enumerated {
                match store.delete(account) {
                    Ok(()) => report.enumerated_deleted.push(account.clone()),
                    Err(err) => {
                        errors.push(format!("{account}: {err}"));
                        report.failed.push((account.clone(), err));
                    }
                }
            }

            for account in fallback_keys {
                if enumerated.contains(&account) {
                    continue;
                }
                match store.delete(&account) {
                    Ok(()) => report.fallback_attempted.push(account),
                    Err(err) => {
                        errors.push(format!("{account}: {err}"));
                        report.failed.push((account, err));
                    }
                }
            }
        }
    }

    if errors.is_empty() {
        Ok(report)
    } else {
        Err(format!("清理系统凭据失败：{}", errors.join("；")))
    }
}

/// 使用操作系统原生凭据库清理凭据条目。
pub fn clear_os_credentials(project: Option<&str>) -> Result<ClearCredentialsReport, String> {
    clear_credentials(&OsCredentialStore, project)
}

#[cfg(test)]
pub(super) mod tests {
    use super::*;
    use std::collections::HashMap;
    use std::sync::Mutex;

    #[derive(Default)]
    pub(crate) struct MemoryStore {
        entries: Mutex<HashMap<String, String>>,
        fail_set: bool,
        fail_get: bool,
        fail_list: bool,
        fail_delete_accounts: Mutex<Vec<String>>,
    }

    impl CredentialStore for MemoryStore {
        fn set(&self, account: &str, secret: &str) -> Result<(), String> {
            if self.fail_set {
                return Err("测试：凭据库不可用".to_string());
            }
            self.entries
                .lock()
                .unwrap()
                .insert(account.to_string(), secret.to_string());
            Ok(())
        }

        fn get(&self, account: &str) -> Result<Option<String>, String> {
            if self.fail_get {
                return Err("测试：凭据库不可用".to_string());
            }
            Ok(self.entries.lock().unwrap().get(account).cloned())
        }

        fn delete(&self, account: &str) -> Result<(), String> {
            if self
                .fail_delete_accounts
                .lock()
                .unwrap()
                .iter()
                .any(|item| item == account)
            {
                return Err(format!("测试：删除 {account} 失败"));
            }
            self.entries.lock().unwrap().remove(account);
            Ok(())
        }

        fn list_accounts(&self) -> Result<Vec<String>, String> {
            if self.fail_list {
                return Err("测试：列举凭据失败".to_string());
            }
            let mut keys: Vec<String> = self.entries.lock().unwrap().keys().cloned().collect();
            keys.sort();
            Ok(keys)
        }
    }

    #[test]
    fn clear_credentials_for_project_removes_v2_key_and_preserves_other_projects() {
        let store = MemoryStore::default();
        store.set("mirrorchyan-cdk:MaaPetit", "cdk").unwrap();
        store.set("github-pat:MaaPetit", "pat").unwrap();
        store.set("config-v2:MaaPetit", "kek").unwrap();
        store.set("future-kind:MaaPetit", "extra").unwrap();
        store.set("config-v2:OtherProject", "other-kek").unwrap();
        store
            .set("mirrorchyan-cdk:OtherProject", "other-cdk")
            .unwrap();

        let report = clear_credentials(&store, Some("  MaaPetit ")).unwrap();
        assert_eq!(
            report.enumerated_deleted,
            vec![
                "config-v2:MaaPetit",
                "future-kind:MaaPetit",
                "github-pat:MaaPetit",
                "mirrorchyan-cdk:MaaPetit",
            ]
        );
        assert!(report.fallback_attempted.is_empty());
        assert!(report.failed.is_empty());
        assert_eq!(store.get("config-v2:MaaPetit").unwrap(), None);
        assert_eq!(
            store.get("config-v2:OtherProject").unwrap().as_deref(),
            Some("other-kek")
        );
        assert_eq!(
            store
                .get("mirrorchyan-cdk:OtherProject")
                .unwrap()
                .as_deref(),
            Some("other-cdk")
        );
    }

    #[test]
    fn clear_credentials_for_project_runs_fallbacks_even_when_list_fails() {
        let store = MemoryStore {
            fail_list: true,
            ..Default::default()
        };
        store.set("mirrorchyan-cdk:MaaPetit", "cdk").unwrap();
        store.set("github-pat:MaaPetit", "pat").unwrap();
        store.set("config-v2:MaaPetit", "kek").unwrap();
        store.set("config-v2:OtherProject", "keep").unwrap();

        let err = clear_credentials(&store, Some("MaaPetit")).unwrap_err();
        assert!(err.contains("list_accounts"));
        assert_eq!(store.get("mirrorchyan-cdk:MaaPetit").unwrap(), None);
        assert_eq!(store.get("github-pat:MaaPetit").unwrap(), None);
        assert_eq!(store.get("config-v2:MaaPetit").unwrap(), None);
        assert_eq!(
            store.get("config-v2:OtherProject").unwrap().as_deref(),
            Some("keep")
        );
    }

    #[test]
    fn clear_credentials_all_continues_past_single_failure() {
        let store = MemoryStore::default();
        store.set("a:MaaPetit", "1").unwrap();
        store.set("b:MaaPetit", "2").unwrap();
        store.set("c:Other", "3").unwrap();
        store
            .fail_delete_accounts
            .lock()
            .unwrap()
            .push("b:MaaPetit".to_string());

        let err = clear_credentials(&store, None).unwrap_err();
        assert!(err.contains("b:MaaPetit"));
        assert_eq!(store.get("a:MaaPetit").unwrap(), None);
        assert_eq!(store.get("b:MaaPetit").unwrap().as_deref(), Some("2"));
        assert_eq!(store.get("c:Other").unwrap(), None);
    }
}
