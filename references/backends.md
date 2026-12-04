# 按交付物选择可选后端

2026-12-04 逐一核对上游地址和 Git HEAD。选择一个能生成所需原生格式的后端，再交给独立验收步骤。现有 DXF 验收器只读取其规则支持的实体。下表链接固定到核对的提交，ezdxf 的本机运行版本单独列出。

| 用途 | 上游与核对版本 | 验证深度 | 采用条件与回读办法 |
|---|---|---|---|
| SolidWorks 建模 | [alisamsam/Solidworks-MCP · ee8f42a1](https://github.com/alisamsam/Solidworks-MCP/tree/ee8f42a1a919af5e0fa8d1dcd24270c9983ce027) | 宿主待测 | Windows + SolidWorks；清单列出草图、拉伸和切除。保存 SLDPRT 后改一个草图尺寸、重建并回读。 |
| SolidWorks 出图 | [haunchen/solidworks-mcp · bded2cb3](https://github.com/haunchen/solidworks-mcp/tree/bded2cb316f3b659d891dac27ae82cbb8cc14ed3) | 宿主待测 | 以 SolidWorks 2021 COM 为目标，可建对齐三视图、顶层 BOM、SLDDRW 和 PDF。自动生成爆炸装配图仍缺本次证据。 |
| 工程计算参考 | [Soljourner/claude-engineering-skills · 1c3340ba](https://github.com/Soljourner/claude-engineering-skills/tree/1c3340ba171b475fb0ecd7b1699e41dac6acd986) | 文档核对 | 当前 README 自述 100 多个 Skill，可按题选计算方法，交付时保留单位、假设和独立算例。 |
| Ansys MAPDL | [ansys/pymapdl-mcp · 84ea0807](https://github.com/ansys/pymapdl-mcp/tree/84ea08077cfbf0eab498037187b7c6ca864b21de) | 宿主待测 | Ansys 官方桥接，可启动或连接 MAPDL。新算例需记录求解器、材料、载荷、网格与结果。 |
| 多求解器索引 | [Cai-aa/CAE-Agent-Hub · 09438b7c](https://github.com/Cai-aa/CAE-Agent-Hub/tree/09438b7cbf71626d51d5e05b006ac23ede3659ec) | 文档核对 | 按子项目选择求解器；根许可覆盖的材料商用须另获书面许可。回放示例与本单重新求解应分别记录。 |
| SketchUp | [mhyrr/sketchup-mcp · aa096f04](https://github.com/mhyrr/sketchup-mcp/tree/aa096f04d3d7b22a70860368f2b576343feac405) | 宿主待测 | 原帖漏了所有者后的斜杠。Ruby 桥支持 eval_ruby；分组由建模操作显式完成。保存 SKP 后逐组改尺寸、复查组件实例。 |
| Rhino / Grasshopper | [mcneel/RhinoAI · abfbd9c5](https://github.com/mcneel/RhinoAI/tree/abfbd9c54bd8444d605affc6d46c16c06a66f850) | 宿主待测 | McNeel 的 RhinoAI 为当前入口。可建立 GH 定义；保存 3DM/GH、变更一个滑块、重算并核对输出。 |
| Revit | [oakplank/RevitMCP · 32c9ae80](https://github.com/oakplank/RevitMCP/tree/32c9ae80f691dffca644ebc70217ec70f8cdf0fc) | 宿主待测 | 需要 Revit、pyRevit 和打开的项目。回读 RVT 中指定构件的类别、族和参数。 |
| AutoCAD / 无桌面 DXF | [U-C4N/Autocad-MCP · 6f6a5382](https://github.com/U-C4N/Autocad-MCP/tree/6f6a538255ca9f885232e845ac32f10b4433fe3e) | MCP 实跑 | 固定提交启用 ezdxf 后端。stdio 列出 253 项工具；建图、建层、画圆、保存 DXF 后由本项目回读。原生 DWG 另验。 |
| 中望 / 浩辰 / AutoCAD | [Porta048/AutoCad-MCP · ea45dd80](https://github.com/Porta048/AutoCad-MCP/tree/ea45dd8069be8b482a70561c5aacdc51576aa859) | 宿主待测 | README 和配置列出 ZWCAD、GCAD、AUTOCAD。按客户使用的 Windows CAD、版本和模板验证 DWG 保存、重开、打印。 |
| ezdxf | [mozman/ezdxf · 05e31ac9](https://github.com/mozman/ezdxf/tree/05e31ac97b297ed9295625bf67dea70e40b7e68f) | 本项目实跑 | 本项目用 1.4.5 读写 DXF。DWG 需要另配转换或目标 CAD。图层、线宽、打印样式取自项目采用的标准及修订。 |
| 嘉立创 EDA 专业版 | [VLab-Software/easyeda_mcp · bf8a1e73](https://github.com/VLab-Software/easyeda_mcp/tree/bf8a1e7303933dde83819645aa87090431e763ee) | 宿主待测 | 需要专业版扩展桥；上游声明可做 ERC/DRC 和 Gerber 导出。留原生工程、规则集、未连网清单和制造输出。 |
| KiCad MCP | [mixelpixx/KiCAD-MCP-Server · cae7cc75](https://github.com/mixelpixx/KiCAD-MCP-Server/tree/cae7cc754369237b23c4ed62fd338a94b3bb0aea) | 文档核对 | 连 KiCad 编辑器与 PCB 工作流。上游 README 也介绍后继产品，核对所用版本的工具列表，单独验收布线和 DRC。 |
| KiCad / Freerouting | [nobkat/auto-pcb-skill · 203b4d32](https://github.com/nobkat/auto-pcb-skill/tree/203b4d32f1ad74f0d2046530431bcb9db47a2eef) | 局部实跑 | 四层空板轮廓实测其图层选择脚本和 KiCad 10.0.8，导出 11 个 Gerber 并运行 DRC。未实跑元件布线、采购或实时库存；上游也提示库存 API 可不准。 |
| Altium 库 | [embedded-society/altium-designer-mcp · 2f042cf2](https://github.com/embedded-society/altium-designer-mcp/tree/2f042cf26c90d64c2b98eb4da96363ac604f20e5) | 文档核对 | 可创建和修改 PcbLib/SchLib。对照器件资料核对焊盘尺寸、封装方向、引脚编号。 |
| LTspice / ngspice | [Cognitohazard/ltspice-mcp · cdcb71d7](https://github.com/Cognitohazard/ltspice-mcp/tree/cdcb71d775a52941ddfecd19d28e3eabd90e2714) | 宿主待测 | 上游标记开发中；可运行电路仿真，需相应求解器。保留网表、模型版本和工作点或波形。 |
| Photoshop 组版 | [alisaitteke/photoshop-mcp · d68a74f3](https://github.com/alisaitteke/photoshop-mcp/tree/d68a74f33d8f3e4e95f28499e1b1258d2073c5af) | 宿主待测 | 上游列出 118 个工具；recipe 可作为一次撤销。要求 PSD 时需重开确认图层、文字和链接资源可用。 |
| Photoshop 脚本 | [loonghao/photoshop-python-api-mcp-server · 058c11ee](https://github.com/loonghao/photoshop-python-api-mcp-server/tree/058c11ee6954c2049609d0a820fa728567b42308) | 宿主待测 | 支持 Photoshop Python API 和 JavaScript 等自动化。用目标 Photoshop 版本核对脚本运行与 PSD 回读。 |
| draw.io 框图 | [jgraph/drawio-mcp · fe1245e9](https://github.com/jgraph/drawio-mcp/tree/fe1245e9bfd3c6ee05e0b480e5eebe3deaa226ac) | MCP 实跑 | stdio 调用 open_drawio_xml，从返回的编辑器 URL 解包，验证图中独立 mxCell 节点和文字。此调用返回 URL；要求 .drawio 时还须保存文件并重开。 |
| MATLAB | [matlab/matlab-mcp-server · b12134ef](https://github.com/matlab/matlab-mcp-server/tree/b12134ef93240ac3fbfba1f46c74ac95d7015ff8) | 宿主待测 | MathWorks 官方接口。需适用的 MATLAB 安装及许可，核对 .m 输入、依赖工具箱和复算结果。 |
| Unity | [CoplayDev/unity-mcp · 19b66ece](https://github.com/CoplayDev/unity-mcp/tree/19b66ecef4ac3a9be22a7a62ea21accb975c39e7) | 宿主待测 | Coplay 的 Unity 编辑器桥；适合场景和资源自动化。交付时验证工程打开、资源引用与目标平台构建。 |
| Overleaf | [ghostiee-11/overleaf-mcp · 6132f6e7](https://github.com/ghostiee-11/overleaf-mcp/tree/6132f6e7fd8bac635e73fce8975f6ea033ebd41f) | 账号待测 | 支持 LaTeX 编译与双向同步；另有 ZIP 流程。保留 .tex、图、文献和编译日志。 |

## DXF 后端的最小接入样例

1. 在上游环境把 `AUTOCAD_MCP_BACKEND` 设为 `ezdxf`，把 `ALLOWED_PATHS` 指向本次工作的目录。用 MCP 客户端启动上游 `server.py`。先确认列出的工具；搜索模式下可按名查找。
2. 对一份以毫米为单位、孔心为 (4, 6)、孔径为 4 的演示订单，调用 `drawing_new`，用 `layer_create` 建立 HOLES 层，用 `entity_create_circle` 指定 cx=4、cy=6、radius=2、layer=HOLES，用 `drawing_save_as` 保存新 DXF。
3. 从保存的文件回读。此次实测得到一个可见的 CIRCLE，孔心 [4, 6]、直径 4、余孔 0。正式订单使用其独立冻结的数值和单位，按 [工程交付复核](engineering.md) 运行完整入口。这个样例只覆盖二维圆孔。
4. DWG、SLDPRT、SKP 等原生交付要在目标宿主另行改参、保存并重开，记录版本、单位、实体或分组身份及测量值。MCP 自报成功或预览图只能作为辅助记录。
