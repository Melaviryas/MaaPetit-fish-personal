//! Personal edition only. No browser route, configurable host, file path, app launch or shell.
use maapetit_maa::MaaState;
use serde::Deserialize;
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    fs,
    io::Write,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{Arc, Mutex},
    time::{Duration, Instant},
};

const PREFS_LIMIT: usize = 2 * 1024 * 1024;
const PRODUCT: &str = include_str!("../../../../interface.json");
const EXPIRED: &str = "确认已失效，请重新检查版本";
const MAX_AGE: Duration = Duration::from_secs(600);

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "camelCase", deny_unknown_fields)]
pub(super) enum Request {
    Extensions { action: super::extensions::Action },
    Restore,
    Check,
    Confirm { token: String },
    Cancel,
    Install { token: String, prefs: BTreeMap<String, String> },
}

struct Review {
    tokens: Vec<String>,
    accepted: Option<String>,
    checked: Instant,
}

impl Review {
    fn new(catalog: &Value) -> Self {
        let tokens = ["stable", "preview"]
            .iter()
            .filter_map(|&name| catalog[name]["token"].as_str().map(String::from))
            .collect();
        Self { tokens, accepted: None, checked: Instant::now() }
    }

    fn accept(&mut self, token: String) -> Result<Value, String> {
        if self.checked.elapsed() > MAX_AGE || !self.tokens.contains(&token) {
            return Err(EXPIRED.into());
        }
        self.accepted = Some(token);
        Ok(Value::Null)
    }

    fn consume(&mut self, token: &str) -> Result<(), String> {
        if self.accepted.take().as_deref() != Some(token) || self.checked.elapsed() > MAX_AGE {
            return Err(EXPIRED.into());
        }
        Ok(())
    }
}

static SESSION: Mutex<Option<Review>> = Mutex::new(None);

fn trusted_root() -> Result<PathBuf, String> {
    let root = maapetit_storage::get_exe_directory()?;
    if !cfg!(all(target_os = "windows", target_arch = "x86_64"))
        || maapetit_storage::get_app_data_dir()? != root
        || std::env::current_exe().map_err(|e| e.to_string())? != root.join("MaaPetit.exe")
    {
        return Err("仅 Windows x64 个人便携版支持此功能".into());
    }
    Ok(root)
}

fn regular(path: &Path, dir: bool) -> Result<(), String> {
    let info = path.symlink_metadata().map_err(|e| e.to_string())?;
    #[cfg(windows)]
    let linked = std::os::windows::fs::MetadataExt::file_attributes(&info) & 0x400 != 0;
    #[cfg(not(windows))]
    let linked = info.is_symlink();
    if linked || if dir { !info.is_dir() } else { !info.is_file() } {
        return Err("便携版路径含有链接或特殊文件".into());
    }
    Ok(())
}

fn restore(root: &Path) -> Result<Value, String> {
    let folder = root.join("config");
    let file = folder.join("personal-update-transfer.json");
    if !file.try_exists().map_err(|e| e.to_string())? {
        return Ok(Value::Null);
    }
    regular(&folder, true)?;
    regular(&file, false)?;
    if file.metadata().map_err(|e| e.to_string())?.len() > PREFS_LIMIT as u64 {
        return Err("迁移设置过大".into());
    }
    let bytes = fs::read(file).map_err(|e| e.to_string())?;
    serde_json::from_slice(&bytes).map_err(|e| e.to_string())
}

pub(super) fn helper(root: &Path, mut request: Value) -> Result<Value, String> {
    let python = root.join("python");
    let exe = python.join("python.exe");
    regular(root, true)?;
    regular(&python, true)?;
    regular(&exe, false)?;
    let mut folder = python;
    for part in ["Lib", "site-packages", "maapetit"] {
        folder.push(part);
        regular(&folder, true)?;
    }
    // Do not run a locally replaced helper or one copied from another release.
    for (file, expected) in [
        ("personal_extensions.py", include_str!("../../../../src/maapetit/personal_extensions.py")),
        ("personal_update.py", include_str!("../../../../src/maapetit/personal_update.py")),
        ("update_package.py", include_str!("../../../../src/maapetit/update_package.py")),
        ("update_data.py", include_str!("../../../../src/maapetit/update_data.py")),
    ] {
        let path = folder.join(file);
        regular(&path, false)?;
        let actual = fs::read_to_string(path).map_err(|e| e.to_string())?;
        if actual.replace("\r\n", "\n") != expected.replace("\r\n", "\n") {
            return Err("更新组件不匹配，请从个人版发布页重新下载".into());
        }
    }
    let pi: Value = serde_json::from_str(PRODUCT).map_err(|e| e.to_string())?;
    request["current"] = pi["version"].clone();
    let input = serde_json::to_vec(&request).map_err(|e| e.to_string())?;
    if input.len() > PREFS_LIMIT {
        return Err("界面设置过大，请手动下载".into());
    }
    let mut command = Command::new(exe);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }
    let mut child = command
        .current_dir(root)
        .args(["-I", "-B", "-S", "-X", "utf8", "-m", "maapetit.personal_update"])
        .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null())
        .spawn().map_err(|e| e.to_string())?;
    let sent = child.stdin.take().ok_or("无法连接更新组件")?.write_all(&input);
    let output = child.wait_with_output().map_err(|e| e.to_string())?;
    if sent.is_err() || !output.status.success() || output.stdout.len() > 512 * 1024 {
        return Err("更新组件异常，请手动下载或重新检查".into());
    }
    let mut response: Value = serde_json::from_slice(&output.stdout)
        .map_err(|_| "更新组件未返回有效结果".to_owned())?;
    if let Some(message) = response["error"].as_str() {
        return Err(message.to_string());
    }
    if !response["ok"].is_object() {
        return Err("更新组件未返回有效结果".into());
    }
    Ok(response["ok"].take())
}

pub(super) struct Maintenance<'a>(pub(super) &'a MaaState);
impl Drop for Maintenance<'_> {
    fn drop(&mut self) {
        if let Err(error) = maapetit_maa::end_storage_maintenance(self.0) {
            log::error!("Cannot leave local maintenance: {error}");
        }
    }
}

fn execute(root: &Path, state: &MaaState, request: Request) -> Result<Value, String> {
    if let Request::Extensions { action } = request {
        return super::extensions::execute(root, state, action);
    }
    let mut session = SESSION.try_lock().map_err(|_| "有更新操作尚未结束")?;
    match request {
        Request::Extensions { .. } => unreachable!(),
        Request::Restore => restore(root),
        Request::Cancel => {
            if let Some(review) = session.as_mut() {
                review.accepted = None;
            }
            Ok(Value::Null)
        }
        Request::Check => {
            *session = None;
            let catalog = helper(root, json!({"op": "check"}))?;
            *session = Some(Review::new(&catalog));
            Ok(catalog)
        }
        Request::Confirm { token } => session.as_mut().ok_or(EXPIRED)?.accept(token),
        Request::Install { token, prefs } => {
            session.as_mut().ok_or(EXPIRED)?.consume(&token)?;
            if !maapetit_maa::try_begin_storage_maintenance(state)? {
                return Err("请先停止钓鱼、做菜、辅助和测试，等待任务完全结束".into());
            }
            let _guard = Maintenance(state);
            helper(root, json!({"op": "install", "token":token, "prefs":prefs}))
        }
    }
}

#[tauri::command]
pub(super) async fn personal_release(
    window: tauri::WebviewWindow,
    state: tauri::State<'_, Arc<MaaState>>,
    request: Request,
) -> Result<Value, String> {
    let url = window.url().map_err(|e| e.to_string())?;
    if window.label() != "main"
        || !matches!(url.scheme(), "http" | "https")
        || url.host_str() != Some("tauri.localhost")
        || url.port().is_some()
    {
        return Err("请在个人版桌面主窗口进行更新".into());
    }
    let root = trusted_root()?;
    let state = Arc::clone(state.inner());
    tauri::async_runtime::spawn_blocking(move || execute(&root, &state, request))
        .await.map_err(|e| e.to_string())?
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn release_review_is_version_bound_expiring_and_single_use() {
        let mut review = Review::new(&json!({"preview":{"token":"two"}}));
        assert!(review.consume("two").is_err());
        assert!(review.accept("other".into()).is_err());
        review.accept("two".into()).unwrap();
        assert!(review.consume("other").is_err());
        assert!(review.consume("two").is_err());
        review.accept("two".into()).unwrap();
        review.consume("two").unwrap();
        assert!(review.consume("two").is_err());
        review.accept("two".into()).unwrap();
        review.checked -= MAX_AGE + Duration::from_secs(1);
        assert!(review.consume("two").is_err());
        assert!(review.accept("two".into()).is_err());
    }
}
