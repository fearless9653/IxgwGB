# -*- coding: utf-8 -*-
"""只读校验融合结果：交集、独有码位、名称、版权与度量。"""

from __future__ import annotations

from pathlib import Path

from fontTools.ttLib import TTFont

from ixgw.config import Config
from ixgw.names import find_reserved_in_menu_names
from ixgw.util import (
    METRIC_KEYS,
    advance_width,
    feature_tags,
    first_name,
    is_pua,
    name_map,
    same_outline,
    scale_int,
    snapshot_line_metrics,
    uvs_dump,
)


def _parse_cp(value) -> int:
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if text.lower().startswith("u+"):
        return int(text[2:], 16)
    if text.lower().startswith("0x"):
        return int(text, 16)
    return int(text)


def _scale_for(base: TTFont, overlay: TTFont, cfg: Config) -> float:
    if not cfg.scale_overlay_to_base:
        return 1.0
    return base["head"].unitsPerEm / overlay["head"].unitsPerEm


def check_one(
    cfg: Config,
    weight: str,
    base_path: Path,
    overlay_path: Path,
    out_path: Path,
    version: str,
) -> list:
    problems = []
    notes = []
    out_path = Path(out_path)
    print("=" * 72)
    print(weight, out_path, "size", out_path.stat().st_size if out_path.is_file() else "MISSING")
    if not out_path.is_file():
        return ["缺少输出文件 %s" % out_path]

    base = TTFont(str(base_path), lazy=False)
    overlay = TTFont(str(overlay_path), lazy=False)
    out = TTFont(str(out_path), lazy=False)
    scale = _scale_for(base, overlay, cfg)

    nmap = name_map(out)
    print("  nameID1", first_name(nmap, 1))
    print("  nameID2", first_name(nmap, 2))
    print("  nameID4", first_name(nmap, 4))
    print("  nameID6", first_name(nmap, 6))
    print("  nameID16", first_name(nmap, 16))
    print("  nameID17", first_name(nmap, 17))
    print("  nameID0", first_name(nmap, 0))
    print("  nameID5", first_name(nmap, 5))
    print("  nameID13", first_name(nmap, 13))
    print("  UPM", out["head"].unitsPerEm, "fontRevision", out["head"].fontRevision)

    family = cfg.family_name
    typo = first_name(nmap, 16) or first_name(nmap, 1)
    ps = first_name(nmap, 6)
    expected_legacy = family if weight == "Regular" else "%s %s" % (family, weight)
    if typo != family and first_name(nmap, 1) not in (family, expected_legacy, cfg.family_name_zh, ("%s %s" % (cfg.family_name_zh, weight) if cfg.family_name_zh else None)):
        problems.append("家族名不符合预期：nameID1=%r nameID16=%r" % (first_name(nmap, 1), typo))
    # typographic family should be family (en record may be first)
    en_typo = None
    for plat, enc, lang, text in nmap.get(16, []):
        if lang == 0x0409:
            en_typo = text
            break
    if en_typo and en_typo != family:
        problems.append("英文 typographic family（nameID 16）为 %r，期望 %r" % (en_typo, family))
    expected_ps = "%s-%s" % (cfg.ps_name, weight)
    if ps != expected_ps:
        problems.append("PostScript 名称是 %r，期望 %r" % (ps, expected_ps))

    version_string = cfg.version_name_table.format(version=version)
    name5 = first_name(nmap, 5) or ""
    if name5 != version_string:
        problems.append("nameID 5 为 %r，期望 %r" % (name5, version_string))

    if out["head"].unitsPerEm != base["head"].unitsPerEm:
        problems.append("输出 UPM=%s，底本 UPM=%s" % (out["head"].unitsPerEm, base["head"].unitsPerEm))

    reserved_hits = find_reserved_in_menu_names(out, cfg.reserved_names)
    problems.extend(reserved_hits)

    copyright_text = first_name(nmap, 0) or ""
    for needle in cfg.copyright_must_contain:
        if needle not in copyright_text:
            problems.append("版权声明缺少必要文本 %r" % needle)
    license_text = first_name(nmap, 13) or ""
    if "SIL Open Font License" not in license_text or "1.1" not in license_text:
        problems.append("许可证文本不是 SIL OFL 1.1：%r" % license_text)
    license_url = first_name(nmap, 14) or ""
    if cfg.license_url and license_url and license_url != cfg.license_url:
        notes.append("nameID 14 为 %r（配置为 %r）" % (license_url, cfg.license_url))

    base_metrics = snapshot_line_metrics(base)
    out_metrics = snapshot_line_metrics(out)
    for table, attr in METRIC_KEYS:
        key = "%s.%s" % (table, attr)
        if base_metrics.get(key) != out_metrics.get(key):
            problems.append("度量 %s 改变：底本=%s 输出=%s" % (key, base_metrics.get(key), out_metrics.get(key)))
    if base_metrics.get("OS/2.fsSelection") != out_metrics.get("OS/2.fsSelection"):
        problems.append(
            "OS/2.fsSelection 改变：底本=%s 输出=%s"
            % (base_metrics.get("OS/2.fsSelection"), out_metrics.get("OS/2.fsSelection"))
        )
    if "OS/2" in base and "OS/2" in out:
        print("  usWeightClass 底本/输出/覆盖", base["OS/2"].usWeightClass, out["OS/2"].usWeightClass, overlay["OS/2"].usWeightClass)
        if out["OS/2"].usWeightClass != base["OS/2"].usWeightClass:
            problems.append("usWeightClass 被改动")
        if out["OS/2"].achVendID.strip() != cfg.vendor_id:
            problems.append("OS/2.achVendID 为 %r，期望 %r" % (out["OS/2"].achVendID, cfg.vendor_id))

    base_cps = set(base.getBestCmap() or {})
    overlay_cps = set(overlay.getBestCmap() or {})
    out_cps = set(out.getBestCmap() or {})
    if out_cps != base_cps:
        problems.append(
            "cmap 集合与底本不同：新增 %d，缺少 %d"
            % (len(out_cps - base_cps), len(base_cps - out_cps))
        )
        if out_cps - base_cps:
            sample = sorted(out_cps - base_cps)[:20]
            problems.append("新增码位示例 " + ", ".join("U+%04X" % c for c in sample))
    leaked = (overlay_cps - base_cps) & out_cps
    if leaked:
        problems.append("输出中出现覆盖字体独有码位：%d 个" % len(leaked))
    for cp in sorted(overlay_cps - base_cps):
        if is_pua(cp) and cp in out_cps:
            problems.append("加入了覆盖字体独有 PUA U+%04X" % cp)

    if uvs_dump(base) != uvs_dump(out):
        problems.append("UVS / cmap format 14 已改变")
    else:
        notes.append("UVS 与底本一致")

    for tag in ("fvar", "avar", "STAT", "kern"):
        if tag not in base and tag in out:
            problems.append("输出含有底本没有的表 %s" % tag)
    if feature_tags(out, "GSUB") != feature_tags(base, "GSUB"):
        problems.append("GSUB 特性列表改变：%s -> %s" % (feature_tags(base, "GSUB"), feature_tags(out, "GSUB")))
    if feature_tags(out, "GPOS") != feature_tags(base, "GPOS"):
        problems.append("GPOS 特性列表改变：%s -> %s" % (feature_tags(base, "GPOS"), feature_tags(out, "GPOS")))
    overlay_only_feats = set(feature_tags(overlay, "GSUB") + feature_tags(overlay, "GPOS")) - set(
        feature_tags(base, "GSUB") + feature_tags(base, "GPOS")
    )
    present = overlay_only_feats & set(feature_tags(out, "GSUB") + feature_tags(out, "GPOS"))
    if present:
        problems.append("出现了覆盖字体独有的 layout 特性：%s" % sorted(present))

    base_cmap = base.getBestCmap() or {}
    overlay_cmap = overlay.getBestCmap() or {}
    out_cmap = out.getBestCmap() or {}

    verify_cfg = cfg.get("verify", default={}) or {}
    ascii_check = bool(verify_cfg.get("check_ascii_letters_digits", True))
    if ascii_check:
        ascii_cps = list(range(0x30, 0x3A)) + list(range(0x41, 0x5B)) + list(range(0x61, 0x7B))
        replaced_ok = 0
        replaced_fail = []
        for cp in ascii_cps:
            if cp not in out_cmap or cp not in overlay_cmap or cp not in base_cmap:
                replaced_fail.append("U+%04X 不在某个 cmap 中" % cp)
                continue
            if not same_outline(out, out_cmap[cp], overlay, overlay_cmap[cp], 1.0, scale):
                replaced_fail.append("U+%04X 轮廓不是缩放后的覆盖字体" % cp)
            else:
                replaced_ok += 1
            out_aw = advance_width(out, out_cmap[cp])
            overlay_aw = scale_int(advance_width(overlay, overlay_cmap[cp]), scale)
            if out_aw != overlay_aw:
                replaced_fail.append("U+%04X 水平宽度 %s != 缩放后覆盖字体 %s" % (cp, out_aw, overlay_aw))
        print("  ASCII 字母/数字与缩放后覆盖字体一致：%d/62，不匹配 %d" % (replaced_ok, len(replaced_fail)))
        if replaced_fail:
            problems.extend(replaced_fail[:15])
            if len(replaced_fail) > 15:
                problems.append("……还有 %d 处 ASCII 不匹配" % (len(replaced_fail) - 15))

    replace_cps = sorted(base_cps & overlay_cps)
    all_ok = 0
    all_fail = 0
    fail_samples = []
    for cp in replace_cps:
        if same_outline(out, out_cmap[cp], overlay, overlay_cmap[cp], 1.0, scale):
            all_ok += 1
        else:
            all_fail += 1
            if len(fail_samples) < 12:
                fail_samples.append("U+%04X" % cp)
    print("  交集与缩放后覆盖字体一致：%d/%d，失败 %d %s" % (all_ok, len(replace_cps), all_fail, fail_samples))
    if all_fail:
        problems.append("%d 个交集字形与缩放后的覆盖字体不一致，例如 %s" % (all_fail, fail_samples))

    for raw in verify_cfg.get("must_match_overlay", []) or []:
        cp = _parse_cp(raw)
        if cp not in base_cmap:
            notes.append("U+%04X 不在底本 cmap 中（无法替换）" % cp)
            continue
        if cp not in overlay_cmap:
            notes.append("U+%04X 不在覆盖字体 cmap 中（无法替换）" % cp)
            continue
        if cp not in out_cmap:
            problems.append("U+%04X 在输出中缺失" % cp)
            continue
        if not same_outline(out, out_cmap[cp], overlay, overlay_cmap[cp], 1.0, scale):
            problems.append("U+%04X 轮廓不是缩放后的覆盖字体" % cp)
        else:
            notes.append("U+%04X 已替换为缩放后的覆盖字体" % cp)
        if same_outline(out, out_cmap[cp], base, base_cmap[cp]):
            if not same_outline(base, base_cmap[cp], overlay, overlay_cmap[cp], 1.0, scale):
                problems.append("U+%04X 仍与底本原文一致，应已被替换" % cp)

    for cp in sorted(base_cps & overlay_cps):
        if is_pua(cp):
            if not same_outline(out, out_cmap[cp], overlay, overlay_cmap[cp], 1.0, scale):
                problems.append("交集 PUA U+%04X 未被替换为缩放后的覆盖字体" % cp)
            else:
                notes.append("PUA U+%04X 已替换为缩放后的覆盖字体" % cp)

    kept = sorted(base_cps - overlay_cps)
    kept_ok = 0
    kept_fail = 0
    kept_fail_samples = []
    for cp in kept:
        if out_cmap[cp] == base_cmap[cp]:
            kept_ok += 1
        elif same_outline(out, out_cmap[cp], base, base_cmap[cp]):
            kept_ok += 1
        else:
            kept_fail += 1
            if len(kept_fail_samples) < 12:
                kept_fail_samples.append("U+%04X" % cp)
    print("  底本独有码位未改动：%d/%d，失败 %d %s" % (kept_ok, len(kept), kept_fail, kept_fail_samples))
    if kept_fail:
        problems.append("%d 个底本独有字形被改动，例如 %s" % (kept_fail, kept_fail_samples))

    for raw in verify_cfg.get("must_remain_base", []) or []:
        cp = _parse_cp(raw)
        if cp not in base_cmap:
            notes.append("U+%04X 样本不在底本 cmap 中" % cp)
            continue
        if cp in overlay_cmap:
            notes.append("U+%04X 样本落在交集内（应按覆盖字体替换，而非保留底本）" % cp)
            continue
        if same_outline(out, out_cmap[cp], base, base_cmap[cp]):
            notes.append("U+%04X 仍为底本字形" % cp)
        else:
            problems.append("U+%04X 样本不再与底本一致" % cp)

    base.close()
    overlay.close()
    out.close()

    if problems:
        print("  RESULT FAIL")
        for p in problems:
            print("   -", p)
    else:
        print("  RESULT PASS")
    for n in notes:
        print("   note:", n)
    return problems


def verify_all(
    cfg: Config,
    base_files: dict,
    overlay_files: dict,
    out_dir: Path,
    version: str,
) -> int:
    out_dir = Path(out_dir)
    all_problems = {}
    for row in cfg.weights():
        weight = row["name"]
        out_path = out_dir / cfg.output_name(weight)
        all_problems[weight] = check_one(
            cfg,
            weight,
            Path(base_files[weight]),
            Path(overlay_files[weight]),
            out_path,
            version,
        )
    print("=" * 72)
    failed = {k: v for k, v in all_problems.items() if v}
    if failed:
        print("失败字重：", ", ".join(failed))
        return 1
    print("全部字重校验通过。")
    return 0
