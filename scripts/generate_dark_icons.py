#!/usr/bin/env python3
"""Generate ColorOS 17 DARK transparent-background rec_night.png icons with strict quality gating."""

import argparse
from collections import deque
import colorsys
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
from PIL import Image

ANDROID_NS = "{http://schemas.android.com/apk/res/android}"

SYS_PREFIXES = (
    "android", "com.android.", "com.oplus.", "com.coloros.", "com.oppo.",
    "com.heytap.", "com.nearme.", "com.oneplus.", "net.oneplus.", "com.finshell.",
    "com.qualcomm.", "com.qti.", "vendor.qti.", "com.mediatek.", "com.google.android.ext.",
    "com.google.android.overlay.", "com.google.android.modulemetadata", "com.google.android.captiveportallogin",
    "com.google.android.networkstack", "com.google.android.permissioncontroller", "com.google.android.providers.",
    "com.google.android.configupdater", "com.google.android.cellbroadcast", "com.google.android.packageinstaller",
    "com.google.android.documentsui", "com.google.android.healthconnect", "com.google.android.adservices",
    "com.google.android.ondevicepersonalization", "com.google.android.federatedcompute", "com.google.android.rkpdapp",
    "com.google.android.safetycenter", "com.google.android.uwb", "com.google.android.wifi", "com.google.android.bluetooth",
    "com.google.android.tethering", "com.google.android.art", "com.google.android.tzdata",
    "com.google.mainline.", "com.quicinc.", "com.wapi.", "com.ses.", "com.fido.", "com.ifaa.", "com.rongcard.",
    "com.ted.", "com.daemon.", "com.caf.", "com.bsp.", "com.redteamobile.",
    # Additional non-launcher / system stub filters
    "com.aiunit.aon", "com.miui.core", "com.opos.ads", "com.google.android.webview",
    "com.hp.android.printservice", "com.microsoft.deviceintegrationservice", "com.unionpay.tsmservice",
    "com.application.zaona.weather", "com.mio.plugin.renderer.", "cn.ommiao.iconpacktemplate",
    "com.android.systemui",
)
SYS_EXACT = {"android", "oplus"}

CARD_BG = (0x22, 0x22, 0x22)
SOFT_WHITE_TOP = np.array([238.0, 242.0, 247.0], dtype=np.float32)  # #EEF2F7
SOFT_WHITE_BOT = np.array([217.0, 224.0, 233.0], dtype=np.float32)  # #D9E0E9
SOFT_WHITE_FLAT = np.array([236.0, 240.0, 245.0], dtype=np.float32) # #ECF0F5
DARK_TEXT_LIFT = np.array([226.0, 231.0, 238.0], dtype=np.float32)  # #E2E7EE


def is_sys_pkg(pkg: str) -> bool:
    return pkg in SYS_EXACT or any(pkg.startswith(p) for p in SYS_PREFIXES) or ".overlay" in pkg or ".rro" in pkg


def srgb_lin(val: float) -> float:
    c = val / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def srgb_lin_arr(arr: np.ndarray) -> np.ndarray:
    c = arr / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


CARD_LUM = 0.2126 * srgb_lin(CARD_BG[0]) + 0.7152 * srgb_lin(CARD_BG[1]) + 0.0722 * srgb_lin(CARD_BG[2])


def rel_luminance(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * srgb_lin(rgb[0]) + 0.7152 * srgb_lin(rgb[1]) + 0.0722 * srgb_lin(rgb[2])


def wcag_contrast(rgb1: tuple[float, float, float], rgb2: tuple[float, float, float] = CARD_BG) -> float:
    l1 = rel_luminance(rgb1)
    l2 = rel_luminance(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def parse_android_color(val: str | None) -> tuple[str | None, float]:
    """Return ('#RRGGBB', alpha_0_1) or (None, 0.0)."""
    if not val:
        return None, 0.0
    s = val.strip()
    if s.startswith("@"):
        return s, 1.0
    if not s.startswith("#"):
        return None, 1.0
    hx = s[1:]
    if hx == "0":
        return "#000000", 0.0
    if len(hx) == 3:
        hx = "".join(ch * 2 for ch in hx)
        return f"#{hx.upper()}", 1.0
    if len(hx) == 4:
        a = int(hx[0] * 2, 16) / 255.0
        rgb = "".join(ch * 2 for ch in hx[1:])
        return f"#{rgb.upper()}", a
    if len(hx) == 6:
        return f"#{hx.upper()}", 1.0
    if len(hx) == 8:
        a = int(hx[:2], 16) / 255.0
        return f"#{hx[2:].upper()}", a
    return None, 1.0


def hex_to_rgb(hx: str) -> tuple[float, float, float]:
    col, _ = parse_android_color(hx)
    if not col or not col.startswith("#") or len(col) != 7:
        return (236.0, 240.0, 245.0)
    return (float(int(col[1:3], 16)), float(int(col[3:5], 16)), float(int(col[5:7], 16)))


def rgb_to_hex(rgb: tuple[float, float, float] | np.ndarray) -> str:
    return f"#{int(np.clip(round(float(rgb[0])), 0, 255)):02X}{int(np.clip(round(float(rgb[1])), 0, 255)):02X}{int(np.clip(round(float(rgb[2])), 0, 255)):02X}"


def xml_attr(el: ET.Element, name: str, default: str | None = None) -> str | None:
    return el.attrib.get(f"{ANDROID_NS}{name}", el.attrib.get(name, default))


def num_attr(el: ET.Element, name: str, default: float = 0.0) -> float:
    raw = xml_attr(el, name)
    if raw is None:
        return default
    raw = raw.strip().replace("dip", "").replace("dp", "").replace("px", "")
    try:
        return float(raw)
    except ValueError:
        return default


def parse_brand_spec(entry: str | list[str] | None) -> tuple[np.ndarray, np.ndarray] | None:
    if not entry:
        return None
    if isinstance(entry, list) and len(entry) == 2:
        return np.array(hex_to_rgb(entry[0]), dtype=np.float32), np.array(hex_to_rgb(entry[1]), dtype=np.float32)
    if isinstance(entry, str):
        return make_coloros_gradient_stops(hex_to_rgb(entry))
    return None


def make_coloros_gradient_stops(rgb: tuple[float, float, float]) -> tuple[np.ndarray, np.ndarray]:
    """Derive warm ColorOS 17 gem-tone top->bottom vertical linear gradient stops."""
    r, g, b = np.clip(rgb[0] / 255.0, 0.0, 1.0), np.clip(rgb[1] / 255.0, 0.0, 1.0), np.clip(rgb[2] / 255.0, 0.0, 1.0)
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    if s < 0.15:
        return SOFT_WHITE_TOP.copy(), SOFT_WHITE_BOT.copy()
    h_deg = h * 360.0
    if 155.0 <= h_deg <= 205.0:
        # Restrained jewel emerald-teal (avoid fluorescent cyan glare)
        s_t = min(0.72, max(0.58, s))
        l_mid = min(0.52, max(0.46, l if 0.46 <= l <= 0.52 else 0.49))
    elif 100.0 <= h_deg < 155.0:
        # Restrained gem green
        s_t = min(0.76, max(0.62, s))
        l_mid = min(0.54, max(0.48, l if 0.48 <= l <= 0.54 else 0.51))
    elif 215.0 <= h_deg <= 275.0:
        # Deep blue / violet nudged brighter for readability on #383838 -> #151515
        s_t = min(0.88, max(0.72, s))
        l_mid = min(0.66, max(0.58, l if 0.58 <= l <= 0.66 else 0.62))
    else:
        s_t = min(0.86, max(0.70, s))
        l_mid = min(0.62, max(0.52, l if 0.52 <= l <= 0.62 else 0.57))
    l_top = min(0.72, l_mid + 0.055)
    l_bot = max(0.42, l_mid - 0.055)
    tr, tg, tb = colorsys.hls_to_rgb(h, l_top, s_t)
    br, bg_, bb = colorsys.hls_to_rgb(h, l_bot, s_t)
    top = np.array([tr * 255.0, tg * 255.0, tb * 255.0], dtype=np.float32)
    bot = np.array([br * 255.0, bg_ * 255.0, bb * 255.0], dtype=np.float32)
    return top, bot


def is_achromatic_white_stops(stops: tuple[np.ndarray, np.ndarray]) -> bool:
    for st in stops:
        h, l, s = colorsys.rgb_to_hls(st[0] / 255.0, st[1] / 255.0, st[2] / 255.0)
        if s >= 0.15 or l < 0.78:
            return False
    return True


def apply_vertical_gradient(arr: np.ndarray, top_rgb: np.ndarray, bot_rgb: np.ndarray) -> np.ndarray:
    """Apply smooth vertical linear gradient across non-transparent foreground bbox, preserving alpha."""
    out = arr.copy()
    alpha = out[:, :, 3]
    ys, _ = np.where(alpha > 16)
    if len(ys) == 0:
        return out
    y0, y1 = int(ys.min()), int(ys.max())
    span = max(1, y1 - y0)
    h, w, _ = out.shape
    t = np.clip((np.arange(h, dtype=np.float32) - y0) / float(span), 0.0, 1.0)[:, None, None]
    grad = top_rgb[None, None, :] * (1.0 - t) + bot_rgb[None, None, :] * t
    grad_full = np.broadcast_to(grad, (h, w, 3))
    mask = alpha > 0
    out[mask, :3] = np.clip(np.round(grad_full[mask]), 0, 255).astype(np.uint8)
    return out


def soften_and_lift_multicolor(arr: np.ndarray, bg_kind: str) -> np.ndarray:
    """Soften blinding whites to #ECF0F5, lift dark neutrals/strokes and dark vivid colors per ColorOS 17 DARK spec."""
    out = arr.astype(np.float32).copy()
    rgb = out[:, :, :3]
    alpha = out[:, :, 3]
    fg = alpha > 20
    if not np.any(fg):
        return arr

    # Vectorized RGB -> HSL computation
    rf = rgb[:, :, 0] / 255.0
    gf = rgb[:, :, 1] / 255.0
    bf = rgb[:, :, 2] / 255.0
    cmax = np.maximum(np.maximum(rf, gf), bf)
    cmin = np.minimum(np.minimum(rf, gf), bf)
    delta = cmax - cmin
    l_arr = (cmax + cmin) * 0.5
    denom = np.where(delta == 0, 1.0, 1.0 - np.abs(2.0 * l_arr - 1.0))
    s_arr = np.where(delta == 0, 0.0, np.clip(delta / np.maximum(denom, 1e-6), 0.0, 1.0))

    # 1) Soften large pure whites (L > 0.94, S < 0.12) to #ECF0F5 (avoid OLED glare)
    white_mask = fg & (l_arr > 0.94) & (s_arr < 0.12)
    if np.any(white_mask):
        out[white_mask, 0] = SOFT_WHITE_FLAT[0]
        out[white_mask, 1] = SOFT_WHITE_FLAT[1]
        out[white_mask, 2] = SOFT_WHITE_FLAT[2]

    # 2) Dark neutral strokes/text (L < 0.34, S < 0.22)
    dark_neutral = fg & (l_arr < 0.34) & (s_arr < 0.22)
    dark_neutral_frac = float(dark_neutral.sum()) / float(max(1, int(fg.sum())))
    colored_frac = float((fg & (s_arr >= 0.28)).sum()) / float(max(1, int(fg.sum())))
    if np.any(dark_neutral):
        if bg_kind == "white_light" and dark_neutral_frac < 0.35:
            # Secondary dark text/strokes on white-backed logos (e.g., HSBC #252525) -> soft silver-white
            out[dark_neutral, 0] = DARK_TEXT_LIFT[0]
            out[dark_neutral, 1] = DARK_TEXT_LIFT[1]
            out[dark_neutral, 2] = DARK_TEXT_LIFT[2]
        elif dark_neutral_frac >= 0.35:
            # Primary dark neutral shape (e.g., Nothing X / widgets) -> elevated slate L in [0.52, 0.60] preserving shading
            ln = l_arr[dark_neutral]
            target_l = 0.52 + (ln / 0.34) * 0.08
            base_slate = target_l * 255.0
            for ch in range(3):
                val = out[dark_neutral, ch] * 0.25 + base_slate * 0.75
                out[dark_neutral, ch] = np.clip(val, 0, 255)
        elif colored_frac < 0.90:
            # Small dark text/accents on non-white bg -> lift to readable slate-silver
            ln = l_arr[dark_neutral]
            target_l = 0.56 + (ln / 0.34) * 0.08
            out[dark_neutral, 0] = np.clip(target_l * 246.0, 0, 255)
            out[dark_neutral, 1] = np.clip(target_l * 250.0, 0, 255)
            out[dark_neutral, 2] = np.clip(target_l * 255.0, 0, 255)

    # 3) Dark vivid colors (L < 0.34, S >= 0.22) -> lift HSL lightness smoothly (tame cyan/teal neon)
    dark_vivid = fg & (l_arr < 0.34) & (s_arr >= 0.22)
    if np.any(dark_vivid):
        ys, xs = np.where(dark_vivid)
        for y, x in zip(ys, xs):
            r0, g0, b0 = float(out[y, x, 0]) / 255.0, float(out[y, x, 1]) / 255.0, float(out[y, x, 2]) / 255.0
            hh, ll, ss = colorsys.rgb_to_hls(r0, g0, b0)
            h_deg = hh * 360.0
            if 155.0 <= h_deg <= 205.0:
                new_l = 0.45 + (ll / 0.34) * 0.05
                new_s = min(0.62, max(0.48, ss))
            else:
                new_l = 0.52 + (ll / 0.34) * 0.06
                new_s = min(0.92, max(0.68, ss))
            nr, ng, nb = colorsys.hls_to_rgb(hh, new_l, new_s)
            out[y, x, 0] = nr * 255.0
            out[y, x, 1] = ng * 255.0
            out[y, x, 2] = nb * 255.0

    # 4) Tame fluorescent neon pixels (S > 0.82, L in [0.38, 0.68])
    neon_mask = fg & (s_arr > 0.82) & (l_arr >= 0.38) & (l_arr <= 0.68)
    if np.any(neon_mask):
        ys, xs = np.where(neon_mask)
        for y, x in zip(ys, xs):
            r0, g0, b0 = float(out[y, x, 0]) / 255.0, float(out[y, x, 1]) / 255.0, float(out[y, x, 2]) / 255.0
            hh, ll, ss = colorsys.rgb_to_hls(r0, g0, b0)
            h_deg = hh * 360.0
            if 155.0 <= h_deg <= 205.0:
                s_cap, l_cap = 0.72, 0.54
            elif 100.0 <= h_deg < 155.0:
                s_cap, l_cap = 0.76, 0.54
            else:
                s_cap, l_cap = 0.86, ll
            if ss > s_cap or ll > l_cap:
                nr, ng, nb = colorsys.hls_to_rgb(hh, min(ll, l_cap), min(ss, s_cap))
                out[y, x, 0] = nr * 255.0
                out[y, x, 1] = ng * 255.0
                out[y, x, 2] = nb * 255.0

    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def is_full_canvas_rect_path(pdata: str, vw: float, vh: float) -> bool:
    """Detect simple axis-aligned rectangle paths covering >=95% of viewport or scaled group (e.g., 108/432/512)."""
    s = re.sub(r"\s+", " ", pdata.strip())
    # Common Android Studio full-rect formats:
    #   M0,0h108v108h-108z  |  M0,0H512V512H0Z  |  M0,0L108,0L108,108L0,108Z  |  M0,0h432v432h-432z
    m1 = re.fullmatch(r"[mM]\s*0[,\s]+0\s*h\s*(\d+(?:\.\d+)?)\s*v\s*(\d+(?:\.\d+)?)\s*h\s*-(\d+(?:\.\d+)?)\s*(?:v\s*-?\d+(?:\.\d+)?)?\s*[zZ]?", s)
    if m1:
        rw, rh, rw2 = float(m1.group(1)), float(m1.group(2)), float(m1.group(3))
        if abs(rw - rw2) <= 2.0 and rw >= 40.0 and rh >= 40.0 and abs(rw - rh) <= max(rw, rh) * 0.08:
            return True
    m2 = re.fullmatch(r"[mM]\s*0[,\s]+0\s*H\s*(\d+(?:\.\d+)?)\s*V\s*(\d+(?:\.\d+)?)\s*H\s*0\s*(?:V\s*0\s*)?[zZ]?", s)
    if m2:
        rw, rh = float(m2.group(1)), float(m2.group(2))
        if rw >= 40.0 and rh >= 40.0 and abs(rw - rh) <= max(rw, rh) * 0.08:
            return True
    m3 = re.fullmatch(r"[mM]\s*0[,\s]+0\s*[lL]\s*(\d+(?:\.\d+)?)[,\s]+0\s*[lL]\s*(\d+(?:\.\d+)?)[,\s]+(\d+(?:\.\d+)?)\s*[lL]\s*0[,\s]+(\d+(?:\.\d+)?)\s*(?:[lL]\s*0[,\s]+0\s*)?[zZ]?", s)
    if m3:
        rw, rw2, rh, rh2 = float(m3.group(1)), float(m3.group(2)), float(m3.group(3)), float(m3.group(4))
        if abs(rw - rw2) <= 2.0 and abs(rh - rh2) <= 2.0 and rw >= 40.0 and rh >= 40.0 and abs(rw - rh) <= max(rw, rh) * 0.08:
            return True
    m4 = re.fullmatch(r"[mM]\s*0[,\s]+0\s*[lL]\s*0[,\s]+(\d+(?:\.\d+)?)\s*[lL]\s*(\d+(?:\.\d+)?)[,\s]+(\d+(?:\.\d+)?)\s*[lL]\s*(\d+(?:\.\d+)?)[,\s]+0\s*[zZ]?", s)
    if m4:
        rh, rw, rh2, rw2 = float(m4.group(1)), float(m4.group(2)), float(m4.group(3)), float(m4.group(4))
        if abs(rw - rw2) <= 2.0 and abs(rh - rh2) <= 2.0 and rw >= 40.0 and rh >= 40.0 and abs(rw - rh) <= max(rw, rh) * 0.08:
            return True
    return False


def android_vector_to_svg(
    xml_text: str,
    fallback_hex: str | None = None,
    strip_full_bg: bool = True,
) -> tuple[str | None, str, tuple[float, float, float] | None]:
    """Convert Android <vector> XML to SVG. Returns (svg_text_or_None, status, stripped_bg_rgb)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None, "invalid_xml", None

    tag = root.tag.split("}")[-1]
    if tag != "vector":
        return None, f"not_vector({tag})", None

    vw = num_attr(root, "viewportWidth", 108.0) or 108.0
    vh = num_attr(root, "viewportHeight", 108.0) or 108.0
    v_alpha = num_attr(root, "alpha", 1.0)

    # First check if stripping full-canvas @7F background paths leaves fewer unresolved @7F refs
    all_refs: set[str] = set()
    non_bg_refs: set[str] = set()
    non_bg_path_count = 0
    for el in root.iter():
        if el.tag.split("}")[-1] == "path":
            pdata = xml_attr(el, "pathData", "") or ""
            is_bg = strip_full_bg and is_full_canvas_rect_path(pdata, vw, vh)
            el_txt = ET.tostring(el, encoding="unicode")
            el_refs = set(re.findall(r"@[0-9A-Fa-f]{8}", el_txt))
            all_refs |= el_refs
            if not is_bg:
                non_bg_refs |= el_refs
                non_bg_path_count += 1
        elif el.tag.split("}")[-1] in ("item", "gradient"):
            el_txt = ET.tostring(el, encoding="unicode")
            non_bg_refs |= set(re.findall(r"@[0-9A-Fa-f]{8}", el_txt))

    # Deduplicate identical pathData overlays that only differ by @7F fill (e.g., Claude 3-layer starburst)
    dedup_seen_at_paths: set[str] = set()
    dedup_non_bg_refs: set[str] = set()
    for el in root.iter():
        if el.tag.split("}")[-1] != "path":
            continue
        pdata = xml_attr(el, "pathData", "") or ""
        if strip_full_bg and is_full_canvas_rect_path(pdata, vw, vh):
            continue
        raw_fc = (xml_attr(el, "fillColor") or "").strip()
        raw_sc = (xml_attr(el, "strokeColor") or "").strip()
        norm_d = re.sub(r"\s+", "", pdata)
        if raw_fc.startswith("@") and not raw_sc and len(list(el)) == 0:
            if norm_d in dedup_seen_at_paths:
                continue
            dedup_seen_at_paths.add(norm_d)
            dedup_non_bg_refs.add(raw_fc)
        else:
            dedup_non_bg_refs |= set(re.findall(r"@[0-9A-Fa-f]{8}", ET.tostring(el, encoding="unicode")))

    refs = sorted(dedup_non_bg_refs)
    ref_map: dict[str, str] = {}
    if len(refs) == 1:
        ref_map[refs[0]] = fallback_hex or "#ECF0F5"
    elif len(refs) > 1:
        return None, f"unresolved_multicolor({len(refs)})", None

    defs: list[str] = []
    grad_counter = 0
    clip_counter = 0
    stripped_bg_rgb: tuple[float, float, float] | None = None
    seen_at_path_data: set[str] = set()

    def resolve_col(raw: str | None) -> tuple[str | None, float]:
        if raw is None:
            return None, 0.0
        raw_s = raw.strip()
        if raw_s in ref_map:
            return parse_android_color(ref_map[raw_s])
        return parse_android_color(raw_s)

    def make_gradient(grad_el: ET.Element) -> str | None:
        nonlocal grad_counter
        gtype = (xml_attr(grad_el, "type", "linear") or "linear").lower()
        tile = (xml_attr(grad_el, "tileMode", "clamp") or "clamp").lower()
        spread = {"mirror": "reflect", "1": "reflect", "repeat": "repeat", "2": "repeat"}.get(tile, "pad")

        stops: list[str] = []
        for item in grad_el:
            if item.tag.split("}")[-1] != "item":
                continue
            col_s, col_a = resolve_col(xml_attr(item, "color"))
            if not col_s or col_s.startswith("@"):
                continue
            off = num_attr(item, "offset", 0.0)
            stops.append(f'<stop offset="{off:.4f}" stop-color="{col_s}" stop-opacity="{col_a:.4f}"/>')
        if not stops:
            sc, sa = resolve_col(xml_attr(grad_el, "startColor"))
            cc, ca = resolve_col(xml_attr(grad_el, "centerColor"))
            ec, ea = resolve_col(xml_attr(grad_el, "endColor"))
            if sc and not sc.startswith("@"):
                stops.append(f'<stop offset="0" stop-color="{sc}" stop-opacity="{sa:.4f}"/>')
            if cc and not cc.startswith("@"):
                stops.append(f'<stop offset="0.5" stop-color="{cc}" stop-opacity="{ca:.4f}"/>')
            if ec and not ec.startswith("@"):
                stops.append(f'<stop offset="1" stop-color="{ec}" stop-opacity="{ea:.4f}"/>')
        if not stops:
            return None

        grad_counter += 1
        gid = f"grad_{grad_counter}"
        if gtype in ("radial", "1"):
            cx = num_attr(grad_el, "centerX", vw / 2.0)
            cy = num_attr(grad_el, "centerY", vh / 2.0)
            gr = num_attr(grad_el, "gradientRadius", max(vw, vh) / 2.0)
            defs.append(
                f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" '
                f'cx="{cx}" cy="{cy}" r="{gr}" spreadMethod="{spread}">'
                + "".join(stops) + "</radialGradient>"
            )
        else:
            x1 = num_attr(grad_el, "startX", 0.0)
            y1 = num_attr(grad_el, "startY", 0.0)
            x2 = num_attr(grad_el, "endX", vw)
            y2 = num_attr(grad_el, "endY", vh)
            defs.append(
                f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" '
                f'x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" spreadMethod="{spread}">'
                + "".join(stops) + "</linearGradient>"
            )
        return f"url(#{gid})"

    def render_children(parent: ET.Element) -> str:
        nonlocal clip_counter, stripped_bg_rgb
        out: list[str] = []
        open_clips = 0

        for child in parent:
            ctag = child.tag.split("}")[-1]
            if ctag == "clip-path":
                pdata = xml_attr(child, "pathData", "")
                if pdata:
                    clip_counter += 1
                    cid = f"clip_{clip_counter}"
                    defs.append(f'<clipPath id="{cid}"><path d="{pdata}"/></clipPath>')
                    out.append(f'<g clip-path="url(#{cid})">')
                    open_clips += 1
            elif ctag == "group":
                tx = num_attr(child, "translateX", 0.0)
                ty = num_attr(child, "translateY", 0.0)
                px = num_attr(child, "pivotX", 0.0)
                py = num_attr(child, "pivotY", 0.0)
                sx = num_attr(child, "scaleX", 1.0)
                sy = num_attr(child, "scaleY", 1.0)
                rot = num_attr(child, "rotation", 0.0)
                tf_parts = []
                if tx or ty:
                    tf_parts.append(f"translate({tx},{ty})")
                if rot or sx != 1.0 or sy != 1.0:
                    if px or py:
                        tf_parts.append(f"translate({px},{py})")
                    if rot:
                        tf_parts.append(f"rotate({rot})")
                    if sx != 1.0 or sy != 1.0:
                        tf_parts.append(f"scale({sx},{sy})")
                    if px or py:
                        tf_parts.append(f"translate({-px},{-py})")
                tf_attr = f' transform="{" ".join(tf_parts)}"' if tf_parts else ""
                out.append(f"<g{tf_attr}>{render_children(child)}</g>")
            elif ctag == "path":
                pdata = xml_attr(child, "pathData", "")
                if not pdata:
                    continue
                raw_fc = xml_attr(child, "fillColor")
                raw_sc = xml_attr(child, "strokeColor")

                # Strip ANY full-canvas solid background rect at XML level when other paths exist
                if strip_full_bg and non_bg_path_count >= 1 and is_full_canvas_rect_path(pdata, vw, vh) and not raw_sc:
                    if raw_fc is not None:
                        fc_s, fa_s = parse_android_color(raw_fc)
                        if fc_s and fc_s.startswith("#") and fa_s > 0.5 and stripped_bg_rgb is None:
                            stripped_bg_rgb = hex_to_rgb(fc_s)
                    continue

                # Deduplicate repeated identical @7F overlay paths (keep first at full opacity)
                norm_d = re.sub(r"\s+", "", pdata)
                is_dup_at = False
                if raw_fc and raw_fc.strip().startswith("@") and not raw_sc and len(list(child)) == 0:
                    if norm_d in seen_at_path_data:
                        continue
                    seen_at_path_data.add(norm_d)
                    is_dup_at = True

                fill_val: str | None = None
                fill_op = 1.0 if is_dup_at else num_attr(child, "fillAlpha", 1.0)
                stroke_val: str | None = None
                stroke_op = num_attr(child, "strokeAlpha", 1.0)

                if raw_fc is not None:
                    fc, fa = resolve_col(raw_fc)
                    if fc and not fc.startswith("@"):
                        fill_val = fc
                        fill_op *= (1.0 if is_dup_at else fa)
                if raw_sc is not None:
                    sc, sa = resolve_col(raw_sc)
                    if sc and not sc.startswith("@"):
                        stroke_val = sc
                        stroke_op *= sa

                for sub in child:
                    if sub.tag.split("}")[-1] == "attr":
                        aname = sub.attrib.get("name", "")
                        for gsub in sub:
                            if gsub.tag.split("}")[-1] == "gradient":
                                gurl = make_gradient(gsub)
                                if gurl:
                                    if "fillColor" in aname:
                                        fill_val = gurl
                                    elif "strokeColor" in aname:
                                        stroke_val = gurl

                attrs = [f'd="{pdata}"']
                if fill_val:
                    attrs.append(f'fill="{fill_val}"')
                    if fill_op < 0.999:
                        attrs.append(f'fill-opacity="{fill_op:.4f}"')
                else:
                    attrs.append('fill="none"')

                if stroke_val:
                    attrs.append(f'stroke="{stroke_val}"')
                    sw = num_attr(child, "strokeWidth", 1.0)
                    attrs.append(f'stroke-width="{sw}"')
                    if stroke_op < 0.999:
                        attrs.append(f'stroke-opacity="{stroke_op:.4f}"')
                    lc = (xml_attr(child, "strokeLineCap") or "").lower()
                    lc_map = {"round": "round", "1": "round", "square": "square", "2": "square", "butt": "butt", "0": "butt"}
                    if lc in lc_map:
                        attrs.append(f'stroke-linecap="{lc_map[lc]}"')
                    lj = (xml_attr(child, "strokeLineJoin") or "").lower()
                    lj_map = {"round": "round", "1": "round", "bevel": "bevel", "2": "bevel", "miter": "miter", "0": "miter"}
                    if lj in lj_map:
                        attrs.append(f'stroke-linejoin="{lj_map[lj]}"')
                    ml = xml_attr(child, "strokeMiterLimit")
                    if ml:
                        attrs.append(f'stroke-miterlimit="{ml}"')

                ft = (xml_attr(child, "fillType") or "").lower()
                if ft in ("evenodd", "1"):
                    attrs.append('fill-rule="evenodd"')

                out.append(f"<path {' '.join(attrs)}/>")

        out.extend("</g>" for _ in range(open_clips))
        return "".join(out)

    body = render_children(root)
    defs_str = f"<defs>{''.join(defs)}</defs>" if defs else ""
    op_attr = f' opacity="{v_alpha:.4f}"' if v_alpha < 0.999 else ""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="480" height="480" viewBox="0 0 {vw} {vh}">'
        f"{defs_str}<g{op_attr}>{body}</g></svg>"
    )
    return svg, "ok", stripped_bg_rgb


def render_svg_to_pil(svg_text: str, size: int = 480) -> Image.Image:
    with tempfile.TemporaryDirectory() as td:
        svg_path = Path(td) / "icon.svg"
        png_path = Path(td) / "icon.png"
        svg_path.write_text(svg_text, encoding="utf-8")
        res = subprocess.run(
            ["rsvg-convert", "-w", str(size), "-h", str(size), "-f", "png", "-o", str(png_path), str(svg_path)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0 or not png_path.is_file():
            raise RuntimeError(f"rsvg-convert failed: {res.stderr.strip()}")
        im = Image.open(png_path).convert("RGBA")
        im.load()
        return im


def shape_metrics(arr: np.ndarray) -> dict:
    a = arr[:, :, 3]
    ys, xs = np.where(a > 16)
    if len(xs) == 0:
        return {"empty": True, "bw": 0, "bh": 0, "aspect": 1.0, "solidity": 0.0, "color_std": 0.0}
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    bw, bh = x1 - x0 + 1, y1 - y0 + 1
    bbox_a = a[y0:y1 + 1, x0:x1 + 1]
    solidity = float((bbox_a > 200).mean())
    fg_rgb = arr[a > 200][:, :3].astype(np.float32)
    color_std = float(fg_rgb.std(axis=0).mean()) if len(fg_rgb) > 0 else 0.0
    aspect = bw / float(max(1, bh))
    return {
        "empty": False,
        "bbox": (x0, y0, x1, y1),
        "bw": bw,
        "bh": bh,
        "aspect": aspect,
        "solidity": solidity,
        "color_std": color_std,
        "opaque_px": int((a > 200).sum()),
    }


def normalize_to_canvas(im: Image.Image, target: int = 240, fill_px: int | None = None) -> Image.Image:
    """Trim transparent margins (alpha>48 primary), scale smoothly per Global Rule B, optically center on target×target."""
    rgba = im.convert("RGBA")
    arr = np.asarray(rgba)
    a = arr[:, :, 3]
    ys, xs = np.where(a > 48)
    if len(xs) == 0:
        ys, xs = np.where(a > 16)
    if len(xs) == 0:
        return Image.new("RGBA", (target, target), (0, 0, 0, 0))
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    # Include soft antialias border (1px) inside crop so edges never clip
    x0 = max(0, x0 - 1)
    y0 = max(0, y0 - 1)
    x1 = min(arr.shape[1] - 1, x1 + 1)
    y1 = min(arr.shape[0] - 1, y1 + 1)
    crop = rgba.crop((x0, y0, x1 + 1, y1 + 1))
    cw, ch = crop.size
    bbox_a = a[y0:y1 + 1, x0:x1 + 1]
    solidity = float((bbox_a > 200).mean())
    aspect = cw / float(max(1, ch))
    if fill_px is None:
        # Global Rule B uniform visual mass: squares 142px [49..191]; circles 152px [44..196];
        # wide horizontal marks scale up gently (max 176px, nh<=122); tall marks up to 164px (nw<=122)
        if solidity >= 0.86 and 0.85 <= aspect <= 1.18:
            fill_px = 142
        elif 0.72 <= solidity < 0.86 and 0.88 <= aspect <= 1.14:
            fill_px = 152
        elif aspect >= 1.45:
            cand = min(176, int(round(152.0 * (min(aspect, 1.85) ** 0.35))))
            if cand / aspect > 122.0:
                cand = int(round(122.0 * aspect))
            fill_px = max(152, min(176, cand))
        elif aspect <= 0.72:
            cand = 164
            if cand * aspect > 122.0:
                cand = int(round(122.0 / aspect))
            fill_px = max(152, min(164, cand))
        elif solidity < 0.35:
            fill_px = 156
        else:
            fill_px = 152
    scale = fill_px / float(max(cw, ch))
    nw = max(1, int(round(cw * scale)))
    nh = max(1, int(round(ch * scale)))
    resized = crop.resize((nw, nh), Image.Resampling.LANCZOS)
    # Gentle optical centering using alpha-weighted centroid
    ra = np.asarray(resized)[:, :, 3].astype(np.float32)
    total = float(ra.sum())
    dx = 0
    dy = 0
    if total > 0:
        yy, xx = np.indices(ra.shape)
        cx_m = float((xx * ra).sum() / total)
        cy_m = float((yy * ra).sum() / total)
        dx = int(round(np.clip(-0.35 * (cx_m - nw / 2.0), -8.0, 8.0)))
        dy = int(round(np.clip(-0.35 * (cy_m - nh / 2.0), -8.0, 8.0)))
    ox = (target - nw) // 2 + dx
    oy = (target - nh) // 2 + dy
    # Clamp final paste coordinates so the cropped bbox stays inside [32..208]
    lo = 32
    hi = target - 32
    if nw <= hi - lo:
        ox = int(np.clip(ox, lo, hi - nw))
    else:
        ox = (target - nw) // 2
    if nh <= hi - lo:
        oy = int(np.clip(oy, lo, hi - nh))
    else:
        oy = (target - nh) // 2
    canvas = Image.new("RGBA", (target, target), (0, 0, 0, 0))
    canvas.paste(resized, (ox, oy), resized)
    return canvas


def extract_bg_from_xml(xml_text: str) -> tuple[float, float, float] | None:
    """Extract real background color from icon-background.xml, ignoring dummy white/black backing rects."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return None
    tag = root.tag.split("}")[-1]
    if tag == "shape":
        for child in root:
            if child.tag.split("}")[-1] == "solid":
                col, _ = parse_android_color(xml_attr(child, "color"))
                if col and col.startswith("#"):
                    return hex_to_rgb(col)

    # Collect explicit path colors ignoring dummy white/black full-canvas backing rects when colored paths exist
    vw = num_attr(root, "viewportWidth", 108.0) or 108.0
    vh = num_attr(root, "viewportHeight", 108.0) or 108.0
    colored_candidates: list[tuple[float, float, float]] = []
    neutral_candidates: list[tuple[float, float, float]] = []

    for el in root.iter():
        etag = el.tag.split("}")[-1]
        if etag == "path":
            pdata = xml_attr(el, "pathData", "") or ""
            is_rect = is_full_canvas_rect_path(pdata, vw, vh)
            col_s, col_a = parse_android_color(xml_attr(el, "fillColor"))
            if col_s and col_s.startswith("#") and col_a > 0.5:
                rgb = hex_to_rgb(col_s)
                chroma = (max(rgb) - min(rgb)) / 255.0
                lum = rel_luminance(rgb)
                if chroma >= 0.16:
                    colored_candidates.append(rgb)
                elif not is_rect or (lum > 0.03 and lum < 0.90):
                    neutral_candidates.append(rgb)
                else:
                    neutral_candidates.append(rgb)
        elif etag == "item":
            col_s, col_a = parse_android_color(xml_attr(el, "color"))
            if col_s and col_s.startswith("#") and col_a > 0.5:
                rgb = hex_to_rgb(col_s)
                if (max(rgb) - min(rgb)) / 255.0 >= 0.16:
                    colored_candidates.append(rgb)

    if colored_candidates:
        return colored_candidates[0]

    # Try rendering the XML without stripping full-canvas rect
    svg, st, _ = android_vector_to_svg(xml_text, strip_full_bg=False)
    if svg and st == "ok":
        try:
            im = render_svg_to_pil(svg, size=64)
            arr = np.asarray(im)
            valid = arr[arr[:, :, 3] > 200][:, :3]
            if len(valid) > 0:
                med = np.median(valid, axis=0)
                return (float(med[0]), float(med[1]), float(med[2]))
        except Exception:
            pass

    if neutral_candidates:
        return neutral_candidates[0]
    return None


def sample_border_bg(im: Image.Image) -> tuple[tuple[float, float, float] | None, float]:
    """Return (dominant_border_rgb, uniformity_fraction)."""
    arr = np.asarray(im.convert("RGBA"), dtype=np.float32)
    h, w, _ = arr.shape
    bw = max(2, min(6, min(h, w) // 24))
    mask = np.zeros((h, w), dtype=bool)
    mask[:bw, :] = True
    mask[-bw:, :] = True
    mask[:, :bw] = True
    mask[:, -bw:] = True
    opaque = mask & (arr[:, :, 3] > 200)
    pts = arr[opaque][:, :3]
    if len(pts) < 16:
        return None, 0.0
    q = (pts // 16).astype(np.int32)
    keys = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    vals, counts = np.unique(keys, return_counts=True)
    best_k = vals[int(np.argmax(counts))]
    dom = np.median(pts[keys == best_k], axis=0)
    dist = np.linalg.norm(pts - dom, axis=1)
    frac = float((dist <= 28.0).mean())
    return (float(dom[0]), float(dom[1]), float(dom[2])), frac


def flood_remove_bg_and_defringe(
    im: Image.Image,
    bg_rgb: tuple[float, float, float],
    low_t: float = 12.0,
    high_t: float = 30.0,
) -> tuple[Image.Image, float]:
    """Tight crisp border-seeded flood fill with color-unmixing only inside transition band."""
    rgba = im.convert("RGBA")
    if max(rgba.size) > 480:
        rgba = rgba.resize((480, 480), Image.Resampling.LANCZOS)
    arr = np.asarray(rgba, dtype=np.float32).copy()
    h, w, _ = arr.shape
    bg = np.array(bg_rgb, dtype=np.float32)
    dist = np.linalg.norm(arr[:, :, :3] - bg[None, None, :], axis=2)

    visited = np.zeros((h, w), dtype=bool)
    is_bg_region = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    def seed(y: int, x: int) -> None:
        if not visited[y, x] and (arr[y, x, 3] < 30 or dist[y, x] <= high_t):
            visited[y, x] = True
            q.append((y, x))

    for x in range(w):
        seed(0, x)
        seed(h - 1, x)
    for y in range(h):
        seed(y, 0)
        seed(y, w - 1)

    while q:
        y, x = q.popleft()
        is_bg_region[y, x] = True
        if arr[y, x, 3] < 30 or dist[y, x] <= low_t:
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx]:
                    if arr[ny, nx, 3] < 30 or dist[ny, nx] <= high_t:
                        visited[ny, nx] = True
                        q.append((ny, nx))

    orig_a = arr[:, :, 3] / 255.0
    new_a = orig_a.copy()
    new_rgb = arr[:, :, :3].copy()

    hard_bg = is_bg_region & (dist <= low_t)
    new_a[hard_bg] = 0.0

    trans = is_bg_region & (dist > low_t) & (dist <= high_t) & (orig_a > 0.05)
    if np.any(trans):
        t_alpha = np.clip((dist[trans] - low_t) / max(1.0, high_t - low_t), 0.0, 1.0)
        eff_a = np.maximum(t_alpha, 0.10)
        obs = new_rgb[trans]
        unmixed = (obs - (1.0 - t_alpha[:, None]) * bg[None, :]) / eff_a[:, None]
        new_rgb[trans] = np.clip(unmixed, 0.0, 255.0)
        new_a[trans] = orig_a[trans] * t_alpha

    out = np.dstack([np.clip(new_rgb, 0, 255), np.clip(new_a * 255.0, 0, 255)]).astype(np.uint8)
    fg_frac = float((out[:, :, 3] > 32).mean())
    return Image.fromarray(out, "RGBA"), fg_frac


def detect_inner_card(im: Image.Image) -> tuple[bool, tuple[float, float, float] | None, float, float]:
    """Detect baked uniform square/rounded-square inner card inside a transparent RGBA canvas."""
    arr = np.asarray(im.convert("RGBA"))
    m = shape_metrics(arr)
    if m["empty"]:
        return False, None, 0.0, 0.0
    x0, y0, x1, y1 = m["bbox"]
    bw, bh = m["bw"], m["bh"]
    if not (0.88 <= m["aspect"] <= 1.12) or m["solidity"] < 0.74:
        return False, None, m["solidity"], 0.0
    b_arr = arr[y0:y1 + 1, x0:x1 + 1]
    margin = max(2, min(bw, bh) // 5)
    if bw <= 2 * margin or bh <= 2 * margin:
        return False, None, m["solidity"], 0.0
    edges = np.concatenate([
        b_arr[min(2, bh - 1), margin:bw - margin],
        b_arr[max(0, bh - 3), margin:bw - margin],
        b_arr[margin:bh - margin, min(2, bw - 1)],
        b_arr[margin:bh - margin, max(0, bw - 3)],
    ], axis=0)
    op_frac = float((edges[:, 3] > 200).mean())
    if op_frac < 0.85:
        return False, None, m["solidity"], 0.0
    ergb = edges[edges[:, 3] > 200][:, :3].astype(np.float32)
    med = np.median(ergb, axis=0)
    uni = float((np.linalg.norm(ergb - med, axis=1) <= 26.0).mean())
    is_card = uni >= 0.78
    return is_card, (float(med[0]), float(med[1]), float(med[2])), m["solidity"], uni


def strip_inner_card(im: Image.Image) -> tuple[Image.Image, tuple[float, float, float] | None, bool]:
    """If im contains a baked square/rounded-square inner card, flood-strip its background tightly."""
    is_card, card_rgb, _, _ = detect_inner_card(im)
    if not is_card or card_rgb is None:
        return im, None, False
    rgba = im.convert("RGBA")
    arr = np.asarray(rgba)
    m = shape_metrics(arr)
    x0, y0, x1, y1 = m["bbox"]
    pad = 2
    cx0, cy0 = max(0, x0 - pad), max(0, y0 - pad)
    cx1, cy1 = min(arr.shape[1], x1 + 1 + pad), min(arr.shape[0], y1 + 1 + pad)
    cropped = rgba.crop((cx0, cy0, cx1, cy1))
    stripped, fg_f = flood_remove_bg_and_defringe(cropped, card_rgb, low_t=12.0, high_t=30.0)
    if 0.03 <= fg_f <= 0.88:
        return stripped, card_rgb, True
    return im, card_rgb, False


def apply_coloros_dark_style(
    fg_im: Image.Image,
    bg_rgb: tuple[float, float, float] | None,
    brand_stops: tuple[np.ndarray, np.ndarray] | None = None,
) -> tuple[Image.Image, str]:
    """Apply ColorOS 17 DARK styling (vertical brand gradients, OLED soft white, dark-stroke lifting)."""
    arr = np.asarray(fg_im.convert("RGBA"), dtype=np.uint8)
    m = shape_metrics(arr)
    if m["empty"]:
        return fg_im, "empty_fg"

    alpha = arr[:, :, 3]
    fg = alpha >= 100
    if int(fg.sum()) < 20:
        return fg_im, "empty_fg"

    rgb = arr[:, :, :3].astype(np.float32)[fg]
    mx = rgb.max(axis=1)
    mn = rgb.min(axis=1)
    chroma = (mx - mn) / 255.0
    lum = 0.2126 * srgb_lin_arr(rgb[:, 0]) + 0.7152 * srgb_lin_arr(rgb[:, 1]) + 0.0722 * srgb_lin_arr(rgb[:, 2])

    white_frac = float(((lum > 0.72) & (chroma < 0.14)).mean())
    black_frac = float(((lum < 0.08) & (chroma < 0.14)).mean())
    colored_frac = float((chroma >= 0.22).mean())

    # Strict monochrome guard: never flatten solid/blank squares or multicolor art
    is_solid_blank = m["solidity"] > 0.88 and m["color_std"] < 8.0 and (0.85 <= m["aspect"] <= 1.18)
    is_mono_white = (white_frac >= 0.85 and black_frac <= 0.05 and colored_frac <= 0.08)
    is_mono_black = (black_frac >= 0.85 and white_frac <= 0.05 and colored_frac <= 0.08)
    is_strict_mono = (is_mono_white or is_mono_black) and not is_solid_blank

    # Classify background
    if bg_rgb is None:
        bg_kind = "unknown"
        bg_chroma = 0.0
    else:
        bg_lum = rel_luminance(bg_rgb)
        bg_chroma = (max(bg_rgb) - min(bg_rgb)) / 255.0
        if bg_lum > 0.72 and bg_chroma < 0.14:
            bg_kind = "white_light"
        elif bg_lum < 0.08 and bg_chroma < 0.14:
            bg_kind = "dark_black"
        else:
            bg_kind = "brand_colored"

    # Also recognize white logos carrying anti-aliased fringe / same-hue shadow from a colored background
    is_white_with_bg_fringe = False
    if not is_strict_mono and not is_solid_blank and black_frac <= 0.05:
        if brand_stops is not None and white_frac >= 0.72 and colored_frac <= 0.16:
            is_white_with_bg_fringe = True
        elif bg_kind == "brand_colored" and bg_rgb is not None and white_frac >= 0.68 and colored_frac <= 0.28:
            col_px = rgb[chroma >= 0.22]
            if len(col_px) == 0:
                is_white_with_bg_fringe = True
            else:
                bg_h = colorsys.rgb_to_hls(bg_rgb[0] / 255.0, bg_rgb[1] / 255.0, bg_rgb[2] / 255.0)[0] * 360.0
                same_hue = 0
                for pr, pg, pb in col_px:
                    ph = colorsys.rgb_to_hls(float(pr) / 255.0, float(pg) / 255.0, float(pb) / 255.0)[0] * 360.0
                    dh = abs(ph - bg_h)
                    dh = min(dh, 360.0 - dh)
                    if dh <= 35.0:
                        same_hue += 1
                if same_hue / float(len(col_px)) >= 0.80:
                    is_white_with_bg_fringe = True

    # Explicit brand gradient override on strict monochrome or white-with-fringe icons
    if brand_stops is not None and (is_strict_mono or is_white_with_bg_fringe):
        return Image.fromarray(apply_vertical_gradient(arr, brand_stops[0], brand_stops[1]), "RGBA"), "rule_brand_grad"

    # Color Role Migration: colored brand background + monochrome white/black (or white+fringe) foreground
    if bg_kind == "brand_colored" and bg_rgb is not None and (is_strict_mono or is_white_with_bg_fringe):
        top, bot = make_coloros_gradient_stops(bg_rgb)
        rule = "ruleA_brand_grad" if (is_mono_white or is_white_with_bg_fringe) else "ruleE_dark_to_brand_grad"
        return Image.fromarray(apply_vertical_gradient(arr, top, bot), "RGBA"), rule

    # White/light or black/unknown background + monochrome foreground -> soft OLED white vertical gradient
    if is_strict_mono:
        rule = "ruleC_mono_to_soft_white" if is_mono_black else "ruleD_white_to_soft_white"
        return Image.fromarray(apply_vertical_gradient(arr, SOFT_WHITE_TOP, SOFT_WHITE_BOT), "RGBA"), rule

    # Multicolor / composite logo -> strip white glare, lift dark text/strokes & dark vivid colors
    res = soften_and_lift_multicolor(arr, bg_kind)
    return Image.fromarray(res, "RGBA"), f"multicolor_{bg_kind}"


def validate_dark_icon(
    im: Image.Image,
    rule_detail: str,
    src_is_bitmap: bool,
    src_fg_max_dim: int,
    has_brand_entry: bool,
    bg_had_unresolved_at7f: bool,
) -> list[str]:
    """Strict ColorOS 17 DARK post-generation quality gate. Any returned reason rejects into needs-manual-svg.json."""
    reasons: list[str] = []
    arr = np.asarray(im.convert("RGBA"))
    h, w, _ = arr.shape
    a = arr[:, :, 3]
    m = shape_metrics(arr)

    if m["empty"] or m["opaque_px"] < 120:
        reasons.append("empty")
        return reasons

    if m["solidity"] > 0.88 and m["color_std"] < 8.0 and (0.85 <= m["aspect"] <= 1.18):
        reasons.append(f"blank_box(sol={m['solidity']:.2f},std={m['color_std']:.1f})")

    is_card, card_rgb, sol, uni = detect_inner_card(im)
    if is_card:
        reasons.append(f"baked_inner_card(sol={sol:.2f},uni={uni:.2f},rgb={tuple(int(x) for x in card_rgb) if card_rgb else None})")

    corners = [int(a[0, 0]), int(a[0, w - 1]), int(a[h - 1, 0]), int(a[h - 1, w - 1])]
    if any(c >= 20 for c in corners):
        reasons.append(f"opaque_corners({corners})")

    fg_rgb = arr[a >= 40][:, :3].astype(np.float32)
    if len(fg_rgb) > 40:
        lin = srgb_lin_arr(fg_rgb)
        lum = 0.2126 * lin[:, 0] + 0.7152 * lin[:, 1] + 0.0722 * lin[:, 2]
        hi = np.maximum(lum, CARD_LUM)
        lo = np.minimum(lum, CARD_LUM)
        cr = (hi + 0.05) / (lo + 0.05)
        med_cr = float(np.median(cr))
        p85_cr = float(np.percentile(cr, 85))
        if med_cr < 2.2 or p85_cr < 3.2:
            reasons.append(f"low_contrast(med={med_cr:.2f},p85={p85_cr:.2f})")

    if bg_had_unresolved_at7f and not has_brand_entry and any(
        k in rule_detail for k in ("mono_vec(#EEF2F7)", "single_at7f(white)", "ruleD_white_to_soft_white")
    ):
        reasons.append("unknown_white_fallback")

    if src_is_bitmap and 0 < src_fg_max_dim < 116:
        reasons.append(f"low_res_upscale(fg={src_fg_max_dim}px)")

    return reasons


def read_zip_image(zf: zipfile.ZipFile, name: str) -> Image.Image:
    return Image.open(io.BytesIO(zf.read(name))).convert("RGBA")


def cropped_fg_max_dim(im: Image.Image) -> int:
    arr = np.asarray(im.convert("RGBA"))
    m = shape_metrics(arr)
    if m["empty"]:
        return 0
    return max(m["bw"], m["bh"])


def process_package(
    zf: zipfile.ZipFile,
    pkg: str,
    info: dict,
    pkg_files: set[str],
    brand_raw_map: dict,
) -> tuple[Image.Image | None, str, str, list[str], dict]:
    """Return (final_240_rgba_or_None, category, detail_status, reject_reasons, meta)."""
    kind = info["kind"]
    brand_entry = brand_raw_map.get(pkg)
    brand_stops = parse_brand_spec(brand_entry)
    has_brand = brand_stops is not None
    meta: dict = {
        "src_is_bitmap": False,
        "src_fg_max_dim": 0,
        "bg_unresolved_at7f": False,
    }

    def zexists(fname: str) -> bool:
        return f"{pkg}/{fname}" in pkg_files

    def zread_txt(fname: str) -> str:
        return zf.read(f"{pkg}/{fname}").decode("utf-8", errors="replace")

    def get_bg_color() -> tuple[float, float, float] | None:
        for fn in ("icon-background.txt", "round-icon-background.txt"):
            if zexists(fn):
                col, _ = parse_android_color(zread_txt(fn).strip())
                if col and col.startswith("#"):
                    return hex_to_rgb(col)
        for fn in ("icon-background.xml", "round-icon-background.xml"):
            if zexists(fn):
                txt = zread_txt(fn)
                if re.search(r"@[0-9A-Fa-f]{8}", txt):
                    meta["bg_unresolved_at7f"] = True
                c = extract_bg_from_xml(txt)
                if c is not None:
                    return c
        for fn in ("icon-background.png", "icon-background.webp", "icon-background.jpg",
                   "round-icon-background.png", "round-icon-background.webp"):
            if zexists(fn):
                bim = read_zip_image(zf, f"{pkg}/{fn}")
                arr = np.asarray(bim)
                valid = arr[arr[:, :, 3] > 200][:, :3]
                if len(valid) > 0:
                    med = np.median(valid, axis=0)
                    return (float(med[0]), float(med[1]), float(med[2]))
        return None

    def try_monochrome_layer(bg_rgb: tuple[float, float, float] | None) -> tuple[Image.Image, str, str] | None:
        # Ban low-fidelity Android themed-icon monochrome outlines unless explicitly allowlisted
        mono_allowlist: set[str] = set()
        if pkg not in mono_allowlist:
            return None
        mono_vec = next((fn for fn in ("icon-monochrome.xml", "round-icon-monochrome.xml") if zexists(fn)), None)
        mono_bmp = next((fn for fn in ("icon-monochrome.png", "icon-monochrome.webp", "round-icon-monochrome.png", "round-icon-monochrome.webp") if zexists(fn)), None)

        stops = brand_stops
        tag_hex = "#EEF2F7"
        if stops is not None:
            tag_hex = rgb_to_hex(stops[0])
        elif bg_rgb is not None and (max(bg_rgb) - min(bg_rgb)) / 255.0 >= 0.18:
            stops = make_coloros_gradient_stops(bg_rgb)
            tag_hex = rgb_to_hex(stops[0])
        else:
            stops = (SOFT_WHITE_TOP, SOFT_WHITE_BOT)

        if mono_vec and "<vector" in zread_txt(mono_vec):
            svg, st, _ = android_vector_to_svg(zread_txt(mono_vec), fallback_hex=tag_hex)
            if svg and st == "ok":
                try:
                    raw_im = render_svg_to_pil(svg, size=480)
                    if not shape_metrics(np.asarray(raw_im))["empty"]:
                        graded = Image.fromarray(apply_vertical_gradient(np.asarray(raw_im), stops[0], stops[1]), "RGBA")
                        return normalize_to_canvas(graded), "adaptive_vector", f"mono_vec({tag_hex})"
                except Exception:
                    pass
        if mono_bmp:
            raw_im = read_zip_image(zf, f"{pkg}/{mono_bmp}")
            if not shape_metrics(np.asarray(raw_im))["empty"]:
                meta["src_is_bitmap"] = True
                meta["src_fg_max_dim"] = cropped_fg_max_dim(raw_im)
                graded = Image.fromarray(apply_vertical_gradient(np.asarray(raw_im), stops[0], stops[1]), "RGBA")
                return normalize_to_canvas(graded), "adaptive_bitmap", f"mono_bmp({tag_hex})"
        return None

    # ---- Tier 1: Adaptive XML ----
    if kind == "adaptive-xml":
        bg_rgb = get_bg_color()
        bmp_fg = next(
            (fn for fn in (
                "icon-foreground.png", "icon-foreground.webp", "icon-foreground.jpg",
                "round-icon-foreground.png", "round-icon-foreground.webp",
            ) if zexists(fn)),
            None,
        )
        vec_fg = next(
            (fn for fn in ("icon-foreground.xml", "round-icon-foreground.xml") if zexists(fn)),
            None,
        )

        # 1a) Clean vector XML without @7F refs (or only @7F on stripped full-canvas bg)
        if vec_fg and "<vector" in zread_txt(vec_fg):
            vtxt = zread_txt(vec_fg)
            if not re.search(r"@[0-9A-Fa-f]{8}", vtxt):
                svg, st, stripped_bg = android_vector_to_svg(vtxt, strip_full_bg=True)
                if svg and st == "ok":
                    try:
                        raw_im = render_svg_to_pil(svg, size=480)
                        if not shape_metrics(np.asarray(raw_im))["empty"]:
                            eff_bg = stripped_bg if stripped_bg is not None else bg_rgb
                            # Check if foreground vector still drew an inner card
                            is_card, card_rgb, _, _ = detect_inner_card(raw_im)
                            suffix = ""
                            if is_card:
                                if has_brand:
                                    mc = try_monochrome_layer(card_rgb or eff_bg)
                                    if mc is not None:
                                        return mc[0], mc[1], mc[2] + "+mono_for_card", [], meta
                                raw_im, s_bg, ok_strip = strip_inner_card(raw_im)
                                if ok_strip:
                                    eff_bg = s_bg or eff_bg
                                    suffix = "+card_strip"
                            styled, rule = apply_coloros_dark_style(raw_im, eff_bg, brand_stops)
                            return normalize_to_canvas(styled), "adaptive_vector", rule + suffix, [], meta
                    except Exception:
                        pass

        # 1b) Bitmap foreground (no automatic monochrome outline substitution)
        if bmp_fg:
            raw_im = read_zip_image(zf, f"{pkg}/{bmp_fg}")
            arr_r = np.asarray(raw_im)
            if shape_metrics(arr_r)["empty"]:
                return None, "skipped", "empty_adaptive_fg", ["empty"], meta

            meta["src_is_bitmap"] = True
            meta["src_fg_max_dim"] = cropped_fg_max_dim(raw_im)
            eff_bg = bg_rgb
            h, w, _ = arr_r.shape
            c_opaque = all(arr_r[y, x, 3] > 200 for y, x in ((0, 0), (0, w - 1), (h - 1, 0), (h - 1, w - 1)))
            suffix = ""

            if c_opaque:
                dom, u_frac = sample_border_bg(raw_im)
                if dom is not None and u_frac >= 0.72:
                    stripped, fg_f = flood_remove_bg_and_defringe(raw_im, dom, low_t=12.0, high_t=30.0)
                    if 0.03 <= fg_f <= 0.88:
                        raw_im = stripped
                        eff_bg = dom
                        meta["src_fg_max_dim"] = cropped_fg_max_dim(raw_im)
                        suffix = "+deback"
                else:
                    # Prefer clean monochrome layer if known brand color exists
                    if has_brand:
                        mc = try_monochrome_layer(dom or eff_bg)
                        if mc is not None:
                            return mc[0], mc[1], mc[2] + "+mono_for_opaque", [], meta
                    return None, "skipped", "fullbleed_opaque_fg", ["opaque_corners_fullbleed"], meta

            # Inner-card detection on transparent adaptive bitmaps (e.g., Photoshop, Dola, MiniMax, Yahoo)
            is_card, card_rgb, _, _ = detect_inner_card(raw_im)
            if is_card:
                if has_brand:
                    mc = try_monochrome_layer(card_rgb or eff_bg)
                    if mc is not None:
                        return mc[0], mc[1], mc[2] + "+mono_for_card", [], meta
                stripped, s_bg, ok_strip = strip_inner_card(raw_im)
                if ok_strip:
                    raw_im = stripped
                    eff_bg = s_bg or eff_bg
                    meta["src_fg_max_dim"] = cropped_fg_max_dim(raw_im)
                    suffix += "+card_strip"

            styled, rule = apply_coloros_dark_style(raw_im, eff_bg, brand_stops)
            return normalize_to_canvas(styled), "adaptive_bitmap", rule + suffix, [], meta

        # 1c) Vector XML with single (or deduplicated single) @7F ref
        if vec_fg and "<vector" in zread_txt(vec_fg):
            is_white_fb = False
            if brand_stops is not None:
                fb_hex = rgb_to_hex(brand_stops[0])
                is_white_fb = is_achromatic_white_stops(brand_stops)
            elif bg_rgb is not None and (max(bg_rgb) - min(bg_rgb)) / 255.0 >= 0.18:
                top_c, _ = make_coloros_gradient_stops(bg_rgb)
                fb_hex = rgb_to_hex(top_c)
            else:
                fb_hex = "#EEF2F7"
                is_white_fb = True

            svg, st, stripped_bg = android_vector_to_svg(zread_txt(vec_fg), fallback_hex=fb_hex, strip_full_bg=True)
            if svg and st == "ok":
                try:
                    raw_im = render_svg_to_pil(svg, size=480)
                    if not shape_metrics(np.asarray(raw_im))["empty"]:
                        eff_bg = stripped_bg if stripped_bg is not None else bg_rgb
                        eff_stops = brand_stops
                        if eff_stops is None and eff_bg is not None and (max(eff_bg) - min(eff_bg)) / 255.0 >= 0.18:
                            eff_stops = make_coloros_gradient_stops(eff_bg)
                        styled, rule = apply_coloros_dark_style(raw_im, eff_bg, eff_stops)
                        fb_tag = "white" if is_white_fb else fb_hex
                        return normalize_to_canvas(styled), "adaptive_vector", f"single_at7f({fb_tag})+{rule}", [], meta
                except Exception:
                    pass

        # 1d) Monochrome fallback
        mc = try_monochrome_layer(bg_rgb)
        if mc is not None:
            return mc[0], mc[1], mc[2], [], meta

        return None, "skipped", "missing_or_unresolved_adaptive_fg", ["missing_or_unresolved_adaptive_fg"], meta

    # ---- Tier 1b: Standalone vector XML ----
    if kind in ("vector-xml", "xml") and zexists("icon.xml"):
        vtxt = zread_txt("icon.xml")
        if "<vector" in vtxt:
            fb_hex = rgb_to_hex(brand_stops[0]) if brand_stops is not None else "#EEF2F7"
            svg, st, stripped_bg = android_vector_to_svg(vtxt, fallback_hex=fb_hex, strip_full_bg=True)
            if svg and st == "ok":
                try:
                    raw_im = render_svg_to_pil(svg, size=480)
                    if not shape_metrics(np.asarray(raw_im))["empty"]:
                        eff_bg = stripped_bg
                        arr_r = np.asarray(raw_im)
                        c_opaque = all(arr_r[y, x, 3] > 200 for y, x in ((0, 0), (0, 479), (479, 0), (479, 479)))
                        if c_opaque:
                            dom, u_frac = sample_border_bg(raw_im)
                            if dom is not None and u_frac >= 0.72:
                                stripped, fg_f = flood_remove_bg_and_defringe(raw_im, dom, low_t=12.0, high_t=30.0)
                                if 0.03 <= fg_f <= 0.88:
                                    raw_im = stripped
                                    eff_bg = dom
                        styled, rule = apply_coloros_dark_style(raw_im, eff_bg, brand_stops)
                        return normalize_to_canvas(styled), "adaptive_vector", f"flat_vec+{rule}", [], meta
                except Exception:
                    pass
        return None, "skipped", "unsupported_non_vector_xml", ["unsupported_non_vector_xml"], meta

    # ---- Tier 2: Flat bitmap ----
    bmp_name = next((fn for fn in ("icon.png", "icon.webp", "icon.jpg", "round-icon.png", "round-icon.webp") if zexists(fn)), None)
    if bmp_name:
        raw_im = read_zip_image(zf, f"{pkg}/{bmp_name}")
        arr_r = np.asarray(raw_im)
        h, w, _ = arr_r.shape
        meta["src_is_bitmap"] = True
        meta["src_fg_max_dim"] = cropped_fg_max_dim(raw_im)

        corners_a = [int(arr_r[0, 0, 3]), int(arr_r[0, w - 1, 3]), int(arr_r[h - 1, 0, 3]), int(arr_r[h - 1, w - 1, 3])]
        if sum(a < 20 for a in corners_a) >= 3:
            # Rounded-square solid-backed flat icon? Check inner card & strip tightly
            is_card, card_rgb, _, _ = detect_inner_card(raw_im)
            if is_card and card_rgb is not None:
                stripped, s_bg, ok_strip = strip_inner_card(raw_im)
                if ok_strip:
                    meta["src_fg_max_dim"] = cropped_fg_max_dim(stripped)
                    styled, rule = apply_coloros_dark_style(stripped, s_bg or card_rgb, brand_stops)
                    return normalize_to_canvas(styled), "flat_bitmap", f"round_card_strip+{rule}", [], meta
            styled, rule = apply_coloros_dark_style(raw_im, None, brand_stops)
            return normalize_to_canvas(styled), "flat_bitmap", f"transparent+{rule}", [], meta

        dom, u_frac = sample_border_bg(raw_im)
        if dom is not None and u_frac >= 0.72:
            stripped, fg_f = flood_remove_bg_and_defringe(raw_im, dom, low_t=12.0, high_t=30.0)
            if 0.03 <= fg_f <= 0.88:
                meta["src_fg_max_dim"] = cropped_fg_max_dim(stripped)
                styled, rule = apply_coloros_dark_style(stripped, dom, brand_stops)
                return normalize_to_canvas(styled), "flat_bitmap", f"deback+{rule}", [], meta

        # Full-bleed illustration/game/photo -> do NOT dump into generated/, route to needs_manual_svg!
        return None, "skipped", "fullbleed_illustration", ["opaque_corners_fullbleed"], meta

    return None, "skipped", f"no_usable_asset({kind})", [f"no_usable_asset({kind})"], meta


def detect_native_dark_icon(
    zf: zipfile.ZipFile,
    all_names: set[str],
    pkg: str,
    kind: str,
    size: int = 120,
) -> tuple[bool, dict | None]:
    """Composite ONLY verified original assets (never fake grey bg) and test if icon is already dark-themed."""
    def zex(fn: str) -> bool:
        return f"{pkg}/{fn}" in all_names

    def ztxt(fn: str) -> str:
        return zf.read(f"{pkg}/{fn}").decode("utf-8", errors="replace")

    def zimg(fn: str) -> Image.Image:
        return Image.open(io.BytesIO(zf.read(f"{pkg}/{fn}"))).convert("RGBA")

    comp: Image.Image | None = None
    bg_is_verified_dark = False

    if kind == "adaptive-xml":
        bg: Image.Image | None = None
        for fn in ("icon-background.png", "icon-background.webp", "icon-background.jpg",
                   "round-icon-background.png", "round-icon-background.webp"):
            if zex(fn):
                bg = zimg(fn).resize((size, size), Image.Resampling.LANCZOS)
                break
        if bg is None:
            for fn in ("icon-background.txt", "round-icon-background.txt"):
                if zex(fn):
                    col, a = parse_android_color(ztxt(fn).strip())
                    if col and col.startswith("#") and a > 0.5:
                        r, g, b = hex_to_rgb(col)
                        bg = Image.new("RGBA", (size, size), (int(r), int(g), int(b), 255))
                        break
        if bg is None:
            for fn in ("icon-background.xml", "round-icon-background.xml"):
                if zex(fn):
                    xt = ztxt(fn)
                    if re.search(r"@[0-9A-Fa-f]{8}", xt):
                        c = extract_bg_from_xml(xt)
                        if c is not None:
                            bg = Image.new("RGBA", (size, size), (int(c[0]), int(c[1]), int(c[2]), 255))
                            break
                    else:
                        svg, st, _ = android_vector_to_svg(xt, strip_full_bg=False)
                        if svg and st == "ok":
                            try:
                                bg = render_svg_to_pil(svg, size=size)
                                break
                            except Exception:
                                pass
        if bg is None:
            for fn in ("icon.xml", "round-icon.xml"):
                if zex(fn):
                    try:
                        ir = ET.fromstring(ztxt(fn))
                        for ch in ir:
                            if ch.tag.split("}")[-1] == "background":
                                for sub in ch:
                                    if sub.tag.split("}")[-1] == "vector":
                                        vxml = ET.tostring(sub, encoding="unicode")
                                        if not re.search(r"@[0-9A-Fa-f]{8}", vxml):
                                            svg, st, _ = android_vector_to_svg(vxml, strip_full_bg=False)
                                            if svg and st == "ok":
                                                bg = render_svg_to_pil(svg, size=size)
                                                break
                                        c = extract_bg_from_xml(vxml)
                                        if c is not None:
                                            bg = Image.new("RGBA", (size, size), (int(c[0]), int(c[1]), int(c[2]), 255))
                                            break
                                if bg is not None:
                                    break
                    except Exception:
                        pass
                if bg is not None:
                    break
        if bg is None:
            return False, None

        bg_arr = np.asarray(bg)
        bg_op = bg_arr[bg_arr[:, :, 3] > 200][:, :3].astype(np.float32)
        if len(bg_op) > 20:
            bg_med = np.median(bg_op, axis=0)
            bg_y = 0.2126 * bg_med[0] + 0.7152 * bg_med[1] + 0.0722 * bg_med[2]
            bg_v = float(bg_med.max())
            bg_is_verified_dark = bool(bg_y < 48.0 and bg_v < 78.0)

        fg: Image.Image | None = None
        for fn in ("icon-foreground.png", "icon-foreground.webp", "icon-foreground.jpg",
                   "round-icon-foreground.png", "round-icon-foreground.webp"):
            if zex(fn):
                fg = zimg(fn).resize((size, size), Image.Resampling.LANCZOS)
                break
        if fg is None:
            for fn in ("icon-foreground.xml", "round-icon-foreground.xml"):
                if zex(fn):
                    xt = ztxt(fn)
                    if "<vector" in xt and not re.search(r"@[0-9A-Fa-f]{8}", xt):
                        svg, st, _ = android_vector_to_svg(xt, strip_full_bg=False)
                        if svg and st == "ok":
                            try:
                                fg = render_svg_to_pil(svg, size=size)
                                break
                            except Exception:
                                pass
        out = bg.copy()
        if fg is not None:
            out.alpha_composite(fg)
        pad = int(round(size * 18.0 / 108.0))
        comp = out.crop((pad, pad, size - pad, size - pad)).resize((size, size), Image.Resampling.LANCZOS)

    elif kind in ("vector-xml", "xml") and zex("icon.xml"):
        xt = ztxt("icon.xml")
        if "<vector" in xt and not re.search(r"@[0-9A-Fa-f]{8}", xt):
            svg, st, _ = android_vector_to_svg(xt, strip_full_bg=False)
            if svg and st == "ok":
                try:
                    comp = render_svg_to_pil(svg, size=size)
                except Exception:
                    return False, None
    else:
        for fn in ("icon.png", "icon.webp", "icon.jpg", "round-icon.png", "round-icon.webp"):
            if zex(fn):
                comp = zimg(fn).resize((size, size), Image.Resampling.LANCZOS)
                break

    if comp is None:
        return False, None

    arr = np.asarray(comp.convert("RGBA"))
    h, w, _ = arr.shape
    fg_mask = arr[:, :, 3] > 180
    if int(fg_mask.sum()) < 100:
        return False, None
    rgb = arr[fg_mask][:, :3].astype(np.float32)
    luma = 0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2]
    val = rgb.max(axis=1)
    dark_px = (luma < 68.0) & (val < 96.0)
    vdark_px = (luma < 45.0) & (val < 68.0)

    yy, xx = np.indices((h, w))
    r_norm = np.maximum(np.abs((xx - (w - 1) / 2.0) / ((w - 1) / 2.0)), np.abs((yy - (h - 1) / 2.0) / ((h - 1) / 2.0)))
    ring = fg_mask & (r_norm > 0.68)
    ring_dark = 0.0
    if int(ring.sum()) > 20:
        rr = arr[ring][:, :3].astype(np.float32)
        rl = 0.2126 * rr[:, 0] + 0.7152 * rr[:, 1] + 0.0722 * rr[:, 2]
        rv = rr.max(axis=1)
        ring_dark = float(((rl < 70.0) & (rv < 98.0)).mean())

    dark_frac = float(dark_px.mean())
    vdark_frac = float(vdark_px.mean())
    med_luma = float(np.median(luma))
    is_dark = (
        (dark_frac >= 0.48 and ring_dark >= 0.65)
        or (vdark_frac >= 0.42 and ring_dark >= 0.55)
        or (dark_frac >= 0.60)
        or (bg_is_verified_dark and dark_frac >= 0.30)
    )
    metrics = {
        "dark_frac": round(dark_frac, 3),
        "vdark_frac": round(vdark_frac, 3),
        "ring_dark": round(ring_dark, 3),
        "med_luma": round(med_luma, 1),
        "bg_verified_dark": bg_is_verified_dark,
    }
    return is_dark, metrics


def load_native_packages(md_path: Path) -> set[str]:
    text = md_path.read_text(encoding="utf-8")
    dark_match = re.search(r"##\s*暗色图标[^\n]*\n(.*?)(?=\n##\s|\Z)", text, re.S)
    art_match = re.search(r"##\s*art\s*图标[^\n]*\n(.*?)(?=\n##\s|\Z)", text, re.S)
    native: set[str] = set()
    if dark_match:
        native |= {m.group(1) for m in re.finditer(r"^- `([^`]+)`（([^）]+)）", dark_match.group(1), re.M)}
    if art_match:
        native |= {m.group(1) for m in re.finditer(r"^- `([^`]+)`", art_match.group(1), re.M)}
    return native


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate quality-gated ColorOS 17 DARK rec_night.png icons.")
    parser.add_argument("--zip", dest="zip_path", required=True)
    parser.add_argument("--out", default="generated")
    parser.add_argument("--policy", default="config/downgrade-policy.json")
    parser.add_argument("--aliases", default="config/icon-aliases.json")
    parser.add_argument("--brands", default="config/brand-colors.json")
    parser.add_argument("--denylist", default="config/manual-review-denylist.json")
    parser.add_argument("--report", default="config/generated-report.json")
    parser.add_argument("--manual-queue", default="config/needs-manual-svg.json")
    parser.add_argument("--already-dark-out", default="config/already-dark-native.json")
    parser.add_argument("--only-packages", default=None, help="Comma-separated package names to force-render")
    args = parser.parse_args()

    if not shutil.which("rsvg-convert"):
        print("ERROR: rsvg-convert not found. Install librsvg2-bin.", file=sys.stderr)
        return 1

    repo = Path(__file__).resolve().parent.parent
    policy = json.loads((repo / args.policy).read_text(encoding="utf-8"))
    aliases: dict[str, str] = json.loads((repo / args.aliases).read_text(encoding="utf-8")) if (repo / args.aliases).is_file() else {}
    brands: dict = json.loads((repo / args.brands).read_text(encoding="utf-8")) if (repo / args.brands).is_file() else {}
    denylist: dict[str, str] = json.loads((repo / args.denylist).read_text(encoding="utf-8")) if (repo / args.denylist).is_file() else {}
    out_dir = Path(args.out) if Path(args.out).is_absolute() else (repo / args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    overrides_dir = repo / policy.get("overrides_dir", "overrides")
    override_pkgs: set[str] = set()
    if overrides_dir.is_dir():
        override_pkgs = {d.name for d in overrides_dir.iterdir() if d.is_dir() and (d / "rec_night.png").is_file()}

    native_pkgs = load_native_packages(repo / policy["native_icons_doc"])
    src_hdpi = repo / policy["source_module"] / "my_product/media/theme/uxicons/hdpi"
    src_data = repo / policy["source_module"] / "data/oplus/uxicons"
    partial_keep = set(policy.get("partial_keep_packages", {}).keys())
    baseline_pkgs: set[str] = set()
    if src_hdpi.is_dir():
        for d in src_hdpi.iterdir():
            if not d.is_dir():
                continue
            if d.name in native_pkgs and d.name not in partial_keep:
                continue
            if any("rec_night" in f.name for f in d.iterdir() if f.is_file() and not f.name.startswith(".trashed-")):
                baseline_pkgs.add(d.name)
    if src_data.is_dir():
        for d in src_data.iterdir():
            if d.is_dir() and d.name not in native_pkgs:
                baseline_pkgs.add(d.name)

    only_set = {p.strip() for p in args.only_packages.split(",") if p.strip()} if args.only_packages else None
    if only_set is None and out_dir.exists() and out_dir.name == "generated":
        shutil.rmtree(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

    generated: list[dict] = []
    aliased: list[dict] = []
    already_dark: list[dict] = []
    needs_manual: list[dict] = []

    with zipfile.ZipFile(args.zip_path, "r") as zf:
        all_names = set(zf.namelist())
        manifest_rows = []
        for line in zf.read("manifest.tsv").decode("utf-8").splitlines():
            parts = line.split("\t")
            if parts[0] == "package" and len(parts) > 2 and parts[2] == "kind":
                continue
            manifest_rows.append({
                "package": parts[0],
                "label": parts[1] if len(parts) > 1 else parts[0],
                "kind": parts[2] if len(parts) > 2 else "unknown",
                "files": parts[3] if len(parts) > 3 else "",
            })

        pending_aliases: list[dict] = []
        for row in manifest_rows:
            pkg = row["package"]
            if only_set is not None:
                if pkg not in only_set:
                    continue
            else:
                if row["kind"] == "default":
                    continue
                if pkg in native_pkgs and pkg not in partial_keep:
                    continue
                if is_sys_pkg(pkg):
                    continue
                if pkg in baseline_pkgs or pkg in override_pkgs:
                    continue

            if only_set is None and pkg in aliases:
                pending_aliases.append(row)
                continue

            # Check if original app icon is ALREADY predominantly black / dark-toned (skip redrawing!)
            if only_set is None:
                is_dark, dark_metrics = detect_native_dark_icon(zf, all_names, pkg, row["kind"])
                if is_dark and dark_metrics is not None:
                    already_dark.append({
                        "package": pkg,
                        "label": row["label"],
                        "kind": row["kind"],
                        "metrics": dark_metrics,
                    })
                    continue

            if only_set is None and pkg in denylist:
                needs_manual.append({
                    "package": pkg,
                    "label": row["label"],
                    "kind": row["kind"],
                    "files": row["files"],
                    "reasons": [denylist[pkg]],
                    "stage": "visual_audit",
                })
                continue

            im, cat, detail, pre_reasons, meta = process_package(zf, pkg, row, all_names, brands)
            if im is None:
                needs_manual.append({
                    "package": pkg,
                    "label": row["label"],
                    "kind": row["kind"],
                    "files": row["files"],
                    "reasons": pre_reasons or [detail],
                    "stage": "extract",
                })
                continue

            gate_reasons = validate_dark_icon(
                im,
                rule_detail=detail,
                src_is_bitmap=meta["src_is_bitmap"],
                src_fg_max_dim=meta["src_fg_max_dim"],
                has_brand_entry=pkg in brands,
                bg_had_unresolved_at7f=meta["bg_unresolved_at7f"],
            )
            if gate_reasons:
                needs_manual.append({
                    "package": pkg,
                    "label": row["label"],
                    "kind": row["kind"],
                    "files": row["files"],
                    "category": cat,
                    "rule": detail,
                    "reasons": gate_reasons,
                    "stage": "quality_gate",
                })
                continue

            dst = out_dir / pkg / "rec_night.png"
            dst.parent.mkdir(parents=True, exist_ok=True)
            im.save(dst, "PNG", optimize=True)
            generated.append({
                "package": pkg,
                "label": row["label"],
                "kind": row["kind"],
                "category": cat,
                "rule": detail,
                "src_fg_max_dim": meta["src_fg_max_dim"],
            })

        # Pass 2: aliases (copy from overrides/ -> generated/ -> baseline)
        for row in pending_aliases:
            pkg = row["package"]
            target = aliases[pkg]
            cand_paths = [
                overrides_dir / target / "rec_night.png",
                out_dir / target / "rec_night.png",
                src_hdpi / target / "rec_night.png",
            ]
            src_png = next((p for p in cand_paths if p.is_file()), None)
            if src_png is not None:
                dst = out_dir / pkg / "rec_night.png"
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_png, dst)
                aliased.append({
                    "package": pkg,
                    "label": row["label"],
                    "target": target,
                    "source": str(src_png.relative_to(repo)) if str(src_png).startswith(str(repo)) else str(src_png),
                })
            else:
                needs_manual.append({
                    "package": pkg,
                    "label": row["label"],
                    "kind": row["kind"],
                    "files": row["files"],
                    "reasons": [f"alias_target_missing({target})"],
                    "stage": "alias",
                })

    if only_set is None:
        cat_counts: dict[str, int] = {}
        reason_counts: dict[str, int] = {}
        for g in generated:
            cat_counts[g["category"]] = cat_counts.get(g["category"], 0) + 1
        for nm in needs_manual:
            for r in nm["reasons"]:
                k = r.split("(", 1)[0]
                reason_counts[k] = reason_counts.get(k, 0) + 1

        report = {
            "zip_source": os.path.basename(args.zip_path),
            "generated_count": len(generated),
            "aliased_count": len(aliased),
            "already_dark_count": len(already_dark),
            "needs_manual_count": len(needs_manual),
            "category_counts": dict(sorted(cat_counts.items())),
            "reject_reason_counts": dict(sorted(reason_counts.items(), key=lambda kv: -kv[1])),
            "generated": generated,
            "aliased": aliased,
        }
        rpath = repo / args.report
        rpath.parent.mkdir(parents=True, exist_ok=True)
        rpath.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        mpath = repo / args.manual_queue
        mpath.parent.mkdir(parents=True, exist_ok=True)
        mpath.write_text(json.dumps({
            "zip_source": os.path.basename(args.zip_path),
            "count": len(needs_manual),
            "reason_counts": report["reject_reason_counts"],
            "items": needs_manual,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        dpath = repo / args.already_dark_out
        dpath.parent.mkdir(parents=True, exist_ok=True)
        dpath.write_text(json.dumps({
            "zip_source": os.path.basename(args.zip_path),
            "count": len(already_dark),
            "items": already_dark,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        print("=== ColorOS 17 DARK Generation Complete ===")
        print(f"Passed (generated) : {len(generated)} ({report['category_counts']})")
        print(f"Aliased            : {len(aliased)}")
        print(f"Already dark (skip): {len(already_dark)}")
        print(f"Needs manual SVG   : {len(needs_manual)}")
        print(f"Reject breakdown   : {report['reject_reason_counts']}")
        print(f"Report             : {rpath}")
        print(f"Already dark list  : {dpath}")
        print(f"Manual queue       : {mpath}")
    else:
        print(f"=== Force-rendered {len(generated)} package(s) into {out_dir} ===")
        for g in generated:
            print(f"  OK   {g['package']}: {g['category']} / {g['rule']}")
        for nm in needs_manual:
            print(f"  REJ  {nm['package']}: {nm['stage']} / {nm['reasons']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
