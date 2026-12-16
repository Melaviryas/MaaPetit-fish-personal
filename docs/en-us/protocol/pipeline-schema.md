# Personal Fishing Pipeline & Models

The MaaFramework default resource reads `resource/pipeline/`. `common.json` exposes fishing, personal-route, calibration, and diagnostic entries. `exploration.json` contains the separate always-on assist entry and its options. `game_keys.json`, `movement_keys.json`, and `runtime_options.json` define shared inputs and settings; `start_game.json` defines the game start action.

- Desktop and WebUI check entries before task dispatch. Only the five supported fishing plans appear in AutoFlow. Background assist, aim calibration, and capture-only testing use separate entries.
- Action registration is explicit in `src/maapetit/agent/main.py`. JSON entries refer to the registered action names. Check [Interface and Task Configuration](interface-schema.md) for the task IDs, or read the pipeline and manifest for the complete options.
- Game frames are normalized to a 720-pixel short side. Use the game's viewport mapping for centered and edge-anchored UI; avoid applying offsets in raw monitor coordinates. The shared template recognizer is `maapetit.ui_template`; template paths stay under `resource/image/`.
- `MaaPetit_Daily_Message` is a compatibility name for local task status messages. It does not dispatch an extra task or send diagnostics off the device.
- Inspect tests read frames without sending game input. Route tests may move the character but do not cast or write catch statistics. Use the same run ID for logs, screenshots, and diagnostic exports.

## ONNX Model Manifest & Lock Verification

`resource/model/` contains seven files across four subdirectories (all six ONNX models use Opset >= 13 and FP16-B weight storage produced by `scripts/optimize_onnx_models.py`, keeping FP32 compute and I/O):

| Path | Size (Bytes) | Runtime Engine | Role |
| --- | --- | --- | --- |
| `resource/model/ocr/det.onnx` | `5,000,578` | MaaFramework ONNX Runtime | PP-OCRv6 small text box detection |
| `resource/model/ocr/rec.onnx` | `10,627,354` | MaaFramework ONNX Runtime | PP-OCRv6 small text line recognition |
| `resource/model/ocr/keys.txt` | `93,655` | MaaFramework ONNX Runtime | PP-OCRv6 character vocabulary |
| `resource/model/fish/fish_det.onnx` | `6,390,551` | `agent/ort_ctypes.py` (`cv2.dnn` fallback) | Fish shadow bounding-box and golden-rim detection |
| `resource/model/coastal/coastal_seg.onnx` | `3,869,965` | `agent/ort_ctypes.py` (`cv2.dnn` fallback) | Walkable shoreline vs water segmentation for coastal patrol |
| `resource/model/coastal/reticle_cls.onnx` | `114,742` | `agent/coastal_ai.py` (`ort_ctypes` / `cv2.dnn`) | Cast landing reticle classification |
| `resource/model/inland/inland_seg.onnx` | `3,829,480` | `agent/inland_ai.py` (`ort_ctypes` / `cv2.dnn`) | Four-class inland water, white-line route, and tilled-soil segmentation |

### `build/resource-models.lock.json`

The three PP-OCRv6 small files from `MaaXYZ/MaaCommonAssets` (`OCR/ppocr_v6/small`, revision `dabcd4681ac990dc4361de26416d986abd80e4aa`, MIT / Apache-2.0; both `.onnx` files converted to FP16-B via `scripts/optimize_onnx_models.py`) are pinned by exact byte size and SHA-256 in `build/resource-models.lock.json`:

- `resource/model/ocr/det.onnx`: `d5608df1f49e7bce2373266127c0171cfb55bcd97d2937ef46db17eeabf5c2f6`
- `resource/model/ocr/keys.txt`: `769e7fa79bb297b5f18d8dbd149e364a45bc61f2b3f574e5ea836f0b261c23a6`
- `resource/model/ocr/rec.onnx`: `3095a0b67a50723faaa977eda5694e1c560fa472d3f4972787dff6943986fdd9`

`python scripts/release.py check` verifies both `st_size` and `sha256` of every entry in `build/resource-models.lock.json` before allowing a build or CI pass. Updating any OCR asset requires updating `build/resource-models.lock.json` and license notices in `THIRD_PARTY_NOTICES.md` in the same commit.
