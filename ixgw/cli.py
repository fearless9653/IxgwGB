# -*- coding: utf-8 -*-
"""IxgwGB 命令行：fetch / overlay / verify / build / version。"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path
from typing import Optional

from ixgw import __version__ as tool_version
from ixgw.config import Config, ConfigError, load_config
from ixgw.fetch import FetchError, fetch_source, resolve_source_version, write_manifest
from ixgw.overlay import overlay_all
from ixgw.util import compose_version, strip_version_prefix
from ixgw.verify import verify_all


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG = REPO_ROOT / "config.yaml"


def _add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--config", default=str(DEFAULT_CONFIG), help="YAML 配置文件路径")
    p.add_argument("--base-dir", default=None, help="已下载的底本 TTF 目录（本地构建用）")
    p.add_argument("--overlay-dir", default=None, help="已下载的覆盖字体 TTF 目录（本地构建用）")
    p.add_argument("--out-dir", default="build/out", help="融合输出目录（应被 gitignore）")
    p.add_argument("--cache-dir", default="build/cache", help="上游下载缓存目录（应被 gitignore）")
    p.add_argument("--base-tag", default=None, help="底本仓库的 Release tag，例如 v1.530；省略则取最新稳定版")
    p.add_argument("--overlay-tag", default=None, help="覆盖字体仓库的 Release tag，例如 v4.1；省略则取最新稳定版")
    p.add_argument("--base-version", default=None, help="本地构建时底本稳定版本号（可无 v 前缀），例如 1.530")
    p.add_argument("--overlay-version", default=None, help="本地构建时覆盖字体稳定版本号，例如 4.1")
    p.add_argument("--manifest", default="build/manifest.json", help="写入版本与路径清单的 JSON 文件")


def _resolve_from_dir(cfg: Config, directory: Path, role: str) -> dict:
    directory = Path(directory)
    if not directory.is_dir():
        raise FileNotFoundError("目录不存在：%s" % directory)
    src = cfg.source(role)
    template = src.get("local_filename") or src.get("filename")
    files = {}
    for row in cfg.weights():
        weight = row["name"]
        if template:
            name = template.format(weight=weight, family=cfg.family_name)
            path = directory / name
        else:
            path = _guess_weight_file(directory, weight, src)
        if not path.is_file():
            raise FileNotFoundError("%s 字重 %s 找不到字体文件（已查找 %s）" % (role, weight, path if template else directory))
        files[weight] = str(path)
    return files


def _guess_weight_file(directory: Path, weight: str, src: dict) -> Path:
    """在本地目录中按常见文件名模板查找某个字重。"""
    patterns = []
    local = src.get("local_filename")
    if local:
        patterns.append(local.format(weight=weight))
    # 配置里的资产 name 也可用于本地文件名
    for rule in (src.get("release") or {}).get("assets") or []:
        if not isinstance(rule, dict):
            continue
        kind = (rule.get("kind") or rule.get("type") or "file").lower()
        if kind in ("file", "ttf", "otf"):
            names = rule.get("name")
            if isinstance(names, str):
                names = [names]
            for name in names or []:
                patterns.append(name.format(weight=weight, version=""))
        inner = rule.get("inner") or rule.get("member") or rule.get("inner_path")
        if inner:
            if isinstance(inner, str):
                inner = [inner]
            for name in inner:
                patterns.append(Path(name.format(weight=weight, version="")).name)
    exclude = []
    for rule in (src.get("release") or {}).get("assets") or []:
        if isinstance(rule, dict) and rule.get("exclude"):
            ex = rule.get("exclude")
            exclude.extend([ex] if isinstance(ex, str) else list(ex))
        if isinstance(rule, dict) and rule.get("inner_exclude"):
            ex = rule.get("inner_exclude")
            exclude.extend([ex] if isinstance(ex, str) else list(ex))

    candidates = []
    seen = set()
    for pat in patterns:
        pat_name = Path(pat).name
        path = directory / pat_name
        if path.is_file() and _not_excluded(path.name, exclude, weight) and path not in seen:
            candidates.append(path)
            seen.add(path)
    # 退而求其次：目录中以 -Weight.ttf 结尾、且不被 exclude 的文件
    if not candidates:
        suffix = "-%s.ttf" % weight
        for path in sorted(directory.glob("*%s" % suffix)):
            if _not_excluded(path.name, exclude, weight):
                candidates.append(path)
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        raise FileNotFoundError(
            "目录 %s 中字重 %s 匹配到多个文件，请用配置里的 local_filename 明确指定：%s"
            % (directory, weight, [p.name for p in candidates])
        )
    # 返回一个期望路径，供上层报错
    expected = patterns[0] if patterns else "*-%s.ttf" % weight
    return directory / Path(expected).name


def _not_excluded(name: str, exclude, weight: str) -> bool:
    import fnmatch

    for pat in exclude or []:
        pat = pat.format(weight=weight, version="")
        if fnmatch.fnmatch(name, pat):
            return False
    return True


def _copy_ofl(cfg: Config, out_dir: Path) -> Path:
    src = cfg.ofl_path()
    if not src.is_file():
        raise FileNotFoundError("找不到 OFL.txt：%s" % src)
    dest = Path(out_dir) / "OFL.txt"
    shutil.copy2(src, dest)
    return dest


def _write_release_notes(
    path: Path,
    cfg: Config,
    version: str,
    base: dict,
    overlay: dict,
) -> None:
    family = cfg.family_name
    family_zh = cfg.family_name_zh
    title = family if not family_zh else "%s（%s）" % (family, family_zh)
    weights = ", ".join(row["name"] for row in cfg.weights())
    text = """# {title} {version}

这是非官方衍生字体，与 {base_repo}、{overlay_repo} 的原作者无关。菜单主名称不使用上游保留字体名。

## 来源

- 底本：`{base_repo}` {base_tag}
  {base_url}
- 覆盖：`{overlay_repo}` {overlay_tag}
  {overlay_url}

字体对外版本号按「底本-覆盖」拼接为 `{version}`（已去掉 tag 上的 v 前缀）。

## 本版本做了什么

将两款字体 cmap 交集中的字形（含西文标点与交集内的 PUA）替换为按 unitsPerEm 缩放后的覆盖字体轮廓与水平度量；保留底本的行高、垂直度量和 UVS。不补覆盖字体独有码位，不拷贝覆盖字体独有私用区字形。西文侧迁入默认生效的 GPOS kern，以及可开关的 tnum / case / zero（斜杠零不烘焙，打开 zero 后才替换）；不迁移 calt、liga、斜体、可变轴与 hinting。

本 Release 仅包含静态比例宽字重：{weights}。

## 附件

- 字体文件：按配置输出的 TTF
- `OFL.txt`：完整 SIL OFL 1.1 文本，以及各方版权与底本已有的保留字体名声明
- `intersection-*.txt`：各字重的 cmap 交集清单

许可说明见仓库 docs/licensing.md。那是对公开资料的整理，不是法律意见。
""".format(
        title=title,
        version=version,
        base_repo=base.get("repo") or cfg.source("base")["github"],
        base_tag=base.get("tag") or base.get("version"),
        base_url=base.get("url") or "",
        overlay_repo=overlay.get("repo") or cfg.source("overlay")["github"],
        overlay_tag=overlay.get("tag") or overlay.get("version"),
        overlay_url=overlay.get("url") or "",
        weights=weights,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _local_meta(cfg: Config, role: str, version: str, directory: Optional[Path]) -> dict:
    repo = cfg.source(role)["github"]
    ver = strip_version_prefix(version)
    tag = version if version.lower().startswith("v") and len(version) > 1 and version[1].isdigit() else "v%s" % ver
    return {
        "role": role,
        "repo": repo,
        "tag": tag,
        "version": ver,
        "url": "https://github.com/%s/releases/tag/%s" % (repo, tag),
        "name": tag,
        "files": {},
        "local_dir": str(directory) if directory else None,
        "source": "local",
    }


def _resolve_versions(args, base_meta: dict, overlay_meta: dict) -> tuple:
    base_ver = (
        (base_meta or {}).get("version")
        or args.base_version
        or None
    )
    overlay_ver = (
        (overlay_meta or {}).get("version")
        or args.overlay_version
        or None
    )
    if not base_ver or not overlay_ver:
        raise SystemExit("本地构建需要 --base-version 与 --overlay-version（或通过 fetch 得到版本号）")
    return strip_version_prefix(base_ver), strip_version_prefix(overlay_ver)


def cmd_fetch(args) -> int:
    cfg = load_config(Path(args.config))
    cache = Path(args.cache_dir)
    base = fetch_source(cfg, "base", cache, tag=args.base_tag or None)
    overlay = fetch_source(cfg, "overlay", cache, tag=args.overlay_tag or None)
    version = compose_version(base["version"], overlay["version"], cfg.version_pattern)
    payload = {
        "version": version,
        "family": cfg.family_name,
        "base": base,
        "overlay": overlay,
    }
    write_manifest(Path(args.manifest), payload)
    print("版本", version)
    print("清单", args.manifest)
    return 0


def _prepare(args, need_fetch: bool):
    cfg = load_config(Path(args.config))
    base_meta = None
    overlay_meta = None
    if args.base_dir and args.overlay_dir:
        base_files = _resolve_from_dir(cfg, Path(args.base_dir), "base")
        overlay_files = _resolve_from_dir(cfg, Path(args.overlay_dir), "overlay")
        if not args.base_version or not args.overlay_version:
            raise SystemExit("使用本地目录时必须同时给出 --base-version 与 --overlay-version，例如 1.530 与 4.1")
        base_meta = _local_meta(cfg, "base", args.base_version, Path(args.base_dir))
        overlay_meta = _local_meta(cfg, "overlay", args.overlay_version, Path(args.overlay_dir))
        base_meta["files"] = base_files
        overlay_meta["files"] = overlay_files
    elif need_fetch or not args.base_dir or not args.overlay_dir:
        if args.base_dir or args.overlay_dir:
            raise SystemExit("--base-dir 与 --overlay-dir 需要同时提供；否则请省略二者以从 GitHub 下载")
        cache = Path(args.cache_dir)
        base_meta = fetch_source(cfg, "base", cache, tag=args.base_tag or None)
        overlay_meta = fetch_source(cfg, "overlay", cache, tag=args.overlay_tag or None)
        base_files = base_meta["files"]
        overlay_files = overlay_meta["files"]
    else:
        raise SystemExit("需要 --base-dir/--overlay-dir，或允许从 GitHub 抓取 Release")
    return cfg, base_meta, overlay_meta, base_files, overlay_files


def cmd_overlay(args) -> int:
    cfg, base_meta, overlay_meta, base_files, overlay_files = _prepare(args, need_fetch=False)
    base_ver, overlay_ver = _resolve_versions(args, base_meta, overlay_meta)
    results = overlay_all(
        cfg,
        base_files,
        overlay_files,
        Path(args.out_dir),
        base_ver,
        overlay_ver,
        base_meta["repo"],
        base_meta["tag"],
        overlay_meta["repo"],
        overlay_meta["tag"],
    )
    for row in results:
        print(row["weight"], row["output"], row["size"])
    return 0


def cmd_verify(args) -> int:
    cfg, base_meta, overlay_meta, base_files, overlay_files = _prepare(args, need_fetch=False)
    base_ver, overlay_ver = _resolve_versions(args, base_meta, overlay_meta)
    version = compose_version(base_ver, overlay_ver, cfg.version_pattern)
    return verify_all(cfg, base_files, overlay_files, Path(args.out_dir), version)


def cmd_build(args) -> int:
    cfg, base_meta, overlay_meta, base_files, overlay_files = _prepare(args, need_fetch=True)
    base_ver, overlay_ver = _resolve_versions(args, base_meta, overlay_meta)
    version = compose_version(base_ver, overlay_ver, cfg.version_pattern)
    out_dir = Path(args.out_dir)
    results = overlay_all(
        cfg,
        base_files,
        overlay_files,
        out_dir,
        base_ver,
        overlay_ver,
        base_meta["repo"],
        base_meta["tag"],
        overlay_meta["repo"],
        overlay_meta["tag"],
    )
    ofl = _copy_ofl(cfg, out_dir)
    notes = out_dir / "RELEASE_NOTES.md"
    _write_release_notes(notes, cfg, version, base_meta, overlay_meta)
    rc = verify_all(cfg, base_files, overlay_files, out_dir, version)
    manifest_path = Path(args.manifest)
    if rc != 0:
        if manifest_path.is_file():
            manifest_path.unlink()
        print("校验失败，不会写出发布清单，不得发布。", file=sys.stderr)
        return rc
    payload = {
        "version": version,
        "family": cfg.family_name,
        "family_zh": cfg.family_name_zh,
        "base": base_meta,
        "overlay": overlay_meta,
        "outputs": {
            "fonts": [Path(r["output"]).name for r in results],
            "ofl": ofl.name,
            "intersections": [Path(r["intersection_file"]).name for r in results],
            "notes": notes.name,
            "dir": str(out_dir),
        },
        "sizes": {r["weight"]: r["size"] for r in results},
        "tool_version": tool_version,
        "verified": True,
    }
    write_manifest(manifest_path, payload)
    print("构建完成：%s  %s" % (cfg.family_name, version))
    print("输出目录", out_dir)
    return 0


def cmd_version(args) -> int:
    cfg = load_config(Path(args.config))
    base_tag = args.base_tag or None
    overlay_tag = args.overlay_tag or None
    if args.base_version and args.overlay_version and not base_tag and not overlay_tag:
        print(compose_version(args.base_version, args.overlay_version, cfg.version_pattern))
        return 0
    if args.base_version or args.overlay_version:
        raise SystemExit("使用 --base-version / --overlay-version 时须同时给出二者，且不要与 --base-tag / --overlay-tag 混用")
    base = resolve_source_version(cfg, "base", tag=base_tag)
    overlay = resolve_source_version(cfg, "overlay", tag=overlay_tag)
    version = compose_version(base["version"], overlay["version"], cfg.version_pattern)
    print("底本 %s  覆盖 %s" % (base["tag"], overlay["tag"]), file=sys.stderr)
    print(version)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ixgw",
        description="按 cmap 交集融合两款 OFL 字体，并校验后准备发布。",
    )
    parser.add_argument("--version", action="version", version="ixgw-tools %s" % tool_version)
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="从上游 GitHub 稳定 Release 下载字体资产")
    _add_common(p_fetch)
    p_fetch.set_defaults(func=cmd_fetch)

    p_overlay = sub.add_parser("overlay", help="按配置融合已准备好的 TTF")
    _add_common(p_overlay)
    p_overlay.set_defaults(func=cmd_overlay)

    p_verify = sub.add_parser("verify", help="校验融合输出（失败则返回非零）")
    _add_common(p_verify)
    p_verify.set_defaults(func=cmd_verify)

    p_build = sub.add_parser("build", help="下载（或使用本地目录）+ 融合 + 校验 + 写出清单与说明")
    _add_common(p_build)
    p_build.set_defaults(func=cmd_build)

    p_version = sub.add_parser("version", help="只解析将要发布的拼接版本号，不下载字体")
    p_version.add_argument("--config", default=str(DEFAULT_CONFIG), help="YAML 配置文件路径")
    p_version.add_argument("--base-tag", default=None, help="底本仓库的 Release tag，例如 v1.530；省略则取最新稳定版")
    p_version.add_argument("--overlay-tag", default=None, help="覆盖字体仓库的 Release tag，例如 v4.1；省略则取最新稳定版")
    p_version.add_argument("--base-version", default=None, help="直接指定底本版本号（须与 --overlay-version 同时给出，不查询上游）")
    p_version.add_argument("--overlay-version", default=None, help="直接指定覆盖字体版本号")
    p_version.set_defaults(func=cmd_version)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ConfigError, FetchError, FileNotFoundError, RuntimeError) as exc:
        print("错误：%s" % exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
