# 从原始要求到交付证据

模型空间使用项目指定单位。先找到设计输入和修订号，将每个独立要求登记到 UTF-8 CSV，表头严格为 id,statement,locator。每项给唯一 ID、原文或可核对的转述，以及页号、视图、标注或表格行。PDF 图、文字备注、通用公差和变更单逐页核对；对尚未确认或机器不支持的内容，保留 requirement 的 open_question。以工程项目自己的批准流程取得独立复核过的清单。不要从已画好的图反推预期。

baseline.json 只有 version（cad-baseline-1）、source_sha256（CSV 原始字节）、document_sha256（附带原始 PDF 等文件时填其 SHA256，否则为 null）、structure（结构约束）和 job。job 遵循 service.md。requirements[].source 必须等于 CSV 对应行的 locator。检查量、宽度、孔位、模式与容差在需求冻结时填写。任何 handle、xxx_handle 或 handles 列表中的值均使用 @开头的槽位名称。交付负责人或独立版本记录保管 baseline 文件的 SHA256。现场从待验文件现算一个新摘要并作为批准值会失去独立性。

成图后填写 bindings.json，仅含 requirements（接受执行的全部要求 ID）和 handles（槽位名到实际 DXF 句柄，例如 "front":"AC"）。同一特征可在多个检查中重用槽位，不能在绑定文件中改预期数值。存在多个合法实体时从指定视图、图层、用途挑选，核对句柄定位，避免只选看起来正确的实体。几何提取范围应在任务中声明，特别注意外部参照、布局和块。

运行 python scripts/deliver.py --source order.csv --baseline baseline.json --baseline-sha256 已独立保存的摘要 --bindings bindings.json --output 新报告.json drawing.dxf 。若基线登记了原始附件，加 --document 原文件。0 表示已登记的自动核对通过，1 为实测不符，2 为输入、范围或执行受阻，3 为需要复核。engineering_release 始终为 false；正式用途的材料、工况、公差、装配关系、签发权限及目标 CAD/打印表现，由项目相应依据和流程决定。旧 run.py 可作结构及局部筛查。无独立基线、无源清单或只跑旧入口时，只作预检。

## 新增规则

- circle-pattern 使用专用图层 layer、中心坐标列表 centers、正孔径 diameter。读取所有原生 XY CIRCLE，核对数量、逐孔中心与直径；列出缺孔、重孔、余孔或隐藏孔的句柄和实测。不同孔径可划分不同的被检图层。该规则验证二维圆；通孔深度还需剖视或三维模型依据。
- hatch-boundary 使用专用图层 layer、按边界顺序给出的凸多边形 vertices 和图案名 pattern（实心用 SOLID）。比较原生 HATCH 的直线闭环，可循环移动起点和反向。曲边、洞岛等未支持形式转待审。图案角度、比例等另列检查。
- projection-angle 使用 @front_handle / @plan_handle（字段名为 front_handle、plan_handle），指定一对同 X 投射线、向右展开的原生 XY 直线。mode 为 front、plan、true_hp 或 true_vp。给 degrees 和 tolerance_deg。使用 text_handle + 精确文字 prefix、suffix，和/或绑定 dimension_handle（原生三点角标注，仅用于 front/plan）。每一道实际显示的关键标注均登记；两处显示同一值应分别登记。三个维度由线端点复算，不从标注反推。旋转视框和垂直重合的投射线待审。绘制这种锐角时使用 scripts/draft_angles.py 的 add_projected_angle，绘制后从保存文件再核对。
- 其他规则以及结构配置见 service.md 和 verification.md。未支持的规则用原始需求 ID 记录待审，不删行。每次从项目依据给定容差，超差、缺证据、尚待确认均保留在报告。

## 可复跑样例

assets/engineering-example 包含一份带三个不等间距孔的演示订单和 DXF。按其中的命令说明运行；演示摘要只用于重现样例。新项目必须从自己的设计依据取值。

## 结构化订单直接驱动绘图

客户有独立的数值订单时可用 cad-order-1 JSON 代替 CSV。顶层含 format、units（DXF 单位码）、geometry_tolerance 和 requirements。每条有 id、statement、locator、checks（完整预期规则），可另列 open_question。机器会逐条比对源订单与冻结基线的规则、分派、单位和容差；CSV 只支持编号、原文定位、修订与覆盖核对，文本到数值的含义要独立确认。

在专用图层绘制原生圆孔组和凸多边形填充时，执行 python scripts/draw_from_order.py --source order.json --output 新图.dxf。它使用订单的参数，在新文件中生成实体，保存并重新打开检查后发布。混合了未支持的绘图项目会阻止这个配方输出。复杂轮廓用本技能的二维绘制流程，仍可走同一个交付复核入口。样例文件名和可复制命令见 assets/engineering-example/commands.txt。

front、plan 的角度规则也会扫描同一原生视图线端点上与水平线构成的三点角标注。即使只绑定了说明文字，发现同位置的原生标注与锐角不符也会失败。孤立文字、其他视图布局、两直线角标及块内角标仍须单列复核。

新结构化订单可免去重复录入。用脚本 prepare_order.py 分别加 --emit baseline 和 --emit bindings 生成冻结前草稿与绑定模板；两次均指定 --source、--output，适用时加 --document 和 --structure。示例命令见 commands.txt。根据客户原件复核基线并独立记录摘要后再交付；空的实体句柄必须从最终 DXF 绑定，按专用图层全查的规则不需手填句柄。生成草稿不代表任何人已批准设计。
