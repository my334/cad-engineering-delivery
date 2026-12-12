# 用工程尺寸直接绘制平面特征

样例 [RM-02 设计输入](../assets/rounded-mount/design.txt) 与 [订单](../assets/rounded-mount/order.json)。保留客户原件，先将对应的几何、单位、基准、角度与尺寸语义写入 cad-order-1。毫米在 DXF 中用 units=4，角度用度数，模型空间按 1:1 建图。图纸核验容差和客户的制造公差分别登记。以下绘图规则各自使用专用图层，图层名不区分大小写。

| kind | 工程参数 | 绘制结果 |
|---|---|---|
| rounded-rectangle | origin 为外包络左下角，width、height、radius | 一条闭合原生多段线，四条直边、四个精确相切的四分之一圆弧。四角用相同半径。 |
| straight-slot | center、端到端的 length、横向 width、从 +X 逆时针的 angle_deg | 两直边与两半圆组成一条闭合原生多段线。两半圆圆心距为 length − width。 |
| bolt-circle | center、孔所在分布圆的 pitch_diameter、单孔 hole_diameter、孔数 count、首孔角 start_deg | 从 +X 逆时针均布的原生 CIRCLE。相邻孔应可区分并保持分离。 |
| feature-size | layer、feature_layer、quantity、offset | 外廓的 width/height 或槽的 length/width，按被标特征自动计算原生尺寸的挂点、测量方向和数值。 |
| cut-clearance | boundary_layer、cut_layers 名称列表、minimum | 比较所有登记切口之间以及到圆角矩形或简单直边多边形外廓的最小材料净距。在同一张图上支持多个槽及孔组。此项只声明约束，不创建实体。 |

offset 是尺寸线到外形包络的有符号距离。沿标注测量方向看，左法向为正；水平向右的尺寸正值在上，垂直向上的尺寸正值在左。倾斜槽的测量方向统一为向右（竖直时向上）。槽宽标注从所选一端的两条直边切点引出。对老订单的 linear-size，两个测量点可交换输入。短跨距可以把箭头放在外侧，在尺寸线位于轮廓外时给文字留出与界线的间隔。每个文字与其他零件、引线、图框和页面之间的整体排版仍需看打印版。

完整建图仍使用 scripts/draw_from_order.py。运行 scripts/prepare_order.py 准备基线并独立对照原件，scripts/deliver.py 对重开的成图正式验收。scope 为 complete-modelspace 时逐层清点实体，登记 cut-clearance 时一并回报最紧的一对特征与实测距离。要求最小净距等于边界时按订单几何容差判定。启用读回的曲线规则时，轮廓内含变换块、替代样条等不支持的表示，会保留待复核。异形外廓、三维深度和装配公差需另有依据。

参考 [ezdxf 轻量多段线](https://ezdxf.readthedocs.io/en/stable/dxfentities/lwpolyline.html)、[DXF 弧段转换](https://ezdxf.readthedocs.io/en/stable/math/core.html) 和 [原生线性尺寸](https://ezdxf.readthedocs.io/en/stable/tutorials/linear_dimension.html)。
