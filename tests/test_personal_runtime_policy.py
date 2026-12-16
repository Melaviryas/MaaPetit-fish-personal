"""Only supported fishing UI and local diagnostics ship with MaaPetit-fish-personal."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import personal_runtime_policy as policy

ROOT = Path(__file__).resolve().parents[1]


class RuntimePolicyTests(unittest.TestCase):
    def test_legacy_transport_sources_do_not_ship(self):
        import release
        policy.verify_runtime_sources(ROOT, list(release.source_files()))
        for rel in (
            "src/maapetit/agent/telemetry.py", "src/maapetit/agent/coastal_samples.py",
            "client/src/services/updateService.ts", "client/src/services/silentUpdater.ts",
            "client/src-tauri/crates/maapetit-update", "client/src-tauri/crates/maapetit-telemetry",
        ):
            self.assertFalse((ROOT / rel).exists(), rel)

    def test_packager_rejects_a_stale_frontend_or_native_executable(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            frontend = root / "app.js"
            frontend.write_text('invoke("plugin:process|restart")', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Retired personal runtime transport"):
                policy.verify_frontend_bundle(root)
            frontend.unlink()
            desktop = root / "MaaPetit.exe"
            desktop.write_bytes(b"MZ\0plugin:process|restart\0")
            with self.assertRaisesRegex(ValueError, r"MaaPetit.exe: plugin:process\|restart"):
                policy.verify_staged_runtime(root)
            desktop.unlink()
            (root / "maapetitd.exe").write_bytes(b"MZ\\0/api/updates/install\\0")
            with self.assertRaisesRegex(ValueError, "Retired personal runtime transport"):
                policy.verify_staged_runtime(root)

    def test_process_plugin_is_rejected_before_the_native_build(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            for rel, former_reference in (
                ("client/package.json", '{"dependencies":{"@tauri-apps/plugin-process":"^2"}}'),
                ("client/src-tauri/Cargo.toml", 'tauri-plugin-process = "2"'),
                ("client/src-tauri/src/lib.rs", '.plugin(tauri_plugin_process::init())'),
                ("client/src-tauri/capabilities/default.json", '{"permissions":["process:allow-exit"]}'),
            ):
                with self.subTest(source=rel):
                    path = root / rel
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(former_reference, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Retired personal runtime transport"):
                        policy.verify_runtime_sources(root, [path])

    def test_packager_accepts_local_diagnostics_and_manual_links(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "app.js").write_text(
                'openUrl("https://github.com/Melaviryas/MaaPetit-fish-personal/releases"); '
                'invoke("export_logs"); invoke("recheck_integrity")', encoding="utf-8")
            policy.verify_frontend_bundle(root)

    def test_localized_retired_feature_is_rejected_in_source_bundle_and_stage(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            src = root / "client/src/i18n/locales"
            staged = root / "stage/resource/i18n"
            bundle = root / "dist"
            src.mkdir(parents=True)
            staged.mkdir(parents=True)
            bundle.mkdir()
            for filename, label in (
                ("zh-CN.ts", "捕虫统计"), ("zh-TW.ts", "趕海統計"),
                ("en-US.ts", "bug catching report"), ("ja-JP.ts", "昆虫統計"),
                ("ko-KR.ts", "곤충 통계"), ("vi-VN.ts", "Thống kê côn trùng"),
            ):
                with self.subTest(locale=filename):
                    p = src / filename
                    p.write_text(f"export default {{label: '{label}'}}", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Retired non-fishing UI"):
                        policy.verify_runtime_sources(root, [p])
                    (bundle / "app.js").write_text(f"const x = '{label}'", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Retired non-fishing UI"):
                        policy.verify_frontend_bundle(bundle)
                    (staged / "locale.json").write_text(f'{{"label": "{label}"}}', encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Retired non-fishing UI"):
                        policy.verify_staged_runtime(root / "stage")

    def test_localized_fishing_estimate_and_same_scope_resident_stats_are_supported(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            locale = root / "resource/i18n/zh_cn.json"
            locale.parent.mkdir(parents=True)
            locale.write_text(
                '{"option.AssistHarvestStats.label":"常驻渔获统计",'
                '"report":"鱼种、焕彩、钓鱼时长与渔获直售估算",'
                '"dialogueGuard":"遇到购买选项就暂停"}', encoding="utf-8",
            )
            policy.verify_runtime_sources(root, [locale])
            policy.verify_staged_runtime(root)
