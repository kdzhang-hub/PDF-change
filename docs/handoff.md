# LayerDeck 项目交接报告

交接日期 **2026 年 12 月 5 日** · 源码基线 `f8f88c0`

## 1. 项目做什么

LayerDeck 是一个本地运行的文档转换和图层编辑工具。用户上传数字 PDF、扫描 PDF 或图片，系统将页面还原为文字、图片、背景和装饰等对象。用户在浏览器里检查和修正图层，然后导出可在 PowerPoint 或 Word 中继续编辑的文件。尤其适合从只有 PDF 或图片的资料中抢救可复用内容。

**当前进度**：导入、自动还原、手工图层校正和双格式导出已经接通，代表样本通过了实际 Office 编辑和保存重开。用于交付前仍需检查扫描文字、复杂背景和最终排版。当前是本地可用的验证版本，通用高保真转换和完整跨 Office 兼容性仍待验收。

![LayerDeck 分层校正界面，左侧为页面缩略图，中间为画布，右侧为文字属性](assets/handoff/editor.png)

*图 1　历史端到端测试截图，页面来自项目自制样例。图中启用了「移开检查」，用于检查文字或图形移开后原位是否有残留。当前版本同时支持 PPTX 和 DOCX 导出。*

## 2. 主要功能与实现路径

```mermaid
flowchart LR
    A[导入 PDF 或图片] --> B{页面内容}
    B -->|数字 PDF 可提取内容| C[提取原生文字和绘制对象]
    B -->|扫描 PDF 或图片| D[本地 OCR 与像素分层]
    C --> E[统一页面场景 PageScene]
    D --> E
    E --> F[检查残影与校正图层]
    F --> G[导出 PPTX]
    F --> H[导出 DOCX]
```

*图 2　主转换流程。混合页面可同时包含原生提取内容和需要从像素恢复的区域。*

- **导入与编辑**：支持 PDF、PNG、JPEG、WebP、TIFF、BMP。可选页还原，调整文字、字体、字号、颜色及对象位置，支持旋转、缩放、组合、隐藏、锁定、撤销和图片替换。PPTX 目前只作导出格式。
- **文字还原**：数字 PDF 优先提取原生文字。扫描页使用本地 OCR，并针对小标签、标点、易混字母、多色文字和字距做局部修正。导出阶段可使用本机 Office 渲染复核排版候选，保留已编辑或锁定的文字。
- **图片与背景**：清晰照片、完整图标和部分装饰可保留为独立层。符合条件的浅色渐变可生成能改色点、方向和透明度的原生形状。彩底照片可主动发起分离并预览，确认后才应用。复杂遮挡与低置信度区域会留待校正。
- **本地存储与云辅助**：SQLite 保存页面、版本和作业，图片素材落在本地数据目录。云辅助默认关闭，启用需要显式配置，受共享预算控制。最新记录中的真实材料处理均在本地完成。

## 3. 已做到什么程度

以下结果来自源码基线对应的项目验收记录。数据口径按输入、输出格式与检查方式保留。

- **扫描文字**：使用一张 PNG 和一份两页扫描 PDF。自动结果仍有 **14 处非空白字符差异**。独立校对副本覆盖 **139 行、3,986 个非空白字符、133 个可归属空格**，PPTX 和 DOCX 均逐框匹配原稿参考。两种格式各 139 个文字框在实际 Office 中通过改字、换宋体、改字号、保存和重开。校对副本与全自动输出是两条验收记录。
- **Word 版面**：三页中五处已知局部回退全部超过旧参考分数，139 行中 31 行改善至少 0.01，其余 108 行在该阈值内稳定。两次样本导出约 **43 秒和 46 秒**，可作同机耗时基线。PowerPoint 的上一轮排版记录为 81 行改善、58 行稳定，五处已知局部回退恢复。
- **复杂背景**：三张合成页面的 31 个预设对象中，**26 个通过，覆盖率 83.9%**。通过需要有独立层，并在移开后通过原位对照。两张渐变页合计 20 个全通过，纹理遮挡页通过 6 个。渐变改色、移动渐变与纹理层、保存重开在两种 Office 格式均有实测。历史彩底照片的局部三倍相似度约 0.966–0.969，仍低于该样本的 0.98 目标。
- **同输入对照**：两页合成 PDF 分别包含同内容的数字页和扫描页。LayerDeck 双格式的扫描页保留四行可提取文字和一张独立图片。Microsoft Word 16 的 PDF Reflow、历史 WPS 基础配置（扫描识别关闭）在该扫描页输出整页图片。WPS 开启 OCR、Adobe、Canva 和 Gamma 尚无这套输入的转换结果，现有结果只支持本次样例对照。
- **自动回归**：最新项目验收记录为 **276 项通过**，产品云调用为 **0**。本机 Office 的编辑、重开及视觉对照有单独的验收记录。

最新原始验收材料在项目本地的 `deliverables/four-scope-20261205/`。`text-reviewed/text-audit.json`、`word-final/render-audit.json`、`background-final/coverage.json` 和 `benchmark/comparison.json` 分别对应文字、排版、对象覆盖和同输入对照。该目录由 Git 忽略，接手实测时需单独取得可共享证据。仓库另有 [历次功能与验收记录](validation-history.md)。

## 4. 接下来优先优化什么

1. **P0 · 先恢复可重复验证环境。** 以真实路径克隆或打开项目，安装 Python 3.12、前端依赖和本地模型，恢复本机服务。用自制样例依次验证数字 PDF、扫描 PDF 和图片导入，再在真实 PowerPoint、Word 中改字、移动图层、保存重开。将输入版本、配置和结果绑定到提交。
2. **P1 · 处理剩余 OCR 差异。** 从三页样例的 14 处差异建立带坐标的回归清单，区分漏行、漏字、标点和易混字形。以未校对的自动结果跟踪字符差异并检查已正确字符是否退化。补小字号、混排、噪声和图内文字样本。
3. **P1 · 补齐复杂背景与照片保真。** 优先恢复纹理、透明叠加与被遮挡区域，逐项验证移动前后的残影、边缘和重叠关系。现有清单至少再通过 4 个对象才达到 95% 目标。对彩底照片继续用局部三倍对照跟踪软边、压缩和底色变化。
4. **P2 · 扩大 Office 排版和兼容验证。** 保留真实 Word 43–46 秒的样本对照，先测渲染开销再优化。补长正文、真实表格语义、字体替换、跨页和不同页面尺寸，记录 PowerPoint、Word 和 WPS 的具体版本及编辑重开结果。
5. **P2 · 补公平的市场对照。** 用可共享的合成样本测试 WPS OCR、Adobe、Canva、Gamma，记录版本、OCR 配置、可编辑对象、视觉差异及人工修订时间。新增分发渠道前同步确认 PyMuPDF 适用的许可方式。

## 5. 接手入口与本机运行

- **输入和任务**：[应用 API](../backend/app.py)、[输入规范化](../backend/imports.py)、[后台任务](../backend/jobs.py)、[页面提取](../backend/extract.py)。
- **场景和识别**：[页面模型](../backend/models.py)、[本地模型](../backend/local_models.py)、[浅底分层](../backend/flat_layout.py)、[彩底分离](../backend/backdrop_matte.py)、[场景存储](../backend/store.py)。
- **编辑与导出**：[前端入口](../frontend/src/main.tsx)、[导出服务](../backend/export_service.py)、[PowerPoint](../backend/export.py)、[Word](../backend/export_docx.py)、[Word 校准](../backend/word_calibration.py)。
- **复现与验证**：[README](../README.md)、[开发与验证](development.md)、[回归测试](../tests)。`data/` 存放本地项目，`models/` 存放模型，`work/` 可含基础 Python 运行时。迁移时备份项目数据和已有验收证据，清理时保留运行时。

准备能运行 `pip` 的 Python 3.12、Node.js 和本机 Microsoft Office。已有明确的 Python 路径时，用同一解释器给两个安装脚本传入 `-Python`。模型安装包含 PyTorch、OCR、SAM 及权重下载，权重由 `models.lock.json` 校验。

```powershell
Set-Location -LiteralPath (node -p "require('fs').realpathSync('.')")
powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File setup-models.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File start.ps1
```

启动入口为 `启动.cmd` 或 `start.ps1`。在浏览器访问 `http://127.0.0.1:8765`。首次冒烟测试可用 `scripts/make_samples.py` 生成自制样例，优先检查自动还原、修改文字、移动对象后的原位、双格式导出和 Office 保存重开。

### 交接时的环境核查

- 前端类型检查和生产构建已通过，使用桌面目录的真实路径运行。按桌面目录联接路径运行常规构建时，Vite 会报输出文件名为绝对路径。生产构建仍提示主包约 587 kB，大于 500 kB 的默认告警阈值。
- `node scripts/check_text_geometry.cjs` 已通过，覆盖文字增长、换行、源内容保留、图像保护、几何上限和 Unicode 字距。
- 交接时按 `requirements.txt` 在独立 Python 3.12 环境重跑 `python -m pytest -q`，结果为 **276 项通过、6 条依赖弃用警告**，耗时 23.66 秒。
- 交接检查时，项目 `.venv` 缺失，端口 `8765` 无服务监听。上述真机 Office 转换结果沿用项目验收记录。新机器应按安装步骤恢复运行环境并再做端到端验证。
