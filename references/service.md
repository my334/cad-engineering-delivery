# 按订单验收 DXF
使用 `python scripts/run.py --config structure.json --job job.json --output 新报告.json 图纸.dxf`。每个 job 对应一份图。原有批量结构入口仍可使用。输出须为新路径。流程读取成品快照，检查要求，在内存审计后发布报告。报告记录版本、输入与配置 SHA256、逐项证据、状态和耗时。

结构配置的最小示例为 `{"geometry_tolerance":0.00001,"insunits":4}`（毫米模型）；如客户规定图层，增加 required_layers、editable_layers、layer_rules 等项目规则。预检将未知的顶层配置键和未分配的检查视为配置错误。

先从任务书、确认的源模型或甲方选定的参考稿列出关键要求，再为其分配规则。图纸句柄用于定位成品。预期量取自独立依据。变更或重新生成图纸后重新绑定句柄。若依据冲突并影响几何，用 open_question 记录争议与待确定项，随图输出待审清单。结构审计、示意图或三个方案一致均不能关闭该项。

```json
{
  "tolerance": 0.00001,
  "requirements": [
    {"id":"width","source":"订单标注表第2行，模型为毫米，图面显示米保留三位小数","checks":["width-dim"]},
    {"id":"section","source":"任务书附图B，背面棱线待设计人确认","open_question":"此处为水平平台还是斜面？"}
  ],
  "checks":[
    {"id":"width-dim","kind":"dimension","handle":"AB","measurement":1250,"anchors":[[0,0],[1250,0]],
     "display":{"scale":0.001,"tolerance":0.0005,"decimal":".","decimals":3}}
  ]
}
```

以上为语法示例。单位、尺寸、坐标、句柄、公差和引用均按项目填写。display 缺省按模型单位和几何容差，合法换算或舍入显式给出 scale 和显示容差。订单规定精确小数位数时传 decimals（含尾零），单给显示容差只检验数值。decimal 可为点或逗号，prefix 和 suffix 可限定字面前后缀。实际测量、定义点、倍率和标注图块的已存文字共同验收。复合公差、堆叠、负倍率和不可读格式留待专用核验；模型空间原生线性和对齐标注可走此规则。

同名特征跨视图厚度采用 shared_span。指定独立目标 measurement 和 views，例如 `[{"name":"front","handles":["A","B"]},{"name":"top","handles":["D","E"]}]`。每对为同一视图、同一 XY 平面上的两条平行边，沿线方向须有共同覆盖。规则回读边距，核对每视图与目标以及视图间最大差值。对两视图都错成同一宽度也会失败。该规则适用于上述直边，不推断曲面或整套三维拓扑。

已确认参考棱线采用 view_edge。给 layers、项目配准 origin、单位向量 x_axis、视图局部坐标 a 和 b。handedness 默认 1，取 -1 表示镜像坐标。规则在模型空间坐标中检查指定有效图层的可见 LINE 和轻量多段线直段，处理普通嵌套块、阵列、变换与层 0 继承。裁剪块、外部参照或未解析的相关实体进入待审。方向/坡度通过局部端点体现。presence 为 required（默认）时要求覆盖，为 absent 时禁止指定区间上的共线线段；可组合一条应有、一条禁有，识别旧斜线仍叠加的修复。尚待确定的边形状在 requirements 中保留 open_question。

PASS_DECLARED_SCOPE 代表本单已列且已绑定的要求全部通过。PARTIAL_PASS 仅表示结构入口通过；二者退出码 0，业务端必须读取 status。FAILED（1）表示可判定的缺陷，BLOCKED（2）表示配置、运行或文件障碍，REVIEW_REQUIRED（3）表示未决依据或未支持的检查。失败与待审可同时存在，逐项查看 requirements。重要要求若未编入任务单，程序无法发现该遗漏。独立复核与桌面联动按订单约定执行。
