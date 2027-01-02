# 系统自带图标覆盖（无需再覆盖）

检测：2027-01-01 23:29，只读，手机无暗色模块时查 `/my_product/media/theme/uxicons/hdpi` 原版目录。

## 暗色图标：84 包自带

系统原版共 94 条目，84 包带暗色（rec_night 74、nsd 62）。以下包系统已绘制，暗色模块无需再覆盖，刷入时应跳过（system 档不覆盖）：

- `andes.oplus.documentsreader`（rec_night/nsd）
- `com.android.contacts`（rec_night/nsd）
- `com.android.email`（rec_night/nsd）
- `com.android.fmradio`（nsd）
- `com.android.launcher`（rec_night）
- `com.android.mms`（rec_night/nsd）
- `com.android.settings`（rec_night/nsd）
- `com.android.stk`（rec_night/nsd）
- `com.autonavi.minimap`（nsd）
- `com.caf.fmradio`（nsd）
- `com.coloros.alarmclock`（rec_night/nsd）
- `com.coloros.backuprestore`（rec_night/nsd）
- `com.coloros.calculator`（rec_night/nsd）
- `com.coloros.calendar`（rec_night/nsd）
- `com.coloros.compass2`（rec_night/nsd）
- `com.coloros.digitalwellbeing`（rec_night）
- `com.coloros.familyguard`（rec_night/nsd）
- `com.coloros.filemanager`（rec_night/nsd）
- `com.coloros.findmyphone`（rec_night/nsd）
- `com.coloros.findphone.client2`（nsd）
- `com.coloros.gallery3d`（rec_night/nsd）
- `com.coloros.musiclink`（rec_night/nsd）
- `com.coloros.note`（rec_night/nsd）
- `com.coloros.ocrscanner`（rec_night/nsd）
- `com.coloros.onekeylockscreen`（rec_night/nsd）
- `com.coloros.phonemanager`（rec_night/nsd）
- `com.coloros.shortcuts`（rec_night/nsd）
- `com.coloros.soundrecorder`（rec_night/nsd）
- `com.coloros.translate`（rec_night）
- `com.coloros.video`（rec_night/nsd）
- `com.coloros.weather2`（rec_night/nsd）
- `com.eg.android.AlipayGphone`（rec_night/nsd）
- `com.finshell.finance`（rec_night）
- `com.finshell.wallet`（rec_night/nsd）
- `com.heytap.book`（rec_night/nsd）
- `com.heytap.browser`（rec_night/nsd）
- `com.heytap.cloud`（rec_night/nsd）
- `com.heytap.health`（rec_night/nsd）
- `com.heytap.mall`（rec_night）
- `com.heytap.market`（rec_night/nsd）
- `com.heytap.music`（rec_night/nsd）
- `com.heytap.mydevices`（rec_night）
- `com.heytap.quicksearchbox`（rec_night/nsd）
- `com.heytap.reader`（rec_night/nsd）
- `com.heytap.smarthome`（rec_night/nsd）
- `com.heytap.speechassist`（rec_night）
- `com.heytap.store`（rec_night）
- `com.heytap.themestore`（rec_night/nsd）
- `com.heytap.yoli`（rec_night/nsd）
- `com.jingdong.app.mall`（nsd）
- `com.nearme.gamecenter`（rec_night/nsd）
- `com.nearme.instant.platform`（rec_night/nsd）
- `com.oneplus.bbs`（rec_night）
- `com.oneplus.brickmode`（rec_night/nsd）
- `com.oneplus.member`（rec_night）
- `com.oplus.ai.magicstudio`（rec_night）
- `com.oplus.aimemory`（rec_night）
- `com.oplus.aipaper`（rec_night）
- `com.oplus.beaconlink`（rec_night）
- `com.oplus.calendar`（nsd）
- `com.oplus.camera`（rec_night/nsd）
- `com.oplus.consumerIRApp`（rec_night/nsd）
- `com.oplus.games`（rec_night）
- `com.oplus.member`（rec_night/nsd）
- `com.oplus.play`（rec_night/nsd）
- `com.oplus.safecenter`（rec_night）
- `com.oplus.studycenter`（rec_night）
- `com.oplus.themestore`（rec_night）
- `com.oplus.tips`（rec_night）
- `com.opluskgd.onetaplocking`（rec_night/nsd）
- `com.oppo.community`（rec_night/nsd）
- `com.oppo.store.saas`（rec_night）
- `com.oppo.store`（rec_night/nsd）
- `com.redteamobile.roaming`（rec_night/nsd）
- `com.sankuai.meituan`（nsd）
- `com.sina.weibo`（rec_night/nsd）
- `com.ss.android.article.news`（nsd）
- `com.taobao.idlefish`（nsd）
- `com.taobao.taobao`（rec_night/nsd）
- `com.teamtalk.im`（rec_night）
- `com.tencent.mm`（rec_night/nsd）
- `com.tick.service`（rec_night）
- `com.xunmeng.pinduoduo`（nsd）
- `tv.danmaku.bili`（rec_night/nsd）

第三方自带暗色的有：微信、支付宝、淘宝、闲鱼、京东、美团、拼多多、微博、哔哩哔哩、高德、今日头条；其余为 ColorOS/OPlus/OnePlus 系统应用。

## art 图标：7 包自带

带 `art_off.png` 的只有 7 个第三方常用应用，系统应用无 art 覆盖。art 只需避让这 7 个：

- `com.autonavi.minimap` 高德地图
- `com.eg.android.AlipayGphone` 支付宝
- `com.jingdong.app.mall` 京东
- `com.sina.weibo` 微博
- `com.ss.android.article.news` 今日头条
- `com.taobao.taobao` 淘宝
- `com.tencent.mm` 微信

## 系统应用商店

有暗色。`com.heytap.market`（应用商店）rec_night+nsd 双有；`com.oppo.store`、`com.heytap.store`、`com.heytap.mall`、`com.oppo.store.saas` 也都带 rec_night。无需覆盖。

