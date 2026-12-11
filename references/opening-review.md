# 从建筑原图核对门窗标记

当交付范围包含建筑平面图门窗位置时，将门、窗中心分别画为两个专用模型空间图层上的可见 CIRCLE。圆是定位标记，可与墙体等其他图层同图交付。每个开口的复核依据应来自原图、已批准的门窗表或第二位审图者。由首稿订单反推的清单会复制首稿的遗漏。

## 运行随包样例

从技能根目录执行，使用新的输出目录。样例原图上有一个门和两个窗。以下命令同时绘图、回读、预览并核对来源。

```sh
python scripts/draft.py assets/opening-review/order.json opening-v1 --openings assets/opening-review/register.json --openings-sha256 66ed1f003e8fb7e6bef51f320ade20c1584601cad93476daa91998f7f9a9e63d --opening-image assets/opening-review/plan.png
```

同一组参数也适用于原有的分题 draw.py/check.py 作业，且可与工程基线参数一起使用。旧命令可以照常运行。未请求原图核对时，report.json 中的 opening_review.status 为 NOT_REQUESTED。

## 登记自己的图纸

1. 将所需图页按确认的裁切和方向保存为一张 PNG。按这张图的像素网格登记全部开口，左上为原点，向右为正 X，向下为正 Y。多页或不同坐标系分别运行。
2. 使用独立清单的原始字节 SHA-256，单独保管摘要。复核者同时确认开口覆盖范围、图号、原图摘要、像素比例、原点、图层及位置容差。标出仍有争议的位置或符号。清单例见 [register.json](../assets/opening-review/register.json)，对应的 [原图](../assets/opening-review/plan.png)。
3. 用成品自身的模型坐标绘图。当前登记支持与模型轴对齐的图页，模型 X = origin[0] + 像素 X × units_per_pixel，模型 Y = origin[1] − 像素 Y × units_per_pixel。倾斜扫描件先生成经校正并获确认的图页，再登记其摘要。tolerance_px 是中心的最大欧氏距离，交由项目确定。
4. 所有登记项都有唯一 id、kind（door 或 window）和 pixel。sheet 定位到图号、楼层、图页和修订。units 使用 DXF 的 $INSUNITS 代码。两个图层分别专用于门标记与窗标记。清单至少含一个开口，某一个类别可以为零。pending_review 填未解决的问题；全部解决后填空数组。

## 读报告

opening_review.categories 按门窗类别分别列出登记数量、实有标记数、一对一匹配数、每项的原图坐标与 DXF 句柄、实测中心、像素偏差和多余标记。普通块实例可记录插入路径。同类且在容差内才可匹配，一个标记最多匹配一个开口。隐藏标记、错层、错位、缺失和多画均会影响验收。报告中的图号、图像、清单和 DXF 指纹用于回查实际被测文件。

发现可确定的偏差时，该核对返回 FAILED。标记层含无法量取的实体、块表示或清单仍有未决项时，会返回 REVIEW_REQUIRED。原图摘要、清单摘要、坐标单位等输入无法验证时，报告保留 NOT_TESTED 及出错原因。命令在这些情况下返回非零，仅留下同级失败诊断，使用新输出目录提交更正版。

PASSED 表示成品专用图层的可见圆心与已登记的原图门窗类别和中心全部匹配。清单的完整性依赖独立审图。墙体和洞口轮廓、净宽、门扇方向、标高、剖面关系及打印版面应分别登记并核对。这个步骤不会从 PNG 自动识别门窗，也不会授予工程放行。
