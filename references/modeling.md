# 三维建模与跨图核对

确认 SolidCraft MCP 或 solidcraft-cli 可用。已有设计先 inspect_design 并保存工作副本。按任务从上游 skills/ 读取 modeling、editing 或 checking 的指引。MCP 可用 skill_reference 获取对应建模参考。先确认当前版本的命令和参数，再分草图、主体与切除等阶段执行。保留可编辑 .sc；用户要交换模型时另外导出 STEP。

1. 把设计表中的独立尺寸和派生关系表达为命名参数或受约束草图。用统一基准记录方向、孔轴和零件厚度。已有设计优先修改原参数。
2. 在执行前独立预计外包范围和可解析的净体积。分阶段 batch；失败时查看具体步骤并隔离有问题的特征。成功回复后仍要 measure。对孔和凸台，读取 body_topology 的圆柱半径、轴线位置和延伸范围；孔深另核对剖面或体积。
3. 将相同特征映射到二维视图。若图纸使用平移、镜像或第三角/第一角视图变换，显式记录后再比对。比较孔的个数、直径、位置和外形。中心对称件仅看重心或总体积，可能漏掉孔组转角错误。
4. 要求联动时修改一个允许变动的参数，记录应变和应保持的特征，在两个成品中各自读回。独立生成的二维图需要显式重新生成；不要暗示导出的 DXF 与原生三维文件之间有持续关联。对新版输出和已有图纸人工修改的冲突先比对。
5. 如果没有 SolidCraft 后端，可交付已生成的命令脚本，说明仍需建模、导出和测量。STEP 几何交换文件与原生特征历史分别标识。

[SolidCraft 建模技能与参考](https://github.com/tangency-labs/solidcraft/tree/main/skills) · [MCP 接口](https://github.com/tangency-labs/solidcraft/blob/main/docs/mcp.md)
