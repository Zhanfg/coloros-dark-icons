#!/system/bin/sh

ui_print "****************************************"
ui_print "  C16/17 暗色图标补全 (KSU + NoMount)"
ui_print "****************************************"

if [ "$KSU" != "true" ] && [ "$APATCH" != "true" ]; then
  ui_print "! 警告：未检测到 KernelSU 或 APatch 环境"
  ui_print "! 本模块为 NoMount v2.4.1 纯 VFS 注入设计，传统 Magisk 不会自动处理 my_product/"
fi

NM_PROP="/data/adb/modules/nomount/module.prop"
if [ -f "$NM_PROP" ]; then
  NM_VER=$(sed -n 's/^version=//p' "$NM_PROP" | head -n 1 | tr -d '\r')
  ui_print "- 检测到已安装 NoMount: ${NM_VER:-未知版本}"
  NM_CLEAN=$(echo "$NM_VER" | sed 's/^[vV]//')
  NM_MAJOR=$(echo "$NM_CLEAN" | cut -d. -f1)
  NM_MINOR=$(echo "$NM_CLEAN" | cut -d. -f2)
  case "$NM_MAJOR:$NM_MINOR" in
    [0-9]*:[0-9]*)
      if [ "$NM_MAJOR" -lt 2 ] || { [ "$NM_MAJOR" -eq 2 ] && [ "$NM_MINOR" -lt 4 ]; }; then
        ui_print "! 警告：NoMount 版本低于 v2.4.0，建议升级至 v2.4.1+"
      fi
      ;;
  esac
else
  ui_print "! 警告：未检测到 NoMount 元模块 ($NM_PROP)"
  ui_print "! 请先安装并启用 NoMount v2.4.1+ 元模块后再重启"
fi

get_selinux_ctx() {
  local ref="$1" fallback="$2" ctx=""
  if [ -e "$ref" ]; then
    ctx=$(ls -Zd "$ref" 2>/dev/null | awk '{print $1}')
  fi
  case "$ctx" in
    u:object_r:*) echo "$ctx" ;;
    *) echo "$fallback" ;;
  esac
}

if [ -d "$MODPATH/system" ]; then
  OVERLAY_CTX=$(get_selinux_ctx "/product/overlay" "u:object_r:system_file:s0")
  ui_print "- 设置 system/ SELinux 上下文: $OVERLAY_CTX"
  set_perm_recursive "$MODPATH/system" 0 0 0755 0644 "$OVERLAY_CTX"
fi

if [ -d "$MODPATH/my_product" ]; then
  THEME_REF="/my_product/media/theme/uxicons/hdpi"
  [ -e "$THEME_REF" ] || THEME_REF="/my_product/media/theme"
  THEME_CTX=$(get_selinux_ctx "$THEME_REF" "u:object_r:system_file:s0")
  ui_print "- 设置 my_product/ SELinux 上下文: $THEME_CTX"
  set_perm_recursive "$MODPATH/my_product" 0 0 0755 0644 "$THEME_CTX"
fi

if [ -d "$MODPATH/data" ]; then
  DATA_CTX=$(get_selinux_ctx "/data/oplus/uxicons" "u:object_r:system_file:s0")
  ui_print "- 设置 data/ SELinux 上下文: $DATA_CTX"
  set_perm_recursive "$MODPATH/data" 0 0 0755 0644 "$DATA_CTX"
fi

[ -f "$MODPATH/post-mount.sh" ] && set_perm "$MODPATH/post-mount.sh" 0 0 0755
[ -f "$MODPATH/action.sh" ] && set_perm "$MODPATH/action.sh" 0 0 0755

ui_print "- 注入说明："
ui_print "  1. my_product/ 与 system/product/ 由 NoMount metamount.sh 自动按文件合并注入"
ui_print "  2. data/oplus/uxicons/ 由 post-mount.sh 调用 nm module load --targets=data 注入"
ui_print "  3. 已降级系统原生暗色/art 图标，采用纯 VFS 无挂载注入"
ui_print "- 安装完成，重启后生效"
