# 独立局部验收输入契约
先从原始设计要求建立独立 job。下面是语法结构，数值须取自实际项目；不同单位使用各自容差。`continuous` 容许接合的多个线段但不容许间隙/重叠；`single` 还要求一条可选择的精确线段；`opening` 要求两侧端点正确且目标区间无侵入；`tangent` 要求指定圆弧端点和直线端点吻合并满足角度容差。只支持模型空间专用 LINE 图层及明确 ARC/LINE 句柄，不能用于混合图层或未展开的块。JSON 报告保留实际读数及未覆盖项。缺少范围或依据时，不判通过。
结构验收：`python scripts/run.py --config structural.json --output report.json drawing.dxf`；配置 `geometry_tolerance`、`insunits`、`required_layers`。局部验收：`python scripts/verify_geometry.py drawing.dxf job.json`，job 含正容差 `tolerance` 和 `checks` 数组。LINE 检查项：`id,kind,layer,a,b`；相切项：`id,kind=tangent,arc_handle,line_handle,endpoint,angular_tolerance_deg`。二维检查不能证明三维厚度、制造公差、DWG 关联性或专业规范完全正确。

v3 可选结构规则：`editable_layers`（指定必须可编辑且可见的层，勿对所有图层一概强制解锁）、`layer_rules`（每个层独立提供 color/linetype/lineweight）、`bylayer_layers`（明确指定需要随层的实体）。图层名不区分大小写。纸空间、被引用的匿名与嵌套块纳入扫描；命名的未引用块只用于结构卫生检查，不能证明模型有几何。跨实例世界坐标变换和图块层继承规则仍未完整验证。圆弧相切从 OCS 转 WCS 并检查共面。局部 dimension：`{"id":"dim","kind":"dimension","handle":"<实际句柄>","measurement":20,"anchors":[[0,1,0],[20,1,0]]}`，示例数字仅作语法演示。仅原生线性/对齐标注，比较测量值、两定义点和数值覆盖；其他标注类型及真正关联性不能据此通过。尺寸锚点需要独立预期，不是从当前标注复制。结构扫描会审计内存副本，禁止用审计后的内存文档覆盖输入文件。

3.1 试运行补充：dimension 同时检查已保存的标注文字。以订单显示单位和舍入规则配置 display；规则详见 [按订单验收 DXF](service.md)。opening 验证指定基线上的共线区间，二维障碍侵入和整个洞口净空需单独核对。
