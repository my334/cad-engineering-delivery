# cad-engineering-delivery

一个 Skill 完成参考图复绘、参数订单建图和工程验收。当前版本 **3.8.0**。从 Skill 宿主加载本目录的 SKILL.md。运行统一出图入口使用 Python 3.11+ 和 requirements.txt 中的依赖。

## 3.8.0 自动准备依赖

使用 Skill 时由 Agent 运行下列入口。已内置 best-cad-mcp v1.8.0-rc.1 的 CADPlan 和原生适配器所需源码。无需克隆配套仓库。`check` 只使用 Python 标准库启动自检。`plan` 和 `draft` 检查现有依赖，缺少时在独立环境按 SHA-256 安装，支持缓存复用和本地 wheel 目录。

```sh
python scripts/agent.py check
python scripts/agent.py plan --source assets/rounded-mount/order.json --output mount.cadplan.json
python scripts/agent.py draft assets/rounded-mount/order.json mount --pdf A3 2:1
```

详见[自动准备与实测范围](references/agent-runtime.md)和[原生 DWG](references/native-dwg.md)。本版不修改客户端 MCP 配置。原生 DWG 仍需可连接的 Windows AutoCAD。

## 3.7.0 使用与验收

升级内容包括带圆弧的可编辑外框、线型与线段组、旋转孔阵列、凹多边形净距、扫描图多点校准、标注干涉预警、定比例 PDF 和等厚通孔板 STEP。字段与限制见[精度与交付](references/precision.md)，实测范围见[版本验收](references/acceptance-3.7.md)。

```sh
python -m pip install -r requirements.txt
python scripts/draft.py assets/public-drawings/uno.json uno-v1 --pdf A4 2:1 --caption "UNO Rev3e" "Board outline and mounting holes"
python scripts/draft.py assets/rounded-mount/order.json mount-v1 --freecad --step-thickness 5 --pdf A3 2:1
```

第二份示例的 5 mm 是演示输入。--freecad 需要 FreeCADCmd，--step-thickness 需要可选的 CadQuery 2.7.0。基础 DXF 和 PDF 沿用 requirements.txt。没有原件时仍能测试公开样本，报告保留摘要未核实的提示。外部样本为选定几何，不作生产放行依据。

## 3.6.1 发布说明

土建侧投影样例按源图逐段核对 37 段实线与虚线，连同剖切区和填充共 44 项。正式回归包含单独删去俯视图 37 mm 台阶边的错图。新增第一题 A2 图框、标题栏、1:1 合图和第四题四窗定位样例。参考图作业可用 `--reference-document` 核对手头原件的 SHA-256。解压即可运行随包样例，命令及各题范围见[土建试题样例](references/civil-exam.md)。

## 3.6.0 发布说明

新增按原图核对门窗标记的可选验收。独立清单按图号、类别和原图像素位置登记每个开口。统一出图入口从保存后的 DXF 读取标记，与清单一对一匹配，将漏项、多项和未决问题写入报告。随包的自制小平面图可直接复跑。[门窗原图核对、样例命令及适用范围](references/opening-review.md)

原有订单、参考图作业、工程基线、CADPlan、DWG 适配器命令和依赖沿用 RC2。普通出图报告新增 opening_review 状态。Windows AutoCAD 原生 DWG 保存重开仍待实机验证。[原生 DWG 实测步骤](references/native-dwg.md)

## 3.6 RC2 验收更新

普通订单的 report.json 记录逐项量测及需求 ID。参考图可登记每幅视图的可见边、材料填充和仍待独立确认的项目；交付报告分别记录成图状态、待审项和基线验收。双孔板、孔组和跨视图规则直接检查总长、宽度、中心距或分布圆直径。已知错图及干净对照收录在测试包。

```sh
python -m unittest discover -s tests
python tests/test_geometry.py
python tests/test_service.py
python scripts/capabilities.py --smoke-dxf
```

最后一条命令使用可选的 FreeCAD 控制台重开随包夹具，输出三个孔的中心和直径。原生 DWG 需另行在 Windows AutoCAD 上验证。外部机械图测试从 Raspberry Pi Zero 安装尺寸生成 DXF，由 FreeCAD 复测板框、圆角和孔阵列。[官方尺寸图](https://datasheets.raspberrypi.com/rpizero/raspberry-pi-zero-mechanical-drawing.pdf)

## 从参考图或订单出图

从仓库根目录执行。第二、三条命令分别重建建筑侧剖面和机械安装板，每次指定新的输出目录。

```sh
python -m pip install -r requirements.txt
python scripts/draft.py examples/side-projection section-v1
python scripts/draft.py assets/rounded-mount/order.json plate-v1
```

在输出目录打开 drawing.dxf 和 preview.png。report.json 记录生成路线、成品摘要、实际检查与预览字体。参考图流程支持旋转页裁取、剖面材料区、文字锚点和左右镜像检查。编写新题脚本及 spec.json 时，参见[参考图制图](references/reference-drafting.md)。

## 发布前在同一份 DXF 上做独立工程验收

下面命令使用随包夹具的原始设计、冻结基线和预存摘要。实际项目使用对应设计修订的独立摘要。若基线绑定了原件，传入对应的 --document。

```sh
python scripts/draft.py assets/engineering-example/order.json fixture-v1 --baseline assets/engineering-example/baseline.json --baseline-sha256 2ec9238a997fd60df2d0bd03c67285f798ea65f83bc2aa1ff7e99e96ca8f4030 --document assets/engineering-example/design.txt --bindings assets/engineering-example/bindings.json
```

对分题脚本使用相同参数，把位置参数中的订单文件改为本题作业目录，并追加 `--source 源需求清单`。两条路线都调用 deliver.py 的同一个验收实现。report.json 的 engineering 字段保留基线摘要、每项判定、工程状态及被测 DXF 的摘要。未提供契约时该字段为 null。发现超差、基线不匹配或待审项时停止发布，在同级失败报告中保留原因。已有 DXF 可继续单独运行 deliver.py，其退出码和逐项报告接口沿用之前的约定。[工程证据说明](references/engineering.md)

## 3.5 RC1 更新说明

新增可选的 [AutoCAD 原生 DWG 适配器原型](references/native-dwg.md)。结构化订单可以生成可预演的 CADPlan，保留精确圆弧、投影尺寸、订单单位和逐项约束。Windows AutoCAD 的生成和回读仍待实机验证。

## 3.4 RC1 更新说明

本版汇总了公开版 3.2 RC2 之后的绘图和验收改进。

| 功能 | 使用方式与变化 |
|---|---|
| 可编辑二维轮廓 | 根据外形尺寸、圆角半径、槽的端到端长度和宽度、孔数、孔径及分布圆直径，生成闭合多段线、精确圆弧和原生圆。也可按顶点绘制带缺口的直边轮廓。 |
| 尺寸跟随特征取值 | 自动计算槽长、槽宽与外形尺寸的标注挂点和方向。水平、竖直尺寸支持反向输入两个锚点，短尺寸可将箭头放在外侧。 |
| 按订单核对材料净距 | 只有订单列出 `cut-clearance` 才检查指定切口相互之间及到板边的净距。阈值取自该订单的 `minimum`。示例中的 6 mm 只用于该样件。 |
| 成图复核 | 重开 DXF 后核对实际轮廓、孔位、标注文字位置、箭头和界线。普通嵌套块中的圆孔按实际放置位置量取。整图清点模式可发现指定范围之外多画的实体。 |
| 大图验收 | 对孔阵列用空间分桶匹配，对凸填充按凸包顶点顺序核对，减少大图中的重复几何比较。 |

在同一组 32 个线性尺寸用例上，3.3 RC1 首稿通过 12 个，3.4 RC1 通过 32 个。另有 32 份预先封存的二维参数订单，用 GDAL/OGR 和原始 DXF 实体标签独立评分，新版 32 份均一次生成并通过；3.3 RC1 对这组新增特征均返回不支持。这些结果覆盖所测的二维 DXF 任务。

带尺寸的缺口板和圆角安装板均附有原始规格、示例订单和可复跑命令。[缺口双孔板](assets/notched-profile/commands.txt) · [圆角安装板](assets/rounded-mount/commands.txt) · [二维特征参数](references/curved-profiles.md)

## 结构

- `SKILL.md` — 技能入口与交付流程
- `references/` — 工程交付、二维绘制、三维建模、参数化打印、双孔板配方、按订单验收、局部验收
- `scripts/` — 交付、绘制、几何核对与验收脚本（Python）
- `tests/` — 单元测试
- `assets/` — 示例工程文件与模板

## 运行依赖

- Python 3.11+，`ezdxf`（离线验证使用 ezdxf 1.4.5）
- 可选后端：CadQuery、OpenSCAD、桌面 CAD（按任务需要，见 `references/`）

需要从结构化订单新建原生 DWG 时，使用[可选 CADPlan 适配器原型](references/native-dwg.md)。默认命令继续生成 DXF。原型提供离线计划预演、Windows AutoCAD 实测命令和重开成品后的独立验收。

## 测试

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests
```

## 后端与性能复验

[可选后端对照](references/backends.md)列出 22 个上游、核对版本和原生交付的验收条件。验收器仅在实际回读图纸的工作进程中加载 ezdxf。孔阵列使用空间分桶；凸填充边界与凸包按顶点顺序核对。

以下命令使用同一份保存后的 DXF、独立订单、冻结基线和绑定，交替运行两个版本的完整交付入口，比较报告证据并输出耗时中位数。基准默认放宽两边的工作进程超时，以便旧版也能跑完大图。

```bash
git worktree add --detach ../cad-baseline 55a05b1
python tests/benchmark_delivery.py ../cad-baseline . --vertices 26000 --runs 3
python tests/benchmark_delivery.py ../cad-baseline . --holes 2400 --vertices 0 --runs 3
```

## 来源

上游参考与使用范围见 [ATTRIBUTION.md](ATTRIBUTION.md)。

## 许可证

MIT，见 [LICENSE](LICENSE)。上游参考与运行依赖的许可证核实结果见 [ATTRIBUTION.md](ATTRIBUTION.md)。
