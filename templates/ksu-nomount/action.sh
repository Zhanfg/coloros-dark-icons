#!/system/bin/sh
MODDIR=${0%/*}

find_nm() {
  for cand in \
    /data/adb/modules/nomount/bin/nm \
    /data/adb/ksu/bin/nm \
    /data/adb/ap/bin/nm; do
    if [ -x "$cand" ]; then
      echo "$cand"
      return 0
    fi
  done
  if command -v nm >/dev/null 2>&1; then
    command -v nm
    return 0
  fi
  return 1
}

NM_BIN=$(find_nm)
if [ -z "$NM_BIN" ]; then
  echo "! 未找到 NoMount CLI (nm)，请确认已安装 NoMount v2.4.1+"
  exit 1
fi

echo "NoMount CLI: $NM_BIN"
NM_VER=$("$NM_BIN" version 2>&1)
if [ $? -ne 0 ]; then
  echo "! NoMount 驱动未激活或不可用: $NM_VER"
  exit 1
fi
echo "NoMount 驱动版本: $NM_VER"

if [ -d "$MODDIR/data" ]; then
  echo "- 检查并补载 data/oplus/uxicons 规则..."
  if "$NM_BIN" module load "$MODDIR" --targets="data"; then
    echo "- data 规则已就绪"
  else
    rc=$?
    echo "! data 规则加载失败 (rc=$rc)"
  fi
fi

echo "- 统计当前模块生效规则..."
"$NM_BIN" rule list --mod="$MODDIR" 2>/dev/null | awk '
  NF == 0 { next }
  {
    total++
    if (index($0, "/my_product/") == 1) mp++
    else if (index($0, "/product/") == 1) prod++
    else if (index($0, "/data/") == 1) data++
    else other++
  }
  END {
    printf "  总计: %d 条\n", total + 0
    printf "  /my_product/: %d 条\n", mp + 0
    printf "  /product/: %d 条\n", prod + 0
    printf "  /data/: %d 条\n", data + 0
    if (other > 0) printf "  其它: %d 条\n", other + 0
  }
'
