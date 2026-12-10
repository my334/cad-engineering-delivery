# 来源与使用范围

本项目以 MIT 许可证发布（见 [LICENSE](LICENSE)）。以下上游与依赖的许可证已于 2026-12-02 逐项核实：

## 上游参考（未复制其源码或文档原文）

- https://github.com/delancy827/cad-skills — MIT，Copyright (c) 2026 Delancy。本项目起步于对该仓库思路的参考，后经 AI 辅助大幅重写为独立实现。参考多后端分流、图层和标注规范、L1–L4 证据分层、迭代熔断。原版基线固定于 6051169eb3cd39a6539d823261b8519f718828ed，该提交的 LICENSE 已核实为 MIT。未复制原版大段示例源码；2026-12-02 对基线两个 SKILL.md 与本仓库全部文本做逐行与 40 字符窗口比对，无原文重合；2026-12-04 复核上游示例脚本与本仓库全部脚本，同样零代码重合。
- https://github.com/Haruhi764/OmniCAD-Skill — MIT，Copyright (c) 2026 OmniCAD-Skill contributors（2026-12-02 核实）。本仓库仅在 `references/drafting.md` 中以自有文字描述调用其上游命令（`python -m omnicad...`）的工作流并附上游链接，未复制其 SKILL.md 原文（同上比对无重合），未捆绑其 Python 包。
- https://github.com/tangency-labs/solidcraft — MIT / Apache-2.0 双许可（另有品牌素材许可 LICENSE-BRAND，本仓库未使用其品牌素材；2026-12-02 核实）。本仓库仅引用其 MCP / solidcraft-cli 作为可选本地后端并附上游链接，未复制其代码，未捆绑其二进制。

## 运行依赖（独立安装，本仓库不捆绑、不再分发）

- ezdxf — MIT（mozman/ezdxf）。本仓库唯一的必选第三方 Python 依赖，3.2 RC2 按 ezdxf 1.4.5 验证。
- CadQuery — Apache License 2.0。仅出现在 `assets/two-hole-plate.py.tmpl` 生成的示例源码中，由使用者自行安装运行。
- OpenSCAD — GPL-2.0（应用程序本身）。本仓库仅由自有模板生成 `.scad` 文本并探测本机是否存在 `openscad` 命令，不分发 OpenSCAD 本体；生成的设计源文件归使用者所有。
- 桌面 CAD（AutoCAD、ODA File Converter、FreeCAD 等）仅在 `scripts/capabilities.py` 中做命令存在性探测，实际使用须使用者自备授权环境。

## 其他

- v3 为 v2 的局部验收器迭代，保留既有绘图配方。
- `assets/icon.svg` 为技能界面图标。

3.2 RC1 uses ezdxf 1.4.5 native geometry and stored dimension graphics. The checks and order-entry code in this revision were written for this project. The independent source register and verification matrix follow the engineering concepts described in https://strictdoc.readthedocs.io/en/stable/ and https://www.nasa.gov/reference/system-engineering-handbook-appendix/. Exact-count checks draw on the distinction between applicability and requirements in https://github.com/buildingSMART/IDS. This DXF feature schema is project-specific; it does not import or execute StrictDoc or IFC IDS.

## 3.6 RC1 参考图工作流

PDF 取证、分题绘制与检查、示例和回归用例整合自用户提供并在本次工作区迭代的 reference-dxf-drafting 0.2.1。轻量包保留题面来源和摘要。制作 PNG 预览与字体回退使用独立安装的 PyMuPDF、fontTools、Pillow，具体发行条款随各依赖提供。
