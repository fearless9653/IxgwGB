# 融合规则

规则写在仓库根目录的 [config.yaml](../config.yaml)。本地字体目录通过命令行参数传入，不写入配置文件。

- 只输出 Light / Regular / Medium 三个静态比例宽字重。
- 只替换 cmap 交集（含西文标点与交集内的 PUA）；不补覆盖字体独有码位，不拷贝其独有私用区字形。
- Inter 的轮廓和水平度量按 unitsPerEm 缩放到底本 UPM 后写入；保留文楷的行高、垂直度量和 UVS。
- 不迁移 Inter 的 kern / calt / 斜体 / 可变轴 / hinting。
- 不替换汉字、谚文、中文全角标点（它们通常不在交集内）。
- 新字形名称默认前缀为 `ix.`。

家族名、字重、上游仓库、资产匹配、缩放、保留名校验、版权与版本拼接都在配置里。菜单家族名为 `IXGW GB`，PostScript 与输出文件名使用无空格的 `IXGWGB`。

## 版本号

对外版本号拼接两个上游稳定 GitHub Release 的版本，用横杠连接，并去掉 tag 上的 `v` 前缀。例如底本 `v1.530`、覆盖 `v4.1`，得到 `1.530-4.1`。name 表 nameID 5 写为 `Version 1.530-4.1`，GitHub Release 的 tag 也用这个字符串。

`head.fontRevision` 只能存放 16.16 定点数，无法写入带横杠的版本，默认取底本版本（如 1.530）。完整拼接版本以 name 表为准。

只跟随稳定 Release：排除 draft、prerelease，以及 tag 中带 rc、pre、alpha、beta、nightly、snapshot 的版本。不跟踪源码 HEAD。
