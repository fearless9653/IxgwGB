# IxgwGB

IXGW GB 是一款非官方衍生字体：把 [Inter](https://github.com/rsms/inter) 的静态比例宽字形，按 cmap 交集覆盖进 [霞鹜文楷 GB](https://github.com/lxgw/LxgwWenkaiGB)。只提供 Light、Regular、Medium。默认迁入西文 kern，并提供可开关的 tnum / case / zero（斜杠零不默认烘焙）。与上游原作者无关。

本仓库由维护者自行维护，不接受外部贡献（不接受 PR / 不接受贡献代码）。

配置在仓库根目录的 [config.yaml](config.yaml)。源字体与融合成品不进入版本库；GitHub Actions 在校验通过后发布 Release。

对外版本号拼接两个上游稳定 Release 的版本，并去掉 tag 的 `v` 前缀，例如 `1.530-4.1`。

本地构建需先安装 [requirements.txt](requirements.txt) 中的依赖。源字体目录通过参数传入，字体文件不纳入版本库：

```bash
python -m ixgw build --base-dir <文楷 TTF 目录> --overlay-dir <Inter extras/ttf 目录> --base-version 1.530 --overlay-version 4.1
```

两款源字体均为 SIL OFL 1.1，允许使用、修改与再分发，包括合并为衍生字体。再分发时须遵守 [docs/licensing.md](docs/licensing.md) 中的约定；完整许可文本见 [OFL.txt](OFL.txt)。

- [许可说明](docs/licensing.md)
- [本地运行与工作流](docs/usage.md)
- [融合规则](docs/overlay.md)
