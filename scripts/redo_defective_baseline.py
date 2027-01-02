#!/usr/bin/env python3
"""Render official-faithful ColorOS 17 DARK SVGs and lossless baseline repairs into overrides/."""

from pathlib import Path
import shutil
import subprocess
import tempfile

from PIL import Image


SVG_TARGETS: list[tuple[str, list[str]]] = [
    ("bin.mt.plus.svg", ["bin.mt.plus", "bin.mt.plus.canary"]),
    ("com.tsng.hidemyapplist.svg", ["com.tsng.hidemyapplist", "org.frknkrc44.hma_oss"]),
    ("com.coloros.operationManual.svg", ["com.coloros.operationManual"]),
    ("com.anthropic.claude.svg", ["com.anthropic.claude"]),
    ("com.aliyun.tongyi.svg", ["com.aliyun.tongyi"]),
    ("com.twitter.android.svg", ["com.twitter.android"]),
    ("com.absinthe.libchecker.svg", ["com.absinthe.libchecker"]),
    ("com.termux.svg", ["com.termux"]),
    ("com.valvesoftware.android.steam.community.svg", ["com.valvesoftware.android.steam.community"]),
    ("com.bilibili.app.in.svg", ["com.bilibili.app.in"]),
    # v4 official flagship SVGs
    ("org.telegram.messenger.svg", ["org.telegram.messenger", "org.telegram.messenger.web"]),
    ("com.microsoft.emmx.svg", ["com.microsoft.emmx"]),
    ("com.whatsapp.svg", ["com.whatsapp"]),
    ("com.ebay.mobile.svg", ["com.ebay.mobile"]),
    ("ch.protonvpn.android.svg", ["ch.protonvpn.android"]),
    ("proton.android.pass.svg", ["proton.android.pass"]),
    ("ch.protonmail.android.svg", ["ch.protonmail.android"]),
    ("com.google.android.apps.docs.editors.sheets.svg", ["com.google.android.apps.docs.editors.sheets"]),
    ("com.google.android.apps.docs.editors.slides.svg", ["com.google.android.apps.docs.editors.slides"]),
    ("xyz.blueskyweb.app.svg", ["xyz.blueskyweb.app"]),
    ("anddea.youtube.svg", ["anddea.youtube"]),
    # v5 Batch 1 (18 SVGs extracted from official zip vector XMLs)
    ("com.microsoft.office.officehubrow.svg", ["com.microsoft.office.officehubrow", "com.microsoft.copilot"]),
    ("com.azure.authenticator.svg", ["com.azure.authenticator"]),
    ("com.wallet.crypto.trustapp.svg", ["com.wallet.crypto.trustapp"]),
    ("com.yandex.browser.svg", ["com.yandex.browser"]),
    ("com.apple.atve.androidtv.appletv.svg", ["com.apple.atve.androidtv.appletv"]),
    ("com.onepassword.android.svg", ["com.onepassword.android"]),
    ("com.vkontakte.android.svg", ["com.vkontakte.android"]),
    ("company.thebrowser.arc.svg", ["company.thebrowser.arc"]),
    ("org.thoughtcrime.securesms.svg", ["org.thoughtcrime.securesms"]),
    ("com.yahoo.mobile.client.android.mail.svg", ["com.yahoo.mobile.client.android.mail"]),
    ("com.suno.android.svg", ["com.suno.android"]),
    ("com.tencent.hunyuan.app.chat.svg", ["com.tencent.hunyuan.app.chat"]),
    ("cn.com.hsbc.hsbcchina.svg", ["cn.com.hsbc.hsbcchina"]),
    ("com.nothing.smartcenter.svg", ["com.nothing.smartcenter"]),
    ("com.orz12.PiliPalaX.svg", ["com.orz12.PiliPalaX"]),
    ("com.solflare.mobile.svg", ["com.solflare.mobile"]),
    ("rk.android.app.pixelsearch.svg", ["rk.android.app.pixelsearch"]),
    ("com.lst.bandtotp.svg", ["com.lst.bandtotp"]),
    # v5 Batch 2 (24 flagship global & Chinese SVGs)
    ("com.reddit.frontpage.svg", ["com.reddit.frontpage"]),
    ("com.paypal.android.p2pmobile.svg", ["com.paypal.android.p2pmobile"]),
    ("com.binance.dev.svg", ["com.binance.dev"]),
    ("com.coinbase.android.svg", ["com.coinbase.android"]),
    ("com.okinc.okex.gp.svg", ["com.okinc.okex.gp", "com.okx.wallet"]),
    ("com.microsoft.office.word.svg", ["com.microsoft.office.word"]),
    ("com.microsoft.office.excel.svg", ["com.microsoft.office.excel"]),
    ("com.microsoft.office.outlook.svg", ["com.microsoft.office.outlook"]),
    ("com.google.android.apps.dynamite.svg", ["com.google.android.apps.dynamite"]),
    ("com.google.android.apps.fitness.svg", ["com.google.android.apps.fitness"]),
    ("com.google.android.projection.gearhead.svg", ["com.google.android.projection.gearhead"]),
    ("com.mi.health.svg", ["com.mi.health"]),
    ("com.payoneer.android.svg", ["com.payoneer.android"]),
    ("com.icbc.svg", ["com.icbc"]),
    ("cmb.pb.svg", ["cmb.pb"]),
    ("com.tencent.wetype.svg", ["com.tencent.wetype"]),
    ("com.xiaomi.smarthome.svg", ["com.xiaomi.smarthome"]),
    ("com.netease.mail.svg", ["com.netease.mail"]),
    ("com.tencent.tim.svg", ["com.tencent.tim"]),
    ("com.lemon.lvoverseas.svg", ["com.lemon.lvoverseas"]),
    ("com.zhihu.android.svg", ["com.zhihu.android"]),
    ("com.baidu.netdisk.svg", ["com.baidu.netdisk"]),
    ("com.unionpay.svg", ["com.unionpay"]),
    ("com.weico.international.svg", ["com.weico.international"]),
]


def render_svg_direct_240(svg_path: Path, dst_path: Path) -> None:
    """Render SVG directly onto 240×240 via Cairo analytic AA (zero resample blur, preserves edge bleed)."""
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(
        ["rsvg-convert", "-w", "240", "-h", "240", "-f", "png", "-o", str(dst_path), str(svg_path)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0 or not dst_path.is_file():
        raise RuntimeError(f"rsvg-convert failed for {svg_path.name}: {res.stderr.strip()}")
    # Re-save with PNG optimize to ensure compact lossless RGBA PNG
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        tmp_out = Path(tf.name)
    try:
        im = Image.open(dst_path).convert("RGBA")
        if im.size != (240, 240):
            raise RuntimeError(f"Expected 240x240 for {svg_path.name}, got {im.size}")
        im.save(tmp_out, "PNG", optimize=True)
        shutil.move(str(tmp_out), str(dst_path))
    finally:
        if tmp_out.exists():
            tmp_out.unlink()


def fix_gms_241x240(src: Path, dst: Path) -> None:
    """Trim transparent margin, scale to 156px height ([42..198]), and optically center at (123, 120)."""
    im = Image.open(src).convert("RGBA")
    alpha = im.split()[3]
    bbox = alpha.point(lambda p: 255 if p > 16 else 0).getbbox()
    if bbox is None:
        out = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
    else:
        crop = im.crop(bbox)
        cw, ch = crop.size
        target_h = 156
        scale = target_h / float(ch)
        nw = max(1, int(round(cw * scale)))
        nh = target_h
        resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
        out = Image.new("RGBA", (240, 240), (0, 0, 0, 0))
        ox = int(round(123.0 - nw / 2.0))
        oy = int(round(120.0 - nh / 2.0))
        out.paste(resized, (ox, oy), resized)
    dst.parent.mkdir(parents=True, exist_ok=True)
    out.save(dst, "PNG", optimize=True)


def main() -> int:
    if not shutil.which("rsvg-convert"):
        raise RuntimeError("rsvg-convert not found. Install librsvg2-bin.")

    repo = Path(__file__).resolve().parent.parent
    src_hdpi = repo / "module/DarIconComplete-v16.0.9.418/my_product/media/theme/uxicons/hdpi"
    svg_dir = repo / "assets/svg"
    ov_dir = repo / "overrides"

    # Purge stale overrides so removed entries (e.g., dji.store, oneplus.camera, epicgames, mobileqq) cannot linger
    if ov_dir.exists():
        shutil.rmtree(ov_dir)
    ov_dir.mkdir(parents=True, exist_ok=True)

    done: list[str] = []

    for svg_name, pkgs in SVG_TARGETS:
        svg_path = svg_dir / svg_name
        if not svg_path.is_file():
            raise FileNotFoundError(f"Missing SVG: {svg_path}")
        for pkg in pkgs:
            render_svg_direct_240(svg_path, ov_dir / pkg / "rec_night.png")
            done.append(f"{pkg} (svg:{svg_name})")

    # Lossless 241x240 -> 240x240 fix for GMS
    gms_src = src_hdpi / "com.google.android.gms/rec_night.png"
    if gms_src.is_file():
        fix_gms_241x240(gms_src, ov_dir / "com.google.android.gms/rec_night.png")
        done.append("com.google.android.gms (lossless-crop 241x240->240x240)")

    # Lossless WebP -> PNG container fix for com.netease.x19 adaptive dark files
    for fname in ("rec_night_1x2.png", "rec_night_2x1.png", "rec_night_2x2.png"):
        sp = src_hdpi / "com.netease.x19" / fname
        if sp.is_file():
            im = Image.open(sp).convert("RGBA")
            dp = ov_dir / "com.netease.x19" / fname
            dp.parent.mkdir(parents=True, exist_ok=True)
            im.save(dp, "PNG", optimize=True)
            done.append(f"com.netease.x19/{fname} (lossless webp->png)")

    print(f"=== Rebuilt {len(done)} override item(s) in {ov_dir} ===")
    for item in done:
        print(" ", item)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
