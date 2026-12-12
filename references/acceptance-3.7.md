# 3.7.0 代码检查与验收记录

本文保留 3.7.0 复现方法。3.8.0 已内置配套运行代码，见[自动准备与实测范围](agent-runtime.md)。

2026-12-12，Linux，Python 3.12.14，ezdxf 1.4.5，PyMuPDF 1.26.6，FreeCAD 1.0.0，CadQuery 2.7.0。检查对象为用户提供的 cad-engineering-delivery-3.6.1.zip，SHA-256 为 c6ad23b59f8330dc6a021bb7e81e13d6d4b1e58cda3bc9d1b18bc95a785f3924。保留全部原有测试，新增 21 项。对原包 25 个生产脚本检查了订单、分题生成、测量、验收、发布、后端及恢复路径。未实测的宿主和输入范围见末尾。

## 发现与处理

| 原有风险或缺口 | 本版改动和复测 |
|---|---|
| 隐藏、关闭或冻结的直线仍可作为洞口证据，其他图层插入的图块可能填住洞口 | 专用 LINE 层检查可见性和块传播。未量测的块保留 NOT_TESTED。相切还检查真实接点距离、实际半径方向及可见性。 |
| 两个孔位置分别合格，孔距仍可能超差 | 分布圆另验相邻弦长，矩形阵列逐行逐列验节距。任意 circle-pattern 不自动推定孔距公差，需单独登记。 |
| 凹形板缺口可能切入槽中部 | 对每条边检查完整槽轴，计算孔槽间和边界净距。测了两端在板内但中间穿出凹口的反例。 |
| 角度换算残差、坐标分辨率不足、JSON 下溢为零 | 按邻近象限计算方向，增加有效位数检查和千分之一数字复测。非零数字下溢时拒绝输入。 |
| 参考图依赖单点和固定朝向，估读值易混入确认值 | 增加多点配准和逐点留出检查。原件、订单和成图分别校验摘要，待审问题进入交付状态。 |
| 预览无法证明打印比例或模型贯通 | 对定比例矢量 PDF 回读页幅和图形范围。对等厚板 STEP 重开核对上下表面各边、厚度、面积和体积。 |

## 实测结论

| 项目 | 结果 |
|---|---|
| unittest | 126/126 通过，0 跳过。最初原包 105 项中 5 项因缺配套源码跳过，补充官方指定版本后原版 CADPlan 测试模块 9/9 通过。 |
| 其余回归 | 几何夹具 55/55，服务用例 34/34，迭代检查 27/27。各集有重叠，不加总。 |
| 数字建图对照 | 同一脚本生成 48 个四孔分布圆，六个半径和八个 45° 整倍数起始角。重开后对照独立计算的轴向和对角线坐标。原版和新版均有 48/48 在 0.000001 mm 以内。峰值孔心偏差分别为 4.1431e-14 和 7.1054e-15 mm，比值约 5.83。该误差接近浮点舍入量级。 |
| 几何错图 | 同一 3 份正确对照两版均通过。7 份针对已知缺口的错图或证据不足图，旧版接受 7 份，新版接受 0 份。 |
| 数字漂移 | 另以 0、0.5、2、10、100、900、1100 纳米平移一个圆心，项目容差 0.001 mm。按 1 纳米数字目标判定，旧版结果 3/7 符合目标，新版 7/7。属于新增生成约束，不能据此推断制造精度。 |
| FreeCAD 二次读取 | 4 份公开资料的选定几何共 64 条边，另有 RM-02 的 16 条，80/80 匹配。最大线性残差约 1.42e-14 mm。每张 PDF 另检查图幅和外包络。 |
| 大图 | 使用同一订单各重复 2 次，2,400 孔与 26,000 顶点填充均通过，完整验收耗时中位数约 0.56 秒和 1.13 秒，仅代表当前机器与样本。 |
| 离线计划 | best-cad-mcp v1.8.0-rc.1，提交 689f7bae111562e657c7cd2991863bd36f9eb0ff。四个新增样本均通过计划校验和 dry-run，Windows AutoCAD 未执行。 |

## 复现

从 Skill 根目录运行，另将原版解压到 ../original/cad-engineering-delivery。完整回归需 FreeCADCmd、CadQuery、typing_extensions，且配套 best-cad-mcp 源码根目录应在 PYTHONPATH。可选模块未安装时按测试日志中的 skipped 记录，如需比较两个版本，确保使用相同的解释器和依赖。

```sh
python -m unittest discover -s tests -v
python tests/test_geometry.py
python tests/test_service.py
python tests/iteration_regression.py . iteration.json
python tests/accuracy_benchmark.py ../original/cad-engineering-delivery
python tests/accuracy_benchmark.py .
python tests/benchmark_delivery.py . --holes 2400 --vertices 0 --runs 2
python tests/benchmark_delivery.py . --vertices 26000 --runs 2
python scripts/capabilities.py --smoke-dxf
```

## 解释范围

四份新增资料按[来源](../ATTRIBUTION.md)转录，均是选定视图和特征，外部原件未经改动。支架底板两组标注推得 51.5 和 51.2 mm，外框未画。土建样例的剖后线、题面色号和原件未确认。RM-02 以 5 mm 演示厚度测试了通孔板。样本来自开发过程中已知的图纸，未做陌生整图盲测、跨行业竞品排名或原生 DWG 实机验收。本记录无法证明普遍提升 1000 倍，不能用于批准加工或施工。
