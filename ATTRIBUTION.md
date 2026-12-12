# 来源与使用范围

本项目以 MIT 许可证发布（见 [LICENSE](LICENSE)）。以下上游与依赖的许可证已于 2026-12-02 逐项核实：

## 上游参考（未复制其源码或文档原文）

- https://github.com/delancy827/cad-skills — MIT，Copyright (c) 2026 Delancy。本项目起步于对该仓库思路的参考，后经 AI 辅助大幅重写为独立实现。参考多后端分流、图层和标注规范、L1–L4 证据分层、迭代熔断。原版基线固定于 6051169eb3cd39a6539d823261b8519f718828ed，该提交的 LICENSE 已核实为 MIT。未复制原版大段示例源码；2026-12-02 对基线两个 SKILL.md 与本仓库全部文本做逐行与 40 字符窗口比对，无原文重合；2026-12-04 复核上游示例脚本与本仓库全部脚本，同样零代码重合。
- https://github.com/Haruhi764/OmniCAD-Skill — MIT，Copyright (c) 2026 OmniCAD-Skill contributors（2026-12-02 核实）。本仓库仅在 `references/drafting.md` 中以自有文字描述调用其上游命令（`python -m omnicad...`）的工作流并附上游链接，未复制其 SKILL.md 原文（同上比对无重合），未捆绑其 Python 包。
- https://github.com/tangency-labs/solidcraft — MIT / Apache-2.0 双许可（另有品牌素材许可 LICENSE-BRAND，本仓库未使用其品牌素材；2026-12-02 核实）。本仓库仅引用其 MCP / solidcraft-cli 作为可选本地后端并附上游链接，未复制其代码，未捆绑其二进制。

## 3.8.0 随包运行代码

`assets/companion/cadplan-runtime.zip` 可用标准 ZIP 工具查看，内含以下原始文件和相应许可证。文件保持上游字节，重新组织 ZIP 目录以支持 Python 直接加载。

- [my334/best-cad-mcp v1.8.0-rc.1](https://github.com/my334/best-cad-mcp/tree/689f7bae111562e657c7cd2991863bd36f9eb0ff) 的 `src/**/*.py`，不含 `server.py` 和 `doctor.py`。MIT，Copyright (c) 2026 LokmenoWer。[许可证](assets/companion/LICENSE-best-cad-mcp.txt)。
- [typing_extensions 4.16.0](https://pypi.org/project/typing-extensions/4.16.0/) 的 `typing_extensions.py`，原始 wheel 的 SHA-256 见 `core.lock`。[PSF 许可及相关声明](assets/companion/LICENSE-typing_extensions.txt)。

## 另行安装的运行依赖

- ezdxf — MIT（mozman/ezdxf）。用于 DXF 读写，3.6.0 按 ezdxf 1.4.5 验证。统一出图依赖列在 requirements.txt 中。
- CadQuery — Apache License 2.0。用于等厚板 STEP 和双孔板示例，需另行安装。
- OpenSCAD — GPL-2.0（应用程序本身）。本仓库仅由自有模板生成 `.scad` 文本并探测本机是否存在 `openscad` 命令，不分发 OpenSCAD 本体；生成的设计源文件归使用者所有。
- 桌面 CAD（AutoCAD、ODA File Converter、FreeCAD 等）按后端执行探测、可选读回或原生执行，实际使用须使用者自备对应环境。

## 其他

- v3 为 v2 的局部验收器迭代，保留既有绘图配方。
- `assets/icon.svg` 为技能界面图标。

3.2 RC1 uses ezdxf 1.4.5 native geometry and stored dimension graphics. The checks and order-entry code in this revision were written for this project. The independent source register and verification matrix follow the engineering concepts described in https://strictdoc.readthedocs.io/en/stable/ and https://www.nasa.gov/reference/system-engineering-handbook-appendix/. Exact-count checks draw on the distinction between applicability and requirements in https://github.com/buildingSMART/IDS. This DXF feature schema is project-specific; it does not import or execute StrictDoc or IFC IDS.

## 3.6 RC1 参考图工作流

PDF 取证、分题绘制与检查、示例和回归用例整合自用户提供并在本次工作区迭代的 reference-dxf-drafting 0.2.1。轻量包保留题面来源和摘要。制作 PNG 预览与字体回退使用独立安装的 PyMuPDF、fontTools、Pillow，具体发行条款随各依赖提供。

## 3.6 RC2 独立验证资料

- Raspberry Pi 发布的 **Raspberry Pi Zero** 机械图，图号 RPI-ZERO-V1_2，2015-09-23。测试使用板框和安装孔标注，原图版权归 Raspberry Pi。随包保存尺寸转录和原文摘要。[尺寸图](https://datasheets.raspberrypi.com/rpizero/raspberry-pi-zero-mechanical-drawing.pdf)
- ezdxf 官方文档与 1.4.5 安装源码用于核对图案线定义、缩放与旋转、图块变换、阵列和裁剪范围。[HATCH](https://ezdxf.readthedocs.io/en/stable/dxfentities/hatch.html) · [INSERT](https://ezdxf.readthedocs.io/en/stable/blocks/insert.html)
- GDAL DXF 驱动文档说明曲线和块的转换语义。独立的解析圆半径量测使用 FreeCAD 的 DXF 导入器读取成品。[GDAL DXF](https://gdal.org/en/stable/drivers/vector/dxf.html)

## 3.6.0 门窗回归

assets/opening-review 是本项目自制的示意平面图、订单和人工核对清单。另行使用 CubiCasa Oy 的三张建筑平面图做外部复验。公开数据集由原作者按其许可提供，版本包只包含自制门窗样例。[CubiCasa5K](https://zenodo.org/records/2613548)

## 3.6.1 土建试题样例

新增的图框、投影逐边依据和四窗定位样例来自用户提供的《土建与建筑类一级试题》。examples/exam-windows/source.png 为第 3 页的局部裁图，随附用于复核登记坐标。试题图文权利归原权利人，原 PDF 摘要和样例的运行方式见[土建试题样例](references/civil-exam.md)。

## 3.7.0 公开尺寸样本

- [Arduino UNO R3](https://docs.arduino.cc/hardware/uno-rev3/) 的 [CAD 原件](https://docs.arduino.cc/static/6bb7a3ca51ebee82a252f60c0b418787/A000066-cad-files.zip) 与 [A000066 手册第 11 页](https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf)。Arduino 的硬件设计依原包授权 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。assets/public-drawings/uno.json 及其衍生样图按同一许可提供。改动包括提取 UNO-TH_Rev3e.brd 第 20 层外形、安装孔，转换弧段表示和增加核对尺寸，不含电路和元件。
- [Raspberry Pi Camera Module 3 Standard 机械图](https://datasheets.raspberrypi.com/camera/camera-module-3-standard-mechanical-drawing.pdf)。转录安装孔和镜头模块定位尺寸。原图权利归 Raspberry Pi。
- [Pololu 1084 支架](https://www.pololu.com/file/0J764/1084-bracket-dimensions.pdf) 2014-05-30 版，以及 [Changzhou Songyang SY42STH47-1206A](https://www.pololu.com/file/0J685/SY42STH47-1206A.pdf) 尺寸资料。提取部分标注值用于测试，原图权利归各自权利人。
- 四个订单保留原始文件 URL 和 SHA-256。未随包分发厂商 PDF、布板原件、字体包或第三方执行程序。示例不代表原厂审定。
