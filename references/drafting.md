# 二维绘制与原图修改

OmniCAD 提供可执行制图和验收流程。先在当前任务使用的 Python 环境运行 `python -m omnicad --help`，检查对应子命令。只有 SKILL.md 时需另装上游 Python 包。对机械配方核对类型和字段；普通制图用 manifest 描述实体、图层、来源与验收要求。单位为毫米，给每个实体稳定 ID。尺寸标注锚定到实际几何；图框、尺寸样式和文字高度按任务给定的模板以及出图比例确定。

以下为 v1.2 工作流，在独立输出目录中运行。mechanical 仅用于上游支持的机械配方。已有 manifest 从 build 开始。根据任务选择专业、审查模式和发布格式。

```sh
python -m omnicad mechanical recipe.json job.json
python -m omnicad build job.json drawing.dxf
python -m omnicad oqa drawing.dxf --job job.json --domain mechanical --mode standard
```

需要原生 DWG/PDF 时，使用具备所需打印配置和已授权完整版 AutoCAD 的 Windows 环境，确认布局、图幅、比例及字体。上游命令为 `python -m omnicad publish job.json drawing.dxf native --verify-native`。重新打开 DWG，核对 PDF 页数、截断和线宽。按本次实际返回证据区分离线检查、原生回读和视觉复核。

使用 cad-skills 的 cad-designer 检索与任务有关的图层、标注、图块和打印经验；标准版本和公司模板以项目要求为准。cad-automation 用于查 COM、AutoLISP、图层操作及批量出图实现。旧图先留原件，打开工作副本并核对完整路径。仅编辑被授权的对象；将修改前后的同源回读结果按实体、图层与布局对比。OmniCAD 的 revise 适用于其生成的 DXF 及明确支持的操作。原 DWG 中的代理对象或专有图块需要原生软件回读。不同 CAD 厂商的兼容性须在目标环境测量。

轴承座示例的 setup 会清空活动文档的模型空间，输出路径固定。借用连接和忙时退避思路时移除这两个假设。写入类调用在重试前先检查上一次是否已经生效，避免重复建图元。原生软件缺失时，仍可准备图层映射、命令和可在本地核验的 DXF，报告 DWG/PDF 状态。

[OmniCAD 工作流](https://github.com/Haruhi764/OmniCAD-Skill/blob/main/SKILL.md) · [Manifest 字段](https://github.com/Haruhi764/OmniCAD-Skill/blob/main/references/manifest.md) · [cad-skills](https://github.com/delancy827/cad-skills)
