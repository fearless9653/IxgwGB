# 本地运行与工作流

## 依赖

- Python 3.12+
- fonttools、PyYAML，见仓库根目录的 [requirements.txt](../requirements.txt)

```bash
python -m pip install -r requirements.txt
```

## 本地构建

准备上游 TTF，通过参数传入目录。源字体与融合成品不纳入版本库。输出默认写入已被忽略的 `build/out/`。在仓库根目录执行：

```bash
python -m ixgw build --config config.yaml \
  --base-dir <文楷 TTF 目录> \
  --overlay-dir <Inter extras/ttf 目录> \
  --base-version 1.530 \
  --overlay-version 4.1 \
  --out-dir build/out
```

也可分步执行 `overlay` 与 `verify`。从其他目录启动时，可使用 `python scripts/ixgw.py build ...`。默认读取仓库根目录的 `config.yaml`。

使用本地目录时必须同时给出 `--base-version` 与 `--overlay-version`（跟随上游 Release 标签，而非字体内部修订号）。不指定本地目录时，会按配置下载最新稳定 Release，并缓存到 `build/cache/`。

`python -m ixgw version` 只查询上游 Release 元数据（或直接使用 `--base-version` 与 `--overlay-version`），打印去掉 `v` 前缀后按配置规则拼接的版本号，不下载字体。可加 `--base-tag` / `--overlay-tag` 指定两端；都省略则取各自最新稳定版。

默认文件名：

- 底本：`LXGWWenKaiGB-{Light,Regular,Medium}.ttf`（不要用 Mono）
- 覆盖：`Inter-{Light,Regular,Medium}.ttf`（不要用 InterDisplay 或斜体）
- 输出：`IXGWGB-{Light,Regular,Medium}.ttf`

成功后，`build/out/` 中会生成三个 TTF、`OFL.txt`、`intersection-*.txt` 和 `RELEASE_NOTES.md`。校验失败返回非零退出码，不会写出发布清单，不得发布。

## 工作流

[`.github/workflows/release.yml`](../.github/workflows/release.yml) 每天 01:17 UTC（09:17 Asia/Shanghai）运行，也可用 `workflow_dispatch` 手动指定 `base_tag` / `overlay_tag`，或留空以使用最新稳定版。定时任务只在默认分支上运行。公开仓库若连续 60 天没有仓库活动，定时任务可能被静默禁用（手动触发一般仍可用，需重新启用定时工作流）。

工作流先运行 `python -m ixgw version`，按指定 tag 或上游最新稳定 Release 取得两端版本，去掉 `v` 前缀后拼成对外版本号（如 `1.530-4.1`），再用 `gh release view` 查询本仓库是否已有同名 Release。若已存在，则跳过下载、融合、校验和发布，并以成功结束。查询失败（鉴权、网络或限流等）时工作流失败，不会当成「没有这个版本」。若不存在，再下载上游资产并融合、校验；校验通过后发布。发布前会再查一次，避免与并发运行冲突。下载失败、资产结构与配置不符或校验失败时失败退出，不会发布。

附件为三个 TTF、`OFL.txt` 和各字重交集清单。说明中写明上游版本、来源链接，并标明这是非官方衍生字体。权限仅 `contents: write`。

文楷使用 `LXGWWenKaiGB-{Light,Regular,Medium}.ttf`（排除 Mono）；Inter 使用官方 zip 中的 `extras/ttf/Inter-{weight}.ttf`（排除 Display / 斜体）。上游若改打包方式，应更新 `config.yaml` 中的 `release.assets`。

## 仓库不含字体文件

源字体与成品已由 `.gitignore` 排除，可从 GitHub Release 获取，或按上文本地生成。
