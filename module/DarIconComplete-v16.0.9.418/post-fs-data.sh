#!/system/bin/sh
# 请不要硬编码 /magisk/modname/... ; 请使用 $MODDIR/...
#MODDIR=${0%/*}
#MNT="/" #从根目录挂载（默认从/mnt/vendor/挂载）
# 这将使你的脚本更加兼容，即使Magisk在未来改变了它的挂载点
MODDIR=${0%/*}
mount --bind $MODDIR/my_product/media/theme/ /my_product/media/theme/
mount --bind $MODDIR/data/oplus/uxicons/com.miHoYo.hkrpg/ /data/oplus/uxicons/com.miHoYo.hkrpg/
mount --bind $MODDIR/data/oplus/uxicons/com.miHoYo.Yuanshen/ /data/oplus/uxicons/com.miHoYo.Yuanshen/
mount --bind $MODDIR/data/oplus/uxicons/com.tencent.tmgp.sgame/ /data/oplus/uxicons/com.tencent.tmgp.sgame/
mount --bind $MODDIR/data/oplus/uxicons/com.tencent.lolm/ /data/oplus/uxicons/com.tencent.lolm/
mount --bind $MODDIR/data/oplus/uxicons/com.oplus.games/ /data/oplus/uxicons/com.oplus.games/
mount --bind $MODDIR/data/oplus/uxicons/me.ele/ /data/oplus/uxicons/me.ele/
mount --bind $MODDIR/data/oplus/uxicons/com.coloros.alarmclock /data/oplus/uxicons/com.coloros.alarmclock
mount --bind $MODDIR/data/oplus/uxicons/com.oneplus.deskclock /data/oplus/uxicons/com.oneplus.deskclock
mount --bind $MODDIR/data/oplus/uxicons/com.gryphline.endfield.gp /data/oplus/uxicons/com.gryphline.endfield.gp
mount --bind $MODDIR/data/oplus/uxicons/com.hypergryph.endfield /data/oplus/uxicons/com.hypergryph.endfield
# 这个脚本将以 post-fs-data 模式执行(系统启动前执行)
# 更多信息请访问 Magisk 主题