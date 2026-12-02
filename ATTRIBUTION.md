# 来源与使用范围
- https://github.com/delancy827/cad-skills — MIT（仓库标示）；参考多后端分流、图层和标注规范、L1–L4 证据分层、迭代熔断。原版基线固定于 6051169eb3cd39a6539d823261b8519f718828ed，11 个已跟踪文件均已取全。未复制原版大段示例源码。
- https://github.com/Haruhi764/OmniCAD-Skill 和 https://github.com/tangency-labs/solidcraft — v2 遗留参考路径；本轮未完整核查这些仓库许可证或运行后端，未复制新增上游代码。正式发行前核实依赖许可证。
- v3 为 v2 的局部验收器迭代，保留既有绘图配方。ezdxf、CadQuery、OpenSCAD 为独立运行依赖。

3.2 RC1 uses ezdxf 1.4.5 native geometry and stored dimension graphics. The checks and order-entry code in this revision were written for this project. The independent source register and verification matrix follow the engineering concepts described in https://strictdoc.readthedocs.io/en/stable/ and https://www.nasa.gov/reference/system-engineering-handbook-appendix/ . Exact-count checks draw on the distinction between applicability and requirements in https://github.com/buildingSMART/IDS . This DXF feature schema is project-specific; it does not import or execute StrictDoc or IFC IDS.
