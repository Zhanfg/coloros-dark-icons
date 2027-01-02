#!/usr/bin/env python3
"""Build a downgraded KernelSU + NoMount v2.4.1 dark-icon module from upstream archive."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import zipfile

EXEC_RELPATHS = {
    "post-mount.sh",
    "action.sh",
    "META-INF/com/google/android/update-binary",
}


def parse_native_icons(md_path: Path) -> tuple[dict[str, str], list[str]]:
    text = md_path.read_text(encoding="utf-8")

    dark_match = re.search(r"##\s*暗色图标[^\n]*\n(.*?)(?=\n##\s|\Z)", text, re.S)
    art_match = re.search(r"##\s*art\s*图标[^\n]*\n(.*?)(?=\n##\s|\Z)", text, re.S)
    if not dark_match or not art_match:
        raise ValueError(f"Failed to locate required sections in {md_path}")

    native_dark: dict[str, str] = {}
    for m in re.finditer(r"^- `([^`]+)`（([^）]+)）", dark_match.group(1), re.M):
        native_dark[m.group(1)] = m.group(2)

    native_art: list[str] = []
    for m in re.finditer(r"^- `([^`]+)`", art_match.group(1), re.M):
        native_art.append(m.group(1))

    if not native_dark:
        raise ValueError(f"No dark native packages parsed from {md_path}")
    if not native_art:
        raise ValueError(f"No art native packages parsed from {md_path}")

    return native_dark, sorted(set(native_art))


def parse_module_prop(prop_path: Path) -> dict[str, str]:
    props: dict[str, str] = {}
    if not prop_path.is_file():
        return props
    for line in prop_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        props[k.strip()] = v.strip()
    return props


def dir_stats(path: Path) -> tuple[int, int]:
    files = 0
    total_bytes = 0
    if not path.exists():
        return 0, 0
    for root, _, fnames in os.walk(path):
        for fname in fnames:
            fp = Path(root) / fname
            if fp.is_file():
                files += 1
                total_bytes += fp.stat().st_size
    return files, total_bytes


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def copy_file(src: Path, dst: Path, dry_run: bool, mode: int | None = None) -> int:
    sz = src.stat().st_size
    if not dry_run:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        if mode is not None:
            os.chmod(dst, mode)
    return sz


def build_zip(mod_dir: Path, zip_path: Path) -> tuple[int, int]:
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_zip = zip_path.with_suffix(zip_path.suffix + ".tmp")
    count = 0
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(mod_dir):
            dirs.sort()
            files.sort()
            root_path = Path(root)
            for fname in files:
                fp = root_path / fname
                rel = fp.relative_to(mod_dir).as_posix()
                mode = 0o755 if rel in EXEC_RELPATHS else 0o644
                zi = zipfile.ZipInfo(rel, date_time=(2027, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_DEFLATED
                zi.create_system = 3  # Unix
                zi.external_attr = (stat.S_IFREG | mode) << 16
                zf.writestr(zi, fp.read_bytes())
                count += 1
    tmp_zip.replace(zip_path)
    return count, zip_path.stat().st_size


def resolve_path(repo_root: Path, value: str) -> Path:
    p = Path(value)
    return p if p.is_absolute() else (repo_root / p)


def load_installed_packages(path: Path) -> set[str]:
    if path.suffix.lower() == ".zip":
        with zipfile.ZipFile(path, "r") as zf:
            text = zf.read("manifest.tsv").decode("utf-8")
    else:
        text = path.read_text(encoding="utf-8")
    pkgs: set[str] = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        first = line.split("\t", 1)[0].strip()
        if first == "package":
            continue
        pkgs.add(first)
    return pkgs


def main() -> int:
    parser = argparse.ArgumentParser(description="Build KSU + NoMount v2.4.1 dark-icon module.")
    parser.add_argument("--policy", default="config/downgrade-policy.json", help="Path to downgrade-policy.json")
    parser.add_argument("--version", dest="version_override", default=None, help="Optional override for module.prop version")
    parser.add_argument("--version-code", dest="version_code_override", default=None, help="Optional override for module.prop versionCode")
    parser.add_argument("--zip", dest="zip_out", default=None, help="Optional output flashable ZIP path")
    parser.add_argument("--only-installed", dest="only_installed", default=None, help="Optional app-icons zip or manifest.tsv to keep only installed packages")
    parser.add_argument("--dry-run", action="store_true", help="Compute stats without writing outputs")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    policy_path = resolve_path(repo_root, args.policy)
    policy = json.loads(policy_path.read_text(encoding="utf-8"))

    src_mod = resolve_path(repo_root, policy["source_module"])
    out_mod = resolve_path(repo_root, policy["output_module"])
    tpl_dir = resolve_path(repo_root, policy["template_dir"])
    native_doc = resolve_path(repo_root, policy["native_icons_doc"])
    sync_index_path = resolve_path(repo_root, policy["sync_index"])
    gen_dir = resolve_path(repo_root, policy.get("generated_dir", "generated"))
    ov_dir = resolve_path(repo_root, policy.get("overrides_dir", "overrides"))
    installed_filter = load_installed_packages(resolve_path(repo_root, args.only_installed)) if args.only_installed else None

    rules = policy.get("rules", {})
    drop_stock_root = bool(rules.get("drop_stock_theme_root", True))
    drop_no_dark = bool(rules.get("drop_packages_without_dark_icon", True))
    drop_trashed = bool(rules.get("drop_trashed_files", True))
    drop_nested = bool(rules.get("drop_nested_subdirs", True))
    keep_other_styles = bool(rules.get("keep_other_styles_for_non_native", True))

    partial_cfg: dict[str, dict] = policy.get("partial_keep_packages", {})
    native_dark, native_art = parse_native_icons(native_doc)
    native_all = set(native_dark.keys()) | set(native_art)

    src_files_total, src_bytes_total = dir_stats(src_mod)
    src_props = parse_module_prop(src_mod / "module.prop")
    out_props = parse_module_prop(tpl_dir / "module.prop")
    if args.version_override:
        out_props["version"] = args.version_override
    if args.version_code_override:
        out_props["versionCode"] = str(args.version_code_override)

    if not src_mod.is_dir():
        print(f"ERROR: source module directory not found: {src_mod}", file=sys.stderr)
        return 1
    if not tpl_dir.is_dir():
        print(f"ERROR: template directory not found: {tpl_dir}", file=sys.stderr)
        return 1

    # Step 1: Clean and recreate output module
    if not args.dry_run:
        if out_mod.exists():
            shutil.rmtree(out_mod)
        out_mod.mkdir(parents=True, exist_ok=True)

    out_files_total = 0
    out_bytes_total = 0

    # Step 2: Copy template files
    tpl_files_copied = 0
    for root, dirs, files in os.walk(tpl_dir):
        dirs.sort()
        files.sort()
        root_path = Path(root)
        for fname in files:
            fp = root_path / fname
            rel = fp.relative_to(tpl_dir).as_posix()
            mode = 0o755 if rel in EXEC_RELPATHS else 0o644
            if rel == "module.prop" and (args.version_override or args.version_code_override):
                prop_text = fp.read_text(encoding="utf-8")
                if args.version_override:
                    prop_text = re.sub(r"^version=.*$", f"version={args.version_override}", prop_text, flags=re.M)
                if args.version_code_override:
                    prop_text = re.sub(r"^versionCode=.*$", f"versionCode={args.version_code_override}", prop_text, flags=re.M)
                data = prop_text.encode("utf-8")
                if not args.dry_run:
                    dst = out_mod / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(data)
                    os.chmod(dst, mode)
                out_bytes_total += len(data)
            else:
                out_bytes_total += copy_file(fp, out_mod / rel, args.dry_run, mode=mode)
            out_files_total += 1
            tpl_files_copied += 1

    # Step 3: Copy overlay APKs
    overlay_apks = []
    src_overlay_dir = src_mod / "system/product/overlay"
    if src_overlay_dir.is_dir():
        for entry in sorted(src_overlay_dir.iterdir()):
            if entry.is_file() and entry.suffix == ".apk":
                rel = entry.relative_to(src_mod).as_posix()
                sz = copy_file(entry, out_mod / rel, args.dry_run, mode=0o644)
                out_files_total += 1
                out_bytes_total += sz
                overlay_apks.append({
                    "path": rel,
                    "bytes": sz,
                    "sha256": sha256_file(entry),
                })

    # Step 4: Record and process my_product/media/theme/
    dropped_stock_root_files: list[str] = []
    dropped_trashed_files: list[str] = []
    dropped_nested_subdirs: list[str] = []
    downgraded_hdpi: list[str] = []
    downgraded_data: list[str] = []
    dropped_no_dark_packages: list[dict] = []
    partial_keep_report: dict[str, dict] = {}
    kept_hdpi_packages: list[dict] = []
    kept_data_packages: list[dict] = []

    theme_root = src_mod / "my_product/media/theme"
    if theme_root.is_dir():
        for entry in sorted(theme_root.iterdir()):
            if entry.is_file():
                rel = entry.relative_to(src_mod).as_posix()
                if drop_stock_root:
                    dropped_stock_root_files.append(rel)
                else:
                    out_bytes_total += copy_file(entry, out_mod / rel, args.dry_run, mode=0o644)
                    out_files_total += 1

    src_hdpi = theme_root / "uxicons/hdpi"
    out_hdpi = out_mod / "my_product/media/theme/uxicons/hdpi"
    seen_hdpi_pkgs: set[str] = set()
    hdpi_file_sizes: dict[str, dict[str, int]] = {}
    partial_pkgs_set: set[str] = set()
    generated_pkgs: list[str] = []
    overridden_pkgs: list[str] = []

    if src_hdpi.is_dir():
        for entry in sorted(src_hdpi.iterdir()):
            rel_entry = entry.relative_to(src_mod).as_posix()
            if entry.is_file():
                if drop_stock_root:
                    dropped_stock_root_files.append(rel_entry)
                else:
                    out_bytes_total += copy_file(entry, out_mod / rel_entry, args.dry_run, mode=0o644)
                    out_files_total += 1
                continue
            if not entry.is_dir():
                continue

            pkg = entry.name
            seen_hdpi_pkgs.add(pkg)
            children = sorted(entry.iterdir())
            regular_files = []
            for ch in children:
                ch_rel = ch.relative_to(src_mod).as_posix()
                if ch.is_dir():
                    if drop_nested:
                        dropped_nested_subdirs.append(ch_rel)
                    continue
                if ch.is_file():
                    if drop_trashed and ch.name.startswith(".trashed-"):
                        dropped_trashed_files.append(ch_rel)
                        continue
                    regular_files.append(ch)

            if pkg in partial_cfg:
                if installed_filter is not None and pkg not in installed_filter:
                    continue
                want = set(partial_cfg[pkg].get("keep_files", []))
                kept_files = []
                dropped_files = []
                for fp in regular_files:
                    if fp.name in want:
                        sz = copy_file(fp, out_hdpi / pkg / fp.name, args.dry_run, mode=0o644)
                        kept_files.append(fp.name)
                        hdpi_file_sizes.setdefault(pkg, {})[fp.name] = sz
                    else:
                        dropped_files.append(fp.name)
                missing_want = sorted(want - set(kept_files))
                if missing_want:
                    raise FileNotFoundError(
                        f"partial_keep_packages[{pkg}] missing expected files: {missing_want}"
                    )
                partial_keep_report[pkg] = {
                    "reason": partial_cfg[pkg].get("reason", ""),
                    "kept_files": sorted(kept_files),
                    "dropped_files": sorted(dropped_files),
                }
                partial_pkgs_set.add(pkg)
                continue

            if pkg in native_all:
                downgraded_hdpi.append(pkg)
                continue

            if installed_filter is not None and pkg not in installed_filter:
                continue

            candidate_files = regular_files
            if not keep_other_styles:
                candidate_files = [fp for fp in regular_files if "rec_night" in fp.name]

            if drop_no_dark and not any("rec_night" in fp.name for fp in candidate_files):
                dropped_no_dark_packages.append({
                    "package": pkg,
                    "files": [fp.name for fp in regular_files],
                })
                continue

            for fp in candidate_files:
                sz = copy_file(fp, out_hdpi / pkg / fp.name, args.dry_run, mode=0o644)
                hdpi_file_sizes.setdefault(pkg, {})[fp.name] = sz

    # Layer generated/ and overrides/ (overrides take highest priority; native packages stay downgraded)
    def apply_layer(layer_dir: Path, tracker: list[str]) -> None:
        if not layer_dir.is_dir():
            return
        for pkg_dir in sorted(layer_dir.iterdir()):
            if not pkg_dir.is_dir():
                continue
            pkg = pkg_dir.name
            if pkg in native_all and pkg not in partial_cfg:
                continue
            if installed_filter is not None and pkg not in installed_filter:
                continue
            allowed = set(partial_cfg[pkg].get("keep_files", [])) if pkg in partial_cfg else None
            copied_any = False
            for fp in sorted(pkg_dir.iterdir()):
                if not fp.is_file() or fp.name.startswith("."):
                    continue
                if allowed is not None and fp.name not in allowed:
                    continue
                sz = copy_file(fp, out_hdpi / pkg / fp.name, args.dry_run, mode=0o644)
                hdpi_file_sizes.setdefault(pkg, {})[fp.name] = sz
                copied_any = True
            if copied_any:
                tracker.append(pkg)

    apply_layer(gen_dir, generated_pkgs)
    apply_layer(ov_dir, overridden_pkgs)

    hdpi_files_count = 0
    hdpi_bytes_total = 0
    for pkg in sorted(hdpi_file_sizes.keys()):
        fmap = hdpi_file_sizes[pkg]
        pbytes = sum(fmap.values())
        hdpi_files_count += len(fmap)
        hdpi_bytes_total += pbytes
        entry_meta = {
            "package": pkg,
            "file_count": len(fmap),
            "bytes": pbytes,
            "has_rec_night": "rec_night.png" in fmap,
        }
        if pkg in partial_pkgs_set:
            entry_meta["partial_keep"] = True
        if pkg in generated_pkgs:
            entry_meta["generated"] = True
        if pkg in overridden_pkgs:
            entry_meta["overridden"] = True
        kept_hdpi_packages.append(entry_meta)
    out_files_total += hdpi_files_count
    out_bytes_total += hdpi_bytes_total

    # Step 5: Process data/oplus/uxicons/
    src_data = src_mod / "data/oplus/uxicons"
    out_data = out_mod / "data/oplus/uxicons"
    data_files_count = 0
    data_bytes_total = 0

    if src_data.is_dir():
        for entry in sorted(src_data.iterdir()):
            if not entry.is_dir():
                continue
            pkg = entry.name
            if pkg in native_dark and pkg not in partial_cfg:
                downgraded_data.append(pkg)
                continue
            if installed_filter is not None and pkg not in installed_filter:
                continue

            pkg_files = []
            pkg_bytes = 0
            for ch in sorted(entry.iterdir()):
                ch_rel = ch.relative_to(src_mod).as_posix()
                if ch.is_dir():
                    if drop_nested:
                        dropped_nested_subdirs.append(ch_rel)
                    continue
                if ch.is_file():
                    if drop_trashed and ch.name.startswith(".trashed-"):
                        dropped_trashed_files.append(ch_rel)
                        continue
                    sz = copy_file(ch, out_data / pkg / ch.name, args.dry_run, mode=0o644)
                    pkg_files.append(ch.name)
                    pkg_bytes += sz
                    data_files_count += 1
                    data_bytes_total += sz
                    out_files_total += 1
                    out_bytes_total += sz
            if pkg_files:
                kept_data_packages.append({
                    "package": pkg,
                    "file_count": len(pkg_files),
                    "bytes": pkg_bytes,
                    "has_rec_night": "rec_night.png" in pkg_files,
                })

    native_only_not_in_source = sorted(native_all - seen_hdpi_pkgs)

    index_data = {
        "source": {
            "path": policy["source_module"],
            "id": src_props.get("id", ""),
            "version": src_props.get("version", ""),
            "total_files": src_files_total,
            "total_bytes": src_bytes_total,
        },
        "output": {
            "path": policy["output_module"],
            "id": out_props.get("id", ""),
            "version": out_props.get("version", ""),
            "versionCode": out_props.get("versionCode", ""),
            "total_files": out_files_total,
            "total_bytes": out_bytes_total,
            "template_files": tpl_files_copied,
            "hdpi_packages": len(kept_hdpi_packages),
            "hdpi_files": hdpi_files_count,
            "hdpi_bytes": hdpi_bytes_total,
            "data_packages": len(kept_data_packages),
            "data_files": data_files_count,
            "data_bytes": data_bytes_total,
            "overlay_apks": len(overlay_apks),
            "generated_packages": len(generated_pkgs),
            "overridden_packages": len(overridden_pkgs),
            "only_installed_filter": bool(installed_filter is not None),
        },
        "policy": {
            "native_icons_doc": policy["native_icons_doc"],
            "native_dark_count": len(native_dark),
            "native_art_count": len(native_art),
            "native_art_packages": native_art,
            "rules": rules,
        },
        "downgraded_native_packages": {
            "hdpi": downgraded_hdpi,
            "data": downgraded_data,
            "native_only_not_in_source": native_only_not_in_source,
        },
        "partial_keep_packages": partial_keep_report,
        "generated_packages": generated_pkgs,
        "overridden_packages": overridden_pkgs,
        "dropped_no_dark_packages": dropped_no_dark_packages,
        "dropped_stock_root_files": dropped_stock_root_files,
        "dropped_trashed_files": dropped_trashed_files,
        "dropped_nested_subdirs": dropped_nested_subdirs,
        "overlay_apks": overlay_apks,
        "kept_hdpi_packages": kept_hdpi_packages,
        "kept_data_packages": kept_data_packages,
    }

    if not args.dry_run:
        sync_index_path.parent.mkdir(parents=True, exist_ok=True)
        sync_index_path.write_text(
            json.dumps(index_data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    # Print summary table
    mb = 1024 * 1024
    print(f"=== DarIconComplete KSU + NoMount Build {'(DRY RUN)' if args.dry_run else ''} ===")
    print(f"Native baseline : {len(native_dark)} dark pkgs, {len(native_art)} art pkgs (all in dark: {set(native_art) <= set(native_dark)})")
    if installed_filter is not None:
        print(f"Installed filter: {len(installed_filter)} packages")
    print(f"Source module   : {src_files_total} files, {src_bytes_total / mb:.2f} MB")
    print(f"Output module   : {out_files_total} files, {out_bytes_total / mb:.2f} MB")
    print(f"  templates     : {tpl_files_copied} files")
    print(f"  overlay apks  : {len(overlay_apks)} files")
    print(f"  hdpi          : {len(kept_hdpi_packages)} pkgs, {hdpi_files_count} files, {hdpi_bytes_total / mb:.2f} MB")
    print(f"  data/uxicons  : {len(kept_data_packages)} pkgs, {data_files_count} files, {data_bytes_total / mb:.2f} MB")
    print(f"Layered         : generated={len(generated_pkgs)} pkgs, overridden={len(overridden_pkgs)} pkgs")
    print(f"Downgraded      : hdpi={len(downgraded_hdpi)} pkgs, data={len(downgraded_data)} pkgs, partial={list(partial_keep_report.keys())}")
    print(f"Cleaned         : stock_root={len(dropped_stock_root_files)}, no_dark={len(dropped_no_dark_packages)}, trashed={len(dropped_trashed_files)}, nested={len(dropped_nested_subdirs)}")

    if args.zip_out:
        zip_path = resolve_path(repo_root, args.zip_out)
        if args.dry_run:
            print(f"ZIP (skipped)   : {zip_path}")
        else:
            zcount, zbytes = build_zip(out_mod, zip_path)
            print(f"ZIP created     : {zip_path} ({zcount} entries, {zbytes / mb:.2f} MB)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
