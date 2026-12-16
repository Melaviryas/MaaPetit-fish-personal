# 个人钓鱼版 Pipeline 与模型

MaaFramework 加载 `resource/pipeline/` 作为默认资源。`common.json` 定义钓鱼、个人路线、标定与检测入口；`exploration.json` 定义独立的常驻辅助。`game_keys.json`、`movement_keys.json` 和 `runtime_options.json` 承载共用键位与设置；`start_game.json` 负责启动游戏。

- 桌面与 WebUI 在开始前校验运行入口。自动流只显示五个钓鱼方案。常驻辅助、抛竿标定和只读检测使用专用入口。
- 动作在 `src/maapetit/agent/main.py` 显式注册。JSON 引用实际注册的名称；任务 ID 见 [Interface 与任务配置](interface-schema.md)，完整参数以清单和流水线源文件为准。
- 游戏画面归一至短边 720 像素。居中面板与贴边元素使用统一的游戏视口映射，不直接按显示器物理坐标写死。通用模板识别使用 `maapetit.ui_template`，模板路径限于 `resource/image/`。
- `MaaPetit_Daily_Message` 是历史兼容节点名，只写本地运行提示，不启动其他任务或上传诊断。
- 「仅检测」只读取画面，不发游戏输入。「仅巡逻」会移动角色，但不抛竿、不写钓鱼统计。日志、截图与诊断包按同轮编号关联。

## 模型文件清单与校验规则

`resource/model/` 下共存放 7 个模型与字典文件（6 个 ONNX 模型均统一为 Opset >= 13 且经 `scripts/optimize_onnx_models.py` 转换为 FP16-B 权重存储，计算与 I/O 保持 FP32）：

| 路径 | 大小（字节） | 用途 | 加载与推理后端 |
| --- | --- | --- | --- |
| `resource/model/ocr/det.onnx` | `5,000,578` | PP-OCRv6 small 文本区域检测 | MaaFramework 内置 OCR 引擎 |
| `resource/model/ocr/rec.onnx` | `10,627,354` | PP-OCRv6 small 中英文本行识别 | MaaFramework 内置 OCR 引擎 |
| `resource/model/ocr/keys.txt` | `93,655` | PP-OCRv6 识别字符表 | MaaFramework 内置 OCR 引擎 |
| `resource/model/fish/fish_det.onnx` | `6,390,551` | 钓鱼水面鱼影定位与形态检测 | `agent/ort_ctypes.py` 直调 `onnxruntime_maa.dll`（缺失时回退 `cv2.dnn`） |
| `resource/model/coastal/coastal_seg.onnx` | `3,869,965` | 海岸巡逻水岸线、沙滩与障碍物语义分割 | `agent/coastal_ai.py` 通过 `ort_ctypes.py` 推理（缺失时回退 `cv2.dnn`） |
| `resource/model/coastal/reticle_cls.onnx` | `114,742` | 海岸抛竿水花/准星状态分类 | `agent/coastal_ai.py` 通过 `ort_ctypes.py` 推理（缺失时回退 `cv2.dnn`） |
| `resource/model/inland/inland_seg.onnx` | `3,829,480` | 内陆湖泊、鱼塘水面、白线与耕种土路四类语义分割 | `agent/inland_ai.py` 通过 `ort_ctypes.py` 推理（缺失时回退 `cv2.dnn`） |

### `build/resource-models.lock.json` 锁定机制

OCR 三件套（`det.onnx`、`rec.onnx`、`keys.txt`）来自 `MaaXYZ/MaaCommonAssets` 仓库的 `OCR/ppocr_v6/small`（固定修订号 `dabcd4681ac990dc4361de26416d986abd80e4aa`，上游为 PaddleOCR，采用 `MIT` 与 `Apache-2.0` 许可；两个 `.onnx` 文件经 `scripts/optimize_onnx_models.py` 转换为 FP16-B）。`build/resource-models.lock.json` 记录了这 3 个文件的精确字节数与 SHA-256：

- `resource/model/ocr/det.onnx`：`d5608df1f49e7bce2373266127c0171cfb55bcd97d2937ef46db17eeabf5c2f6`
- `resource/model/ocr/keys.txt`：`769e7fa79bb297b5f18d8dbd149e364a45bc61f2b3f574e5ea836f0b261c23a6`
- `resource/model/ocr/rec.onnx`：`3095a0b67a50723faaa977eda5694e1c560fa472d3f4972787dff6943986fdd9`

`python scripts/release.py check` 会逐一比对文件大小与 SHA-256，不匹配时直接中断构建。若升级或替换 OCR 模型，必须同步更新 `build/resource-models.lock.json` 中的 `source`、`size`、`sha256` 以及根目录 `THIRD_PARTY_NOTICES.md`。鱼影与海岸模型随源码仓库直接纳入打包校验（单文件须小于 GitHub 的 `100 MiB` 上限）。
