# 结构化订单转原生 DWG

适用于在空白模型空间新建二维工程图。默认的 `draw_from_order.py` 使用 ezdxf。选用 `--backend cadplan` 后，编译器把同一份订单几何写成独立 JSON，可直接传给配套版本的 `validate_cad_plan` 和 `dry_run_cad_plan`。计划包含原始订单的 SHA-256、单位代码、模型空间范围、容差，以及每条检查的来源和绘图步骤。坐标按订单单位原值传递。

| 订单内容 | 计划与复核 |
|---|---|
| 直边轮廓、圆角矩形、任意方向的直槽 | 闭合轻量多段线，圆弧由对应顶点的 bulge 定义。 |
| 独立孔组、分布圆孔组 | 按孔心和半径创建原生圆，分布圆直径和单孔直径各取自订单。 |
| 单闭环凸多边形填充 | 使用订单图案和临时闭合边界，写入非关联 HATCH 后删除这条构造边界。 |
| 线性、特征及直径尺寸 | 原生旋转尺寸或直径尺寸。例如两个挂点具有不同 X、Y 坐标时，仍按订购方向投影测量。字体、箭头和尺寸文字受宿主模板影响，按导出后的标注图形验收。 |
| `cut-clearance` | 仅对订单列出的边界和切口使用该条 `minimum`。它在计划中保留来源，绘图步骤为空，成图验收时重新测量。 |

订单若有 pending_review，计划保留该记录以便预演，原生执行会被阻止。未解决的 open_question、建图配方不支持或几何自检失败会阻止编译。计划中的 `constraints` 用于追溯，实际验收读取保存后重开的成品。当前原型的 Windows 宿主状态为 **NOT_TESTED**。法兰装配示例记录了上游自己的宿主运行。 [示例 CADPlan](https://github.com/my334/best-cad-mcp/blob/dfce17fe4e8f3e982b2545ed7725be1128032d3b/examples/live-flange-coupling-demo/cadplans.json) · [示例实测报告](https://github.com/my334/best-cad-mcp/blob/dfce17fe4e8f3e982b2545ed7725be1128032d3b/examples/live-flange-coupling-demo/verification-report.json)

## Windows PowerShell 操作步骤

从 `cad-engineering-delivery` 的本版根目录执行，已内置 `best-cad-mcp v1.8.0-rc.1` 的运行代码。Agent 自动准备 Python 依赖，见[环境与离线用法](agent-runtime.md)。使用与 AutoCAD 相同的 Windows 用户。示例原文和冻结基线按文件字节校验，检出时保留 Git 中的 LF 换行。

```powershell
py -3.12 scripts/agent.py check
if ($LASTEXITCODE -ne 0) { throw "CADPlan 自检失败" }
$job = ".\assets\engineering-example"
$out = Join-Path $PWD ("dwg-test-" + [guid]::NewGuid().ToString("N"))
$plan = Join-Path $out "order.cadplan.json"
py -3.12 scripts/agent.py plan --source "$job\order.json" --output $plan
if ($LASTEXITCODE -ne 0) { throw "计划编译失败" }
Get-Content -Raw -Encoding UTF8 $plan
```

审阅计划并启动完整版 AutoCAD 后执行下一段。测试样例使用仓库随附的固定指纹。实际项目使用基线负责人对照原件后独立留存的 SHA-256。

```powershell
$pin = (Get-Content "$job\pin.txt" -Raw).Trim()
$run = Join-Path $out "native"
py -3.12 scripts/agent.py native --execute --fallback-dxf --source "$job\order.json" --plan $plan --run-dir $run --document "$job\design.txt" --baseline "$job\baseline.json" '--baseline-sha256' $pin --bindings "$job\bindings.json"
$rc = $LASTEXITCODE
Get-Content -Raw -Encoding UTF8 "$run\host-report.json"
if ($rc -ne 0) { throw "宿主或独立验收未完成，退出码 $rc" }
Get-Content -Raw -Encoding UTF8 "$run\acceptance.json"
```

宿主入口在本地进程调用 best-cad-mcp 的 CADPlan 执行器和 COM 绘图工具。它逐项核对计划与源订单，在写图前验证独立基线。程序新建专用文档，绑定到该文档执行事务，保存 `candidate.dwg`，关闭后以只读方式重新打开，从该 DWG 导出 `reopened.dxf`。可用 `--template path\blank.dwt` 指定空模型空间模板。失败后使用新的运行目录，保留原报告。

| 记录 | 判断依据 |
|---|---|
| `execution.json` | 实际执行步骤、句柄和事务结果，失败时可查看中断的步骤。 |
| `host-report.json` | 宿主版本、重开单位和实体数、DWG 与回读 DXF 的 SHA-256。缺少宿主时 `native_readback` 为 `NOT_TESTED`。 |
| `acceptance.json` | 原有 `deliver.py` 在独立进程中使用原文、冻结基线和绑定逐项测量。其 `drawing.sha256` 对应宿主报告的 `readback_sha256`。 |

示例用 `--fallback-dxf` 指定缺少宿主时另出备用 DXF。若项目只接受原生 DWG，请移除此参数。仅在订单、计划与基线通过前置核对且尚未开始原生写图时允许备用输出。查看 `fallback.dxf` 和 `fallback-acceptance.json`。即使备用图通过，原生状态仍为 NOT_TESTED，命令仍返回 2。

退出码 0 表示原生回读已完成且登记的基线检查全部通过，1 表示验收发现不符，2 表示流程受阻，3 表示需要复核。工程放行、装配审查和打印版面仍按项目要求评定。

## 实测圆角、斜槽和投影尺寸

上面的固定指纹样例覆盖三个孔和一个填充。要实际调用新增的圆弧与旋转尺寸工具，沿用前面的 Python 版本，从同一仓库运行圆角安装板订单。

```powershell
$job = ".\assets\rounded-mount"
$out = Join-Path $PWD ("rounded-test-" + [guid]::NewGuid().ToString("N"))
$plan = Join-Path $out "order.cadplan.json"
py -3.12 scripts/agent.py plan --source "$job\order.json" --output $plan
if ($LASTEXITCODE -ne 0) { throw "计划编译失败" }
foreach ($part in @("baseline", "bindings")) {
    py -3.12 scripts/agent.py prepare --source "$job\order.json" --document "$job\design.txt" --emit $part --output "$out\$part.json"
    if ($LASTEXITCODE -ne 0) { throw "生成 $part 失败" }
}
```

该样例在仓库中提供原件与订单。将拟定基线与 `design.txt` 核对并从独立留存记录取得批准的指纹后，执行下列命令。结果中可按 `C-OUT`、`C-SLOT`、`C-WEB` 及四项 `feature-size` 检查实际轮廓、净距和标注读数。

```powershell
$pin = Read-Host "输入本订单已独立留存的 baseline SHA-256"
py -3.12 scripts/agent.py native --execute --fallback-dxf --source "$job\order.json" --plan $plan --run-dir "$out\native" --document "$job\design.txt" --baseline "$out\baseline.json" '--baseline-sha256' $pin --bindings "$out\bindings.json"
Get-Content -Raw -Encoding UTF8 "$out\native\host-report.json"
```

## Linux 或 macOS 离线复验

仅验证内置运行代码时只需 Python 3.11+。绘图订单需已有依赖或缓存，未联网的首次安装见[离线方法](agent-runtime.md)。命令不会连接 AutoCAD。

```sh
python scripts/agent.py check
python scripts/agent.py --offline plan --source assets/rounded-mount/order.json --output rounded-mount.cadplan.json
```
