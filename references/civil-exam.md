# 土建试题样例

这些命令从技能根目录运行，使用 Python 3.11+ 和 requirements.txt 中的依赖。每次选新的输出目录。第三题仍使用原有的 side-projection 入口。

## 第一题图框与第三题合图

```sh
python scripts/draft.py examples/exam-frame results/frame
python scripts/draft.py examples/side-projection results/section
python examples/assemble_exam.py results/frame results/section results/sheet
```

打开 results/sheet/drawing.dxf 继续编辑，或查看同目录 preview.png 和 report.json。合图命令按本版自带的两份样例核对规格、脚本与成图摘要。重开合图后检查插入比例、分幅边界、标题栏避让以及混凝土填充与 8 条边界的关联。

| 题目 | 样例交付与核对范围 |
|---|---|
| 第一题 | 594 × 420 mm 的 A2、左侧旋转 A3、右侧两个 A4 内框和两个可编辑标题栏。按单元格核对题头、文字与分格。装订侧 25 mm、其余 5 mm 为样例选值。 |
| 第三题 | 正视实线 13 段、俯视实线 16 段、正视虚线 8 段、6 项截面尺寸和混凝土图案，共 44 项。另从保存后的 DXF 检查线型、截面积 1496 mm² 和填充关联。删除 X=53 mm、深度 38 至 75 mm 的台阶边会在报告中标出 PV03。 |
| 合图 | 第三题按 1:1 放在右上 A4 分幅，第二题和第四题位置留空。题面写作“中实线 蓝（7）”，样例取蓝色 ACI 5。第三题剖切面之后的可见边由两投影推定，待独立答案复核。 |

如需将本次作业绑定至手头的《土建与建筑类一级试题》原件，给两条出图命令都追加 `--reference-document "/原件路径/土建与建筑类一级试题.pdf"`。两份出图报告均核实原件后，合图报告才会记录 verified_sha256。原件摘要为 `6c4d30a9581cbab679963e8a767649ceb506fed386bfc0c6d86d54ced7d68840`。

## 第四题局部窗位

样例选取第三页三层平面图下沿四扇外窗。按从左到右次序人工登记像素中心，以 A/1 轴交点为毫米坐标原点，按 1 轴至 11 轴的 14400 mm 跨度定标。订单从标注尺寸绘制四个中心标记，位置核对容差为 2 像素。源图为本题第三页转正 270° 后矩形 (296,375,745,505) PDF 点的 3 倍裁图。完整平面、窗净宽、墙厚和楼梯详图超出该局部样例范围。

```sh
python scripts/draft.py examples/exam-windows/order.json results/windows --openings examples/exam-windows/register.json --openings-sha256 bb9549435d3fced1ab17b7b3b1924e8da37f98ec9a4c220503945fbf4b8db551 --opening-image examples/exam-windows/source.png
```

正常图应匹配 4/4。将命令中的 order.json 换成 order-shifted.json，并指定新的输出目录，可复现 W2 向右 140 mm 的情况。预计匹配 3/4，命令返回失败，并在同级诊断报告中标明漏配与多出的标记。

图纸依据见[第一题图框](../examples/exam-frame/source.md)和[第三题投影](../examples/side-projection/source.md)。门窗匹配的适用条件见[门窗原图核对](opening-review.md)。
