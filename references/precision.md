# 精度与交付

## 输入与范围

模型空间按实际单位 1:1 建图。明确图纸修订、基准、视向和单位后再计算。优先读取原生几何与尺寸文字。在正投影视图中记录相关投影线，在透视照片中避免按统一图面比例量取。把原图明示值、公式推导值、图像估计值、制造公差与用于文件比对的数字容差分列。仅当某一项确定时才将它用作正式约束。

结构化订单沿用 cad-order-1。每项保留 id、statement、locator 和 checks，几何规则独占一个图层。complete-modelspace 用于声明输出模型空间中的全部对象均已列入订单。该声明不保证原始资料无遗漏。例如[支架](../assets/public-drawings/bracket.json)只覆盖端面和底板孔组，外框仍待核实。图形生成与正式放行分别记录。

| 几何规则 | 设计输入 | 验收内容 |
|---|---|---|
| path-outline | vertices 按环序，每点为 [X,Y,到下一点的扫角度数]，末点连首点，角度绝对值小于 360° | 正角逆时针，负角顺时针，0 为直边。使用闭合 LWPOLYLINE，保留凸度。核对相交、闭合、端点、弧中点、圆心、半径和扫角。见 [UNO](../assets/public-drawings/uno.json)。 |
| line-set | segments 为两点一组的数组，linetype 选 CONTINUOUS、DASHED、CENTER、DASHDOT、DOT 或 PHANTOM | 一段对应一条原生 LINE。核对图层线型名、端点和长度，允许实体反向，不允许合并或多画。线型图案的打印效果另查。 |
| circular-arc | center、radius、start_deg、sweep_deg | 从 +X 逆时针。0 < sweep_deg < 360，允许跨越 0°。单个原生 ARC。 |
| hole-grid | origin 为首孔中心，columns、rows 为正整数，pitch_x、pitch_y、angle_deg、diameter | 列沿局部 +X，行沿局部 +Y，整体逆时针旋转。逐个查孔位、直径和相邻孔距。见[相机](../assets/public-drawings/camera.json)。 |
| cut-clearance | boundary_layer、cut_layers、minimum | 边界限 rounded-rectangle 或 polyline-outline，切口限 circle-pattern、hole-grid、bolt-circle 和 straight-slot。检查整条槽轴经过凹口的情况。负读数表明越界或重叠，只用于判错。 |

参阅[圆角、槽与原生尺寸](curved-profiles.md)。槽的 length 指端到端总长。给出两端圆心距时加上槽宽。按螺纹大小和深度保留 M3 等设计含义，不将公称螺纹直径当作钻底孔径。新样例中，[电机](../assets/public-drawings/motor.json)用十字表示螺纹孔中心。

## 数字误差和证据

新订单生成后重开 DXF，先按订单 geometry_tolerance 验收，再对已支持的原生轮廓、线弧、圆孔和直边填充边界执行额外数字复测。目标为订单几何容差除以 1000，单位仍为模型单位。数值表示的半个最小间隔已经大于目标时，需要在可表达的局部坐标系建图，保留到项目坐标系的变换。勿把大地坐标直接舍入成近似局部尺寸。

- precision.groups 记录各组的预期数、实测数、一对一匹配数、最大已匹配线性偏差、漏项和多项。角差乘以名义半径转为弧长误差。未匹配时查看 first_missing 和 nearest_reading，不能单用已匹配最大值作结论。
- 数值复测排除标注图形、相对约束和公差语义。这些项目采用各自检查。deliver.py 对既有图仍用冻结的合同容差。扫描资料、源数据、刀具、打印与实际产品精度另行确定。
- --freecad 在第二个进程用 FreeCAD 原生导入器读取毫米订单成品，检查无序边集合、Z 高度、弧中点与角度。要求无填充并有受支持的轮廓。图层、标注与来源仍由主流程检查。两个读取器共用同一份设计输入，不能发现所有录入错误。
- annotation_review 用文字包围矩形筛查直接模型空间文字和尺寸文字与其他标签、直线段的潜在碰撞。字体回退、图块、弧和填充遮挡仍需目视。图形状态 passed 可与 REVIEW_REQUIRED 并存。加 --strict-review 后，有待审项时留失败报告且不发布目录。
- 可在订单顶层加 pending_review 字符串数组。缺资料而无法确定几何时用需求级 open_question，阻止生成。订单 reference 仅接受 locator、declared_sha256，后者为原始文件小写 64 位摘要。传 --reference-document 原件后才核实。准备和验收绑定原件的基线时另传 --document。只有摘要时保留未核实提示。
- 订单保存 order.json 快照，参考作业有规格时保存 spec.json。原生 DWG 必须由目标主机重开。本地 CADPlan 仅做编译和预演。正式结论仍按[工程交付](engineering.md)执行。

## 扫描资料和参考图

在同一视图内取至少三个分散且不共线的控制点，按原始标注确定模型坐标。像素从左上角起算，向右为 X 正方向，向下为 Y 正方向。下例存为 controls.json，执行 `python scripts/calibration.py controls.json`。

```json
{
  "controls": [
    {"pixel":[0,0], "model":[4,10]},
    {"pixel":[60,0], "model":[4,40]},
    {"pixel":[0,60], "model":[34,10]},
    {"pixel":[80,80], "model":[44,50]}
  ],
  "limit_px":0.5,
  "pixels":[[12,8]]
}
```

该例估计点为 [8,16]。程序仅拟合等比例旋转和平移。以全体控制点拟合的残差和逐点留出重算的残差中最大值对照 limit_px。控制点以外区域仍可能变形，必要时按视图分开校准。新 opening-register-2 沿用[原门窗清单](opening-review.md)，用 controls 和 limit_px 替换 origin 和 units_per_pixel，清单和图片仍需独立摘要。匹配容差 tolerance_px 单独填写。

参考作业支持 mm、cm、m、in、ft。visible_edge 查共线覆盖，absent_edge 查不应出现的共线段，不能据此断言整块区域为空。estimated 会进入待审，unresolved 会阻止发布。图形依据不足时保留说明。

## 可选输出

```sh
python scripts/draft.py assets/rounded-mount/order.json plate-check --freecad --step-thickness 5 --pdf A3 2:1 --caption "RM-02" "Test profile, thickness 5 mm" --strict-review
```

- --pdf 图幅 纸面:模型 支持毫米模型 A0 至 A4。自动选择横竖，保持指定比例。默认四周留 5 mm，--caption 图名 范围 另加图框和来源 DXF 摘要前 12 位。重开检查页幅与矢量外包络，外包络核对阈值为纸面 0.1 mm。PDF 为模型空间黑白输出，纸空间、CTB、打印机非打印区、纸张变形另验。打印选实际尺寸。
- --step-thickness 厚度 仅用于已确认的恒定厚度、无斜度、所有切口贯穿的毫米板。从 0 向 +Z 拉伸。要求完整模型清单、单个直边或圆角矩形外框，带孔槽时有一条 cut-clearance 覆盖所有切口。使用 CadQuery 导入 DXF、导出 STEP 并重新加载，核对单一有效实体、上下端面全部边、厚度、净面积和体积。面积和体积用相对误差 1e-8，边和厚度用项目几何容差。示例中的 5 mm 仅为测试输入。STEP 无原生参数历史，改参后应从订单重建。
- 上述可选项如失败，结果目录不会发布。排查同级失败 JSON 后指定新目录重试。只执行审阅过的 draw.py 和 check.py，两个分题子进程各限 180 秒，超时保护不提供系统隔离。
