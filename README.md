# coloros-dark-icons

ColorOS 暗色图标库与 **KernelSU + NoMount v2.4.1** 无挂载模块构建管线。

## 目录结构

- `.github/workflows/`
  - `release.yml`：自动化构建、校验、计算 SHA-256 并发布 GitHub Release 的工作流。
- `config/`
  - `system-native-icons.md`：系统原版自带暗色（84 包）与 art（7 包）图标基线清单。
  - `downgrade-policy.json`：降级与清理策略（支持部分保留配置，如高德地图仅保留 `rec_night.png`）。
  - `sync-index.json`：由构建脚本生成的同步索引（记录增删明细、文件数与体积统计）。
- `templates/ksu-nomount/`：KernelSU + NoMount v2.4.1 模块模板（`module.prop`、`customize.sh`、`post-mount.sh`、`action.sh`、`META-INF/`）。
- `scripts/`
  - `build_nomount_module.py`：纯 Python 标准库构建脚本，基于上游原包存档生成降级后的 NoMount 模块与可选刷机包。
- `module/`
  - `DarIconComplete-v16.0.9.418/`：上游原包解包存档（只读保留）。
  - `DarIconComplete-NoMount/`：构建输出的 KSU + NoMount v2.4.1 模块目录。
- `dist/`：刷机包输出目录（已在 `.gitignore` 中忽略）。

## 快速构建与打包

```bash
# 仅预览统计（不写入文件）
python3 scripts/build_nomount_module.py --dry-run

# 重新生成 module/DarIconComplete-NoMount/ 与 config/sync-index.json
python3 scripts/build_nomount_module.py

# 同时生成可刷入的 ZIP 包
python3 scripts/build_nomount_module.py --zip dist/DarIconComplete-v16.0.9.418-NoMount.zip
```

## 自动化发布

仓库配置了 [.github/workflows/release.yml](.github/workflows/release.yml)：

- **推送标签自动发布**：推送 `v*` 标签（例如 `git tag -a v16.0.9.418-nm1 -m "..." && git push origin v16.0.9.418-nm1`）即可自动构建、校验脚本与 ZIP 完整性、生成 `.sha256` 校验文件并发布对应 GitHub Release。
- **手动触发发布**：也可在 GitHub Actions 页面手动运行 `Build & Release NoMount Module`（`workflow_dispatch`），留空 `tag` 时会自动读取 `templates/ksu-nomount/module.prop` 的 `version` 并加上 `v` 前缀。
