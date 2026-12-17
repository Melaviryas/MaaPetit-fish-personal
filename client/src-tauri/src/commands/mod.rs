//! Tauri 桌面壳命令模块
//!
//! 桌面专属模块（托盘、悬浮窗、系统重启）保留在 `mxu` 壳中；
//! 在此注册 IPC 命令。运行计划、配置提交和原生资源的生命周期由共享库管理。

mod core_bridge;
pub(crate) mod minimap;
mod minimap_logic;
mod personal;
mod extensions;
pub(crate) mod overlay;
pub(crate) mod system;
pub(crate) mod tray;
pub(crate) mod window_pin;

/// Run only the bundled fixed UI helper; not an arbitrary program or command.
#[tauri::command]
fn open_personal_window(kind: String, key: String) -> Result<(), String> {
    if !cfg!(windows)
        || !matches!(kind.as_str(), "stats" | "preview")
        || key.is_empty()
        || key.len() > 50
        || !key.bytes().all(|b| b.is_ascii_digit() || b == b'-')
    {
        return Err("无效窗口参数".into());
    }
    let base = maapetit_storage::get_exe_directory()?;
    let child = std::process::Command::new(base.join("python").join("pythonw.exe"))
        .current_dir(base)
        .args(["-m", "maapetit.agent.fish_window", &kind, &key])
        .spawn()
        .map_err(|e| e.to_string())?;
    std::thread::spawn(move || {
        let mut process = child;
        let _ = process.wait();
    });
    Ok(())
}

#[tauri::command]
fn set_fishing_pause(paused: bool) -> Result<(), String> {
    let path = maapetit_storage::get_exe_directory()?.join(".fish-paused");
    if paused {
        std::fs::write(path, b"pause").map_err(|e| e.to_string())
    } else {
        match std::fs::remove_file(path) {
            Ok(()) => Ok(()),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(()),
            Err(e) => Err(e.to_string()),
        }
    }
}

/// Keep the IPC surface in the desktop adapter. The application only installs it.
pub(super) fn handler() -> impl Fn(tauri::ipc::Invoke<tauri::Wry>) -> bool + Send + Sync + 'static {
    tauri::generate_handler![
        core_bridge::get_account_state,
        core_bridge::get_fishing_stats,
        core_bridge::clear_fishing_stats,
        core_bridge::reset_flick_calibration,
        core_bridge::delete_stats_account,
        set_fishing_pause,
        open_personal_window,
        personal::personal_release,
        overlay::fishing::window::sync_fishing_overlay,
        overlay::fishing::window::get_fishing_overlay_config,
        overlay::fishing::window::fishing_overlay_set_size,
        overlay::fishing::window::fishing_overlay_begin_drag,
        overlay::fishing::window::fishing_overlay_finish_drag,
        overlay::fishing::window::fishing_overlay_focus_game,
        overlay::debug::sync_debug_overlay,
        overlay::debug::set_debug_overlay_size,
        overlay::debug::debug_overlay_drag_start,
        overlay::debug::debug_overlay_drag_end,
        overlay::debug::get_debug_overlay_options,
        overlay::debug::get_debug_overlay_snapshot,
        overlay::debug::push_debug_overlay_ui_log,
        overlay::debug::clear_debug_overlay_logs,
        core_bridge::list_routes,
        core_bridge::save_user_route,
        core_bridge::delete_user_route,
        // Maa 核心命令
        core_bridge::maa_init,
        core_bridge::maa_set_resource_dir,
        core_bridge::maa_get_version,
        core_bridge::maa_check_version,
        core_bridge::maa_get_macos_permissions,
        core_bridge::maa_request_macos_permissions,
        core_bridge::maa_find_adb_devices,
        core_bridge::maa_find_win32_windows,
        core_bridge::maa_diagnose_win32_windows,
        core_bridge::maa_find_wlroots_sockets,
        core_bridge::maa_find_gamescope_instances,
        core_bridge::maa_create_instance,
        core_bridge::maa_destroy_instance,
        core_bridge::maa_release_controller,
        core_bridge::maa_acquire_window_hold,
        core_bridge::maa_release_window_hold,
        core_bridge::maa_connect_controller,
        core_bridge::maa_get_connection_status,
        core_bridge::maa_load_resource,
        core_bridge::maa_is_resource_loaded,
        core_bridge::maa_get_resource_hash,
        core_bridge::maa_destroy_resource,
        core_bridge::maa_run_task,
        core_bridge::maa_get_task_status,
        core_bridge::maa_stop_task,
        core_bridge::maa_override_pipeline,
        core_bridge::maa_is_running,
        core_bridge::maa_post_click,
        core_bridge::maa_post_screencap,
        core_bridge::maa_get_cached_image,
        core_bridge::maa_screenshot_subscribe,
        core_bridge::maa_screenshot_unsubscribe,
        core_bridge::set_hdr_capture_settings,
        // Agent 命令
        core_bridge::maa_start_tasks,
        core_bridge::maa_begin_manual,
        core_bridge::maa_prepare_saved,
        // 文件操作命令
        core_bridge::read_local_file,
        core_bridge::read_local_file_base64,
        core_bridge::preflight,
        core_bridge::get_exe_dir,
        core_bridge::get_data_dir,
        core_bridge::clear_log_files,
        core_bridge::cleanup_expired_logs,
        core_bridge::trim_log_budgets,
        core_bridge::get_storage_usage,
        core_bridge::cleanup_cache_artifacts,
        core_bridge::clear_unused_webview2_runtime,
        core_bridge::get_cwd,
        core_bridge::check_exe_path,
        core_bridge::export_logs,
        core_bridge::get_integrity_status,
        core_bridge::recheck_integrity,
        // 状态查询命令
        core_bridge::maa_get_instance_state,
        core_bridge::maa_get_all_states,
        core_bridge::log_to_stdout,
        core_bridge::push_log,
        core_bridge::get_all_logs,
        core_bridge::clear_instance_logs,
        core_bridge::get_personal_notice_settings,
        core_bridge::get_personal_local_notice,
        core_bridge::set_personal_notice_master,
        core_bridge::set_personal_notice_channel,
        // 外部通知命令
        core_bridge::send_external_notifications,
        core_bridge::send_external_notifications_v2,
        core_bridge::test_external_notification,
        core_bridge::test_external_notification_v2,
        core_bridge::qq_bind_start,
        core_bridge::qq_bind_poll,
        // 系统相关命令
        system::exit_after_invalid_install,
        system::set_mouse_hotkeys,
        system::is_elevated,
        system::is_workstation_locked,
        system::is_autostart,
        system::get_start_instance,
        system::has_quit_after_run_flag,
        system::restart_as_admin,
        system::maa_set_save_draw,
        system::run_action,
        system::run_pretask,
        system::is_process_running,
        system::get_process_path_from_hwnd,
        system::retry_load_maa_library,
        system::check_vcredist_missing,
        system::get_maa_library_failure,
        system::autostart_enable,
        system::autostart_disable,
        system::autostart_is_enabled,
        system::get_arch,
        system::get_os,
        system::get_system_info,
        system::pair_web,
        system::render_pairing_qr,
        system::web_sessions,
        system::revoke_session,
        system::get_web_server_port,
        system::get_web_server_info,
        system::get_webview2_dir,
        // 托盘相关命令
        tray::set_minimize_to_tray,
        tray::update_tray_icon,
        tray::update_tray_tooltip,
        tray::update_tray_menu,
        // 配置同步命令（WebUI 实时同步）
        core_bridge::import_background,
        core_bridge::read_background,
        core_bridge::config_backups,
        core_bridge::config_backup,
        core_bridge::config_export,
        core_bridge::config_import,
        core_bridge::run_history,
        overlay::fishing::window::begin_fishing_overlay_sync_session,
        window_pin::sync_window_pin,
        core_bridge::maa_capture_frame_size,
        core_bridge::wx_start,
        core_bridge::wx_poll,
        core_bridge::wx_confirm,
        core_bridge::wx_clear,
        core_bridge::wx_restore,
        core_bridge::wx_set_automatic,
        core_bridge::wx_unlink,
        minimap::open_minimap_window,
        minimap::close_minimap_window,
        minimap::set_minimap_edit_mode,
        minimap::set_minimap_window_mode,
        minimap::set_minimap_allow_capture,
        minimap::save_minimap_screenshot,
        minimap::get_minimap_edit_mode,
        minimap::get_minimap_visible,
        minimap::sync_minimap_settings,
        minimap::get_minimap_settings,
        minimap::set_minimap_auto_show,
        minimap::get_minimap_snapshot,
        minimap::list_cached_islands,
        minimap::get_minimap_island_objects,
        minimap::get_minimap_pano_data_url,
        minimap::get_minimap_overrides,
        core_bridge::read_config,
        core_bridge::save_config,
        core_bridge::reset_locked_config_secrets,
        core_bridge::take_config_recovery_notice,
    ]
}
