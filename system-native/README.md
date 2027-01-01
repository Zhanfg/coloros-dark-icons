# system-native

手机系统原版图标导出, 来源 `/my_product/media/theme/uxicons/hdpi` (只读拉取, 2027-01-01)。
94 个条目 = 86 个包目录 + 8 个 `icons-*` 样式包文件。

## 去重规则

- 原始文件 1700 个, 按内容 SHA-256 去重后只上传 1538 份唯一内容, 162 个重复文件不重复上传。
- 重复文件在 `manifest.tsv` 中标注 `duplicate` 并指向已上传的 `stored_path`, 按清单可完整还原原始目录。
- 默认图标只保留一份参考图 `default-icon.png`; 默认包名清单见 `default-packages.txt`
  (本批系统原版内无默认安卓头包, 精确哈希与感知哈希均无命中)。

## 文件

- `hdpi/` 去重后的图标文件 (首次出现路径)
- `manifest.tsv` 全部原始路径 -> 存储路径映射
- `default-packages.txt` 默认图标包名清单
- `default-icon.png` 默认图标参考图 (一份)
