# 开发与验证

后端入口为 `backend/app.py`，前端入口为 `frontend/src/main.tsx`。正式启动仍使用项目根目录的 `启动.cmd` 或 `start.ps1`。

## 自动回归

```powershell
New-Item -ItemType Directory -Path work -Force | Out-Null
.venv\Scripts\python.exe -m pytest -q --basetemp work\pytest-current
npm.cmd --prefix frontend run build
node scripts/check_text_geometry.cjs
```

每次测试应使用独立临时目录，不要把现有用户项目作为测试数据。`tests` 中的有效回归保留，覆盖导入、编辑保护、分层确认、字体、原生字距与两种导出格式。

## 安装与运行时工具

- `scripts/download_models.py`：由 `setup-models.ps1` 调用，下载并核验本地权重。
- `scripts/repair_runtime.ps1`：在同主次版本、64 位 Python 下修复已有虚拟环境的基础解释器路径，失败会恢复原配置。
- `scripts/render_font_probe.ps1`、`scripts/render_native_layout.ps1`、`scripts/render_word_probe.ps1`：后端实际调用的 Office 测量工具，不能作为旧测试脚本删除。
- `scripts/render_svg_layers.cjs`：复杂 PDF 绘制内容的 Chromium 渲染工具，实际转换路径会调用。

当前电脑的虚拟环境引用 `work/runtime-python`。清理 `work` 时必须保留该目录、当前服务日志及进程记录；不能整体删除 `work`。

## 原生渐变背景

`LayerElement.fill_gradient`、`fill_gradient_positions`与`fill_gradient_angle`驱动画布、PPT与Word。色点属于同一个原生形状，不生成碎片图层；背景推断和校正状态继续保留。PPT与Word使用同一颜色采样适配器，Word渐变用现代DrawingML，以支持真实色点编辑。相邻验证见`tests/test_shape_gradients.py`，实际证据见`deliverables/portrait-detail-20261105/原生渐变背景与保真实测.md`。243项完整回归通过；照片局部0.98仍未通过，不能据原生编辑能力宣布全目标完成。

## 可复用验证工具

- `scripts/make_samples.py` 生成自制 PDF、图片和标准答案；`scripts/verify_models.py` 对这些样例进行本地 OCR、分割与禁网检查。先生成样例再运行模型检查：

```powershell
.venv\Scripts\python.exe scripts\make_samples.py
.venv\Scripts\python.exe scripts\verify_models.py
```

- `scripts/check_text_geometry.cjs`：前端文字边框、换行与 Unicode 字距检查。
- `scripts/ui_test.cjs`：基于自制样例的网页端流程检查，使用项目本地 Playwright 与 Chrome；运行前启动本地服务。
- `scripts/verify_image_formats.py`：图片 HTTP 导入、转换及两种格式导出检查，参数包含 `--folder`、`--source`、`--truth`。
- `scripts/seed_manual_text_test.py`：创建自制小标签校正样例，仅直接执行时写入数据。
- `scripts/audit_editability_gate.py`：保留文字覆盖与完整标识判定函数，回归测试仍直接使用；其命令行入口保留历史特定案例的评估范围。
- `scripts/verify_word_effects_roundtrip.py`：比较实际 Word 保存重开后的可编辑文字特效，回归测试复用其规范化判定。
- `scripts/verify_word_output.ps1`、`scripts/verify_text_fonts.ps1`、`scripts/verify_text_movement.ps1`、`scripts/verify_geometry_editing.ps1`：对指定导出目录执行实际 Office 编辑、移动和重开检查。
- `scripts/verify_ppt_text_alpha.ps1`、`scripts/verify_word_text_alpha.ps1`：实际 Office 文字透明度检查。

这些工具会在指定目录保留结果。自制样例验证、文件包检查、真实材料的 Office 验证属于不同证据，不能相互替代。
