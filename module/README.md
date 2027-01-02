# module

暗色图标模块目录，包含上游原包存档与降级改造后的 KernelSU + NoMount v2.4.1 模块产物。

- `DarIconComplete-v16.0.9.418/`：上游原包解包存档（保持原样，不直接修改）。
  - 作者林北，支持 ColorOS 16、17；原包通过 `post-fs-data.sh` 执行 `mount --bind` 整目录替换。
  - 来源 zip SHA-256：`7dad753aaaef4057eb0f78b01fac12e1959988412be2c2ca52d641eb9c3d8627`
  - 规模：3,525 个文件 / 59.67 MB。
- `DarIconComplete-NoMount/`：由 `scripts/build_nomount_module.py` 基于 `config/system-native-icons.md` 与 `config/downgrade-policy.json` 自动生成的 **KernelSU + NoMount v2.4.1** 无挂载模块（version `16.0.9.418-nm1`）。
  - **规模**：1,836 个文件 / 44.49 MB（含 6 个模板/脚本文件、1 个侧边栏 Overlay APK、`my_product/` 下 357 个包 / 1,711 个文件 / 36.78 MB、`data/oplus/uxicons/` 下 7 个包 / 118 个文件 / 7.44 MB）。
  - **降级与清理策略**：
    - 完整移除系统原生暗色/art 清单命中的 81 个 `hdpi/` 包和 2 个 `data/` 包（`com.coloros.alarmclock`、`com.oplus.games`）；另 2 个原生包本就不在原包内。
    - `com.autonavi.minimap`（高德地图）因系统原生仅自带 `nsd` + `art_off`、无 `rec_night`，已移除 `art_off.png` 等非暗色文件，仅保留模块自带的 `rec_night.png`。
    - 其余非原生包保留其原有的 `recfg*`、`recbg*`、`monochrome*` 等附加风格文件。
    - 移除原包用于整目录 bind mount 的 12 个原厂公共文件（5 个主题根文件 + 7 个 `icons-*` 动态图标包）、10 个无暗色图空包、26 个 `.trashed-*` 回收站残留以及 1 个嵌套误放目录。
  - **NoMount v2.4.1 注入机制（零 `mount --bind`）**：
    - `my_product/` 与 `system/product/`（含 `PuiThemeSmartSideBarDarkIconOS16.apk`）属于 NoMount `NM_DEFAULT_TARGETS`，启动时由 NoMount 的 `metamount.sh` 自动按文件级合并注入，其余系统文件与动态图标直接透传原版。
    - `data/oplus/uxicons/` 不在 `NM_DEFAULT_TARGETS` 内，改由本模块 `post-mount.sh` 调用 `nm module load "$MODDIR" --targets="data"` 注入（兼顾标准启动与 KSU Late-load 模式）。
    - `customize.sh` 会动态读取目标目录并重标 `system/`、`my_product/`、`data/` 的 SELinux 上下文，避免 NoMount v2.4.1 `nm_init_inode_secctx()` 复制 `adb_data_file` 导致桌面读取被拒。
    - `action.sh` 提供 KSU Manager 一键检测驱动版本、补载 `data` 规则及分分区统计规则数的功能。
  - **重新生成与打包**：
    ```bash
    python3 scripts/build_nomount_module.py --zip dist/DarIconComplete-v16.0.9.418-NoMount.zip
    ```
    打包后的刷机包根目录即 `DarIconComplete-NoMount/` 的内容（不含外层目录），已保留 `post-mount.sh`、`action.sh` 和 `update-binary` 的 `0755` 可执行权限。
