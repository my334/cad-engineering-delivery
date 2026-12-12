# 3.8.0 Agent 自动准备与实测范围

使用者只需把新版 Skill 放进支持运行 Python 脚本的宿主。Agent 在本目录启动 `scripts/agent.py`。已有 Python 3.11+、可用的 venv 和兼容依赖时可直接离线工作。首次补齐绘图依赖需要 PyPI 访问权限或本地安装包。脚本不自动安装 Python、CAD 桌面软件、FreeCAD 或 CadQuery，也不配置常驻 MCP 服务。

## 默认行为

| 命令 | 行为 |
|---|---|
| `python scripts/agent.py check` | 仅用 Python 和随包运行代码，核验摘要、圆弧和投影标注的校验及预演，不下载任何文件。 |
| `python scripts/agent.py plan --source assets/rounded-mount/order.json --output mount.json` | 检查绘图依赖，编译订单，重跑自检并预演实际计划。校验不通过时不发布文件。 |
| `python scripts/agent.py draft assets/rounded-mount/order.json mount-v1 --pdf A3 2:1` | 生成 DXF、预览、定比例 PDF、订单快照与量测报告。无需 MCP。 |
| `python scripts/agent.py dxf --source assets/rounded-mount/order.json --output mount.dxf` | 只生成并复测 DXF。 |
| `prepare` 和 `deliver` | 后续参数与 prepare_order.py、deliver.py 相同。 |
| `native` | 使用 [Windows 原生流程](native-dwg.md)，按需补齐 pywin32 和 packaging。要求执行授权、审阅过的计划、原件和独立基线。 |

CADPlan 校验在隔离进程里使用固定的 [best-cad-mcp v1.8.0-rc.1](https://github.com/my334/best-cad-mcp/tree/689f7bae111562e657c7cd2991863bd36f9eb0ff) 源码。已安装的旧版及 PYTHONPATH 不会替换这份校验器。直接运行原有的 draw_from_order.py 和 run_native_dwg.py 也会自动加载随包代码，这两个低层入口需要现有的基础依赖。随包 ZIP 内的 Python 文件保留上游原文，来源与许可见 [ATTRIBUTION.md](../ATTRIBUTION.md)。

## 缓存、离线与故障

先检查当前解释器能否导入运行依赖，并核对 requirements.txt 的四个版本。符合条件则直接使用。否则自动选择通过复查的私有环境，必要时创建新环境。只从锁文件安装有 SHA-256 记录的二进制 wheel。下载过程不上传订单、图纸或项目路径。安装中断时不发布该环境。旧环境、第三方源码和系统 Python 保持原样。输出文件使用新路径。

以下选项都放在子命令之前。

- `--managed` 强制选择独立环境。自动安装的范围为基础绘图依赖和 Windows 原生适配器依赖。可选三维任务请使用具备相应库和基础依赖的 Python 环境。
- `--cache 目录` 或 `CAD_SKILL_CACHE` 选择用户自己的缓存目录，默认在 LOCALAPPDATA 或 XDG_CACHE_HOME 下，二者缺省时使用用户的 .cache。不要使用其他人可写的共享目录。缓存持久化由宿主决定。
- `--offline` 或 `CAD_SKILL_OFFLINE=1` 禁止依赖安装联网，设置 `PIP_NO_INDEX=1` 也会启用。`--wheelhouse 目录` 只从该目录安装。选项仅管理安装流程，分题脚本仍须单独审阅。
- 若自检提示 ZIP 缺失或摘要错误，应恢复可信的完整 Skill。若没有适合当前平台的 wheel，可改用具备匹配依赖的现有 Python。自动安装需要解释器支持 venv 和 ensurepip，推荐 CPython 3.12 x64。

在与离线目标同平台、同 Python 版本的联网机器上准备安装包。只用基础绘图时省略第二条命令。

```sh
python -m pip download --only-binary=:all: --require-hashes -r assets/companion/core.lock -d wheels
python -m pip download --only-binary=:all: --require-hashes -r assets/companion/windows.lock -d wheels
```

把 wheels 目录放到目标机器后使用下列命令。首次从本地安装，第二次复用缓存。

```sh
python scripts/agent.py --managed --offline --wheelhouse wheels plan --source assets/rounded-mount/order.json --output first.json
python scripts/agent.py --managed --offline plan --source assets/rounded-mount/order.json --output second.json
```

## 2026-12-12 验收记录

Linux，Python 3.12.14。清除 PYTHONPATH 后执行 `python -m unittest discover -s tests -v`，139 项全部通过，0 跳过。包括原有 9 项 CADPlan 测试和本次新增的 13 项测试。完整回归环境另有 FreeCADCmd 与 CadQuery。仅复核本次集成可在有基础依赖的环境分别运行以下命令。

```sh
python -m unittest discover -s tests -p "test_companion.py" -v
python -m unittest discover -s tests -p "test_order_cadplan.py" -v
```

- 在无第三方包的空白 Python 环境中运行内置自检，随后分别验证从 PyPI 和本地 wheel 目录自动建立独立环境。再次断网启动后复用缓存生成计划、DXF 和 A3 PDF。
- 8 份随包订单都通过真实 CADPlan 校验和静态预演。损坏运行包、未知操作、基线被改等反例均被拦截。
- Linux 缺少宿主时，开启 `--fallback-dxf` 的样例另出 DXF 并通过独立基线。原生回读保留 NOT_TESTED，进程返回 2。
- Windows x64 Python 3.12 的 9 个 wheel 全部下载并核对 SHA-256。Windows COM、原生绘制、保存、重开和打印均未经本次实机验证。离线预演无法证明 AutoCAD 原生交付成功。
