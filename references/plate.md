# 双孔板配方

仅用于中心对称的矩形平板、两个等径圆形通孔、孔位沿 X 轴排列。无倒角或圆角。坐标原点为底面中心，长度沿 X、宽度沿 Y、厚度沿正 Z。二维交付是包含真实多段线和圆的毫米俯视轮廓。若用户需要完整标注、剖视图、标题栏或有其他特征，走主流程。请勿把俯视图的轴向深度作为二维读回结果。

将已确认的尺寸写入输入 JSON。以下数值仅用于演示。

```json
{"units":"mm","length":100,"width":50,"thickness":8,"spacing":60,"hole_diameter":10}
```

从技能目录调用。dxf 和 check 需要 Python 与 ezdxf，commands 仅用标准库。为每次新输出选择新文件名。

```sh
python scripts/plate.py dxf spec.json top.dxf
python scripts/plate.py check spec.json top.dxf
python scripts/plate.py commands spec.json model.json
solidcraft-cli run model.json --out plate.step
```

仅在要求相应交付时执行该分支。commands 生成 SolidCraft 输入；三维完成条件是实际执行，并核对导出的实体。生成原生设计时在保存 .sc 前确认工作会话与文件名。用 measure 对照独立计算的体积 `(length × width − 2 × π × (hole_diameter/2)²) × thickness` 和外包尺寸，并读回两个孔轴在 X = ±spacing/2、Y = 0 的位置。DXF check 仅核对该配方生成的三实体俯视轮廓和孔，默认数值比对容差 0.000001 mm。若由其他程序导出或增加标注，按该图纸的实际结构选择核对方法。

若把示例孔距从 60 改到 70 mm，两个孔应分别从 X = ±30 移到 ±35 mm；核对两次成品的外形和孔径。用户要求通用工程图、打印或原 DWG 修改时，转入相应上游流程。

### 双孔板可编辑源码与试件

沿用同一份 spec.json，按用户偏好选一个后端。每条生成命令产出一份可独立编辑的建模脚本；改脚本顶部尺寸即可重建。若需继续同步二维与三维，应修改 spec.json 并重新生成两侧文件。向用户一并交付该参数表、生成入口及其依赖的模板，或把再生步骤整理为可直接执行的项目入口。

```sh
python scripts/plate.py cadquery spec.json plate_model.py
python plate_model.py part.step
python plate_model.py part.stl
python plate_model.py fit.stl --coupon
```

OpenSCAD 流程如下。STEP 交付选用支持实体交换的后端。每次导出使用新的目标文件名。

```sh
python scripts/plate.py openscad spec.json plate_model.scad
openscad -o part.stl plate_model.scad
openscad -D coupon=true -o fit.stl plate_model.scad
```

试件取原板左半边，保留一个通孔、原板厚和该端边距，可检验单孔配合。要验证两个孔能否同时对准配件，试件须保留两个孔及中心距。通用原则见 [参数化源码和试件](printing.md)。
