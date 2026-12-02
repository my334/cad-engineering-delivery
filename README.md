# cad-engineering-delivery

CAD 工程绘图与交付核验的 Agent Skill（版本 3.2 RC1）。

用于明确要求独立需求基线和交付证据的工程制图与审图：绘制可编辑 DXF，按原始要求逐项核对孔位孔径、填充边界、投影角度、标注与跨视图特征，定位超差和漏验。

## 结构

- `SKILL.md` — 技能入口与交付流程
- `references/` — 工程交付、二维度绘制、三维建模、参数化打印、双孔板配方、按订单验收、局部验收
- `scripts/` — 交付、绘制、几何核对与验收脚本（Python）
- `tests/` — 单元测试
- `assets/` — 示例工程文件与模板

## 运行依赖

- Python 3，`ezdxf`（3.2 RC1 按 ezdxf 1.4.5 验证）
- 可选后端：CadQuery、OpenSCAD、桌面 CAD（按任务需要，见 `references/`）

## 测试

```bash
pip install ezdxf
python -m unittest discover -s tests
```

## 来源

上游参考与使用范围见 [ATTRIBUTION.md](ATTRIBUTION.md)。
