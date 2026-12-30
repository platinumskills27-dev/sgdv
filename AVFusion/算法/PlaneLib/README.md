# PlaneLib · pl-1.0

[空客机型手册目录](https://www.aircraft.airbus.com/en/customer-care/fleet-wide-care/airport-operations-and-aircraft-characteristics/aircraft-characteristics)和[波音机场规划资料](https://www.boeing.com/commercial/airports/plan-manuals)提供基本构型和尺寸。本库覆盖项目已有的 13 个分类标签及相近构型。未收录所有运营机型、改装方案与翼梢选装件。型号范围与分类器的训练范围分别版本化。

## 数据解释

- [catalog.json](catalog.json) 记录 34 个型号条目，按 10 个系列归并。每项的 document 和 pages 指向 sources 的原始 PDF 与从 1 开始的物理页码。下载的手册由 SHA-256 标识版本，更新时须重新核对图号和数值。别名只指向同一记录，不能重复计票。
- reference_m 存储标称机长 length、翼展 span、鼻尖至前起落架轮轴的水平距离 nose_to_nlg 和机身外宽 fuselage_width。数值为以米计的闭区间。不同视图、翼挠度、发动机或改型导致的多个标称值取包络。这些值不表示识别误差或每架飞机的现场测量。family_proxy 表示同系列借用值，不能据此排除候选。
- profiles 是从俯视图估计的机鼻渐扩曲线。按该图的机长标尺，从鼻尖沿纵轴向后 1、2、4 米读轮廓全宽。统一把 PDF 长边渲染到 1080 像素，在目标列左右各 1 像素的带内读外缘。对蓝色和浅黄色图层分别按轮廓线与填色区域取边界。单像素约 0.13 至 0.18 米，数字保留两位仅便于复算。图纸非精密 CAD，图示比例、线宽、遮挡和同系列差别均会影响结果。共用曲线只能参与软比较。
- [mesh_truth.json](mesh_truth.json) 单独归档 39 个 Blender 对象的 13 组网格实测真值，按顶点摘要追溯。来自既有北京资产 geometry.json，按整机局部轴量取，鼻轮几何未通过时写 null。重新生成可运行 `.venv/bin/python -m 算法.PlaneLib.ground_truth /dev/shm/avfusion-assets/geometry.json 输出文件`。推理只加载厂家库，禁止读取测试真值、按场景查答案或用仿真尺寸替换厂家值。
- 机型标签按既有系统兼容。A350F 对应手册 A350-1000F，B757-200F 以 757-200PF 外形作参考。客货构型、航程版本等可能同形，单靠这些尺寸无法可靠区分。A340-500 和 A340-600 的机身外宽参考同系列截面。B777-200ER 的机鼻和机身宽度参考 200 系列图，另可核对[波音 777 技术参数](https://www.boeing.com/Commercial/777)。

## 子型号索引

以下均以米计。型号链接直达官网手册，来源页码包括侧视、俯视或截面图。星号标出同系列借用的截面或机鼻数据。

|子型号|机型|机长|翼展|鼻尖至前轮轴|机身宽|手册页|
|---|---|---:|---:|---:|---:|---|
|[A330-200](https://mediaassets.airbus.com/pm_38_947_947445-4pkcw1ooov.pdf?fileName=ac-a330-dec-2026.pdf#page=63)|A330|58.37–59.00|60.30|6.67|5.64|63, 64, 65, 103|
|[A330-200F](https://mediaassets.airbus.com/pm_38_947_947445-4pkcw1ooov.pdf?fileName=ac-a330-dec-2026.pdf#page=71)|A330|58.36–58.82|60.30|6.67|5.64|71, 72, 103|
|[A330-300](https://mediaassets.airbus.com/pm_38_947_947445-4pkcw1ooov.pdf?fileName=ac-a330-dec-2026.pdf#page=61)|A330|63.67–63.70|60.30|6.67|5.64|61, 62, 103|
|[A330-800](https://mediaassets.airbus.com/pm_38_947_947445-4pkcw1ooov.pdf?fileName=ac-a330-dec-2026.pdf#page=68)|A330|58.36–58.82|64.00|6.67|5.64|68, 69, 103|
|[A330-900](https://mediaassets.airbus.com/pm_38_947_947445-4pkcw1ooov.pdf?fileName=ac-a330-dec-2026.pdf#page=66)|A330|63.66–63.69|64.00|6.67|5.64|66, 67, 103|
|[A340-200](https://mediaassets.airbus.com/pm_38_947_947439-n8sqa3xb3t.pdf?fileName=ac-a340-200-300-dec-2026.pdf#page=41)|A340|59.39–59.42|60.30|6.67|5.64|41, 42, 59|
|[A340-300](https://mediaassets.airbus.com/pm_38_947_947439-n8sqa3xb3t.pdf?fileName=ac-a340-200-300-dec-2026.pdf#page=39)|A340|63.66–63.69|60.30|6.67|5.64|39, 40, 59|
|[A340-500](https://mediaassets.airbus.com/pm_38_947_947436-qwgyab6qjo.pdf?fileName=ac-a340-500-600-dec-2026.pdf#page=43)|A340|67.33–67.93|63.45|6.58|5.64*|43, 44, 60|
|[A340-600](https://mediaassets.airbus.com/pm_38_947_947436-qwgyab6qjo.pdf?fileName=ac-a340-500-600-dec-2026.pdf#page=41)|A340|74.77–75.36|63.45|6.58|5.64*|41, 42, 60|
|[A350-900](https://mediaassets.airbus.com/pm_38_916_916746-gxtwm2qvq4.pdf?fileName=a350-aircraft-characteristics-airport-and-maintenance-planning.pdf#page=50)|A350|66.61–66.80|64.75|4.63|5.96|50, 51|
|[A350-1000](https://mediaassets.airbus.com/pm_38_916_916746-gxtwm2qvq4.pdf?fileName=a350-aircraft-characteristics-airport-and-maintenance-planning.pdf#page=52)|A350|73.59–73.79|64.75|4.63|5.96|52, 53|
|[A350F](https://mediaassets.airbus.com/pm_38_916_916746-gxtwm2qvq4.pdf?fileName=a350-aircraft-characteristics-airport-and-maintenance-planning.pdf#page=54)|A350|70.42–70.61|64.75|4.63|5.96|54, 55|
|[A380-800](https://mediaassets.airbus.com/pm_38_947_947448-2ahmdopq8d.pdf?fileName=airbus-commercial-aircraft-ac-a380-dec-2026.pdf#page=34)|A380|72.57–72.73|79.75|4.97|7.14|34, 35|
|[B747-400](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/747-400_Rev_F.pdf#page=31)|B747|70.67|64.44–64.92|7.75|6.50|31|
|[B757-200](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/757_Rev_H.pdf#page=20)|B757|47.32|38.05|5.89|3.76|20|
|[B757-200F](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/757_Rev_H.pdf#page=20)|B757|47.32|38.05|5.89|3.76|20|
|[B757-300](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/757_Rev_H.pdf#page=21)|B757|54.43|38.06|5.89|3.76|21|
|[B767-200](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/767_REV_K.pdf#page=28)|B767|48.51|47.57|4.55|5.03|28|
|[B767-200ER](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/767_REV_K.pdf#page=28)|B767|48.51|47.57|4.55|5.03|28|
|[B767-300](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/767_REV_K.pdf#page=29)|B767|54.94|47.57|4.55|5.03|29|
|[B767-300ER](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/767_REV_K.pdf#page=29)|B767|54.94|47.57|4.55|5.03|29|
|[B767-300F](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/767_REV_K.pdf#page=30)|B767|54.94|47.57|4.55|5.03|30|
|[B767-400ER](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/767_REV_K.pdf#page=31)|B767|61.37|51.92|4.56|5.03|31|
|[B777-200](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/777-200-200ER-300_Rev_E.pdf#page=20)|B777|63.73|60.93|5.89|6.20|20|
|[B777-200ER](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/777-200-200ER-300_Rev_E.pdf#page=20)|B777|63.73|60.93|5.89*|6.20*|20|
|[B777-300](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/777-200-200ER-300_Rev_E.pdf#page=21)|B777|73.86|60.93|5.89|6.20|21|
|[B777-200LR](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/777-200LR-300ER-F_Rev_G.pdf#page=17)|B777|63.73|64.80|5.89|6.20|17|
|[B777-300ER](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/777-200LR-300ER-F_Rev_G.pdf#page=18)|B777|73.86|64.80|5.89|6.20|18|
|[B777F](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/777-200LR-300ER-F_Rev_G.pdf#page=19)|B777|63.73|64.80|5.89|6.20|19|
|[B787-8](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/787_ACAP_Rev_Q.pdf#page=21)|B787|56.72|60.12|5.41|5.77|21|
|[B787-9](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/787_ACAP_Rev_Q.pdf#page=22)|B787|62.81|60.12|5.41|5.77|22|
|[B787-10](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/787_ACAP_Rev_Q.pdf#page=23)|B787|68.30|60.12|5.41|5.77|23|
|[MD-11](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/MD11.pdf#page=12)|MD-11|61.20–61.60|51.97|8.50|6.00–6.02|12, 13, 14, 22|
|[MD-11F](https://www.boeing.com/content/dam/boeing/v2/airports/acaps/MD11.pdf#page=12)|MD-11|61.20–61.60|51.97|8.50|6.00–6.02|12, 13, 14, 22|
