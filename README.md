# LayerDeck

在本机浏览器中将 PDF、图片分层处理，编辑文字、图片和图形，再导出 PPTX 或 DOCX。启动后访问 http://127.0.0.1:8765 。

当前复杂材料仍需人工校正，尚未通过全部可见文字和背景对象的完整还原验收。PPTX 是导出格式，目前不支持直接导入 PPTX。

## 启动与安装

本机环境已安装时，双击 `启动.cmd`。

新环境需要 Python 3.12、Node.js，以及用于本地字形测量的 Microsoft Office。Office 不可用时保留原布局并提示校正。

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File setup-models.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File start.ps1
```

`setup-models.ps1` 安装本地 OCR 与分割模型，下载量约 2.5 GB，权重按 `models.lock.json` 校验。当前电脑的 Python 基础运行时位于 `work/runtime-python`，此目录必须保留；`scripts/repair_runtime.ps1` 用于修复已有虚拟环境的解释器路径。

## 使用

1. 上传 PDF、PNG、JPEG、WebP、TIFF 或 BMP，选择页面后自动还原。
2. 在画布与图层列表检查结果，可改字、字体、字号、颜色，移动、缩放、旋转、组合、隐藏或锁定对象，并撤销修改。
3. 平整浅底页面中的清晰照片、整块图标、装饰条、菱形和底色可自动分层。边缘证据充分的浅色渐变可生成原生渐变形状，受支持的浅纹理保留为独立图片层，推断的遮挡区域会标记待核对。在图片属性里选“替换图片”，可按新图片的比例适配并撤销。不确定的图标和艺术字先保留完整素材，局部分层先预览，再确认完整对象。
4. 彩底照片可主动选择“分离彩底与完整前景”，在浅底和深底上检查后确认；可靠拟合的平滑背景还原为一个原生渐变形状，可改色点、位置、方向、透明度或换白底。不适合原生拟合的底层保留为独立图片。该功能默认不自动使用，照片局部外观仍需核对。
5. 选择导出 PPTX 或 Word DOCX。扫描文字可用本机 Office 的渲染结果与原图核对位置和局部字距，重新渲染确认改善后才采用。手工编辑和锁定的文字保持原样。混合尺寸的 PPT 页面继续等比适配，发生缩放的页面使用原有排版。连续正文和原始表格语义仍需核对。

图片内部未恢复的文字不计为可编辑成功。透明边缘、复杂遮挡、推断补全、字体替代及跨 Office 的细微差异仍需检查；WPS 兼容性尚未完整验收。

## 项目结构

- `backend`：本地 API、转换、字形校准、分层和两种格式的导出。
- `frontend/src`：React 编辑器；`frontend/dist` 为实际运行需要的构建结果。
- `scripts`：安装、运行时渲染与仍有用途的验证工具，见 [开发与验证](docs/development.md)。
- `tests`：自动回归测试。
- `prompts`：视觉审查契约与修复规则。
- `docs`：调研报告、开发说明、历史验收记录及本轮清理记录。
- `data`、`models`、`.venv`：本机项目数据、模型和依赖，不上传 Git。
- `samples`：自制测试样例；`deliverables`：保留的本地实测成果；`work`：运行时、日志及临时输出，均不上传 Git。

## 验证

```powershell
New-Item -ItemType Directory -Path work -Force | Out-Null
.venv\Scripts\python.exe -m pytest -q --basetemp work\pytest-current
npm.cmd --prefix frontend run build
node scripts/check_text_geometry.cjs
```

本地模型的禁网检查另见 [开发与验证](docs/development.md)。

## 云端辅助

默认关闭。只有在 `.env` 中配置密钥并主动启用后才可使用；不要提交真实密钥。云端任务共享 5 美元账本，未知价格、缺少密钥或余额不足时停止。云端分割同样需要完整对象确认。

## 文档

- [项目交接报告](docs/handoff.md)：功能范围、验收结果、接手步骤和后续优先级。
- [市场与技术调研](docs/research.md)：2026-10-26 的合并报告，保留原始时间和证据范围。
- [历次功能与验收记录](docs/validation-history.md)：清理前 README 的完整记录，包含字距、整词文字、彩底分层等各轮结果与限制。
- [本轮清理与重构记录](docs/cleanup-20261105.md)。

PyMuPDF 使用 AGPL 或商业许可，分发时需按实际采用方式处理许可。
