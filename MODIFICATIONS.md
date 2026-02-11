# 本分支相对官方 Labelme 的修改说明

本仓库基于 [wkentaro/labelme](https://github.com/wkentaro/labelme)（Image Polygonal Annotation with Python），在 **5.9.1** 基础上增加了 **Ground Truth 叠加与 IoU 实时统计** 功能，用于 instance segmentation 错误标注与 pairwise 评估（如 under/over-segmentation、boundary 等）。

以下仅列出**我们新增或修改**的部分，其余行为与官方 labelme 一致。

---

## 1. 版本与上游

- **当前版本**：`5.9.1`（与 `labelme/__init__.py`、`pyproject.toml` 一致）。
- **上游**：<https://github.com/wkentaro/labelme>。  
  若上游有更新，可自行 merge 或 rebase；本分支仅改动了 `labelme/app.py` 及相关逻辑，无额外依赖。

---

## 2. 新增功能概览

| 功能 | 说明 |
|------|------|
| **GT 文件自动加载** | 打开某张图/JSON 时，自动查找同名的 `*_gt.json` 作为 Ground Truth，并叠加显示。 |
| **COI 命名规则** | 支持 `xxx_coi-<class>_iou<NN>.json` 形式的文件名，自动匹配 `xxx_coi-<class>_gt.json`。 |
| **GT 叠加显示** | GT 以半透明样式叠在图上，标注为 GT1、GT2、…，便于对比。 |
| **逐 shape 的 IoU** | 当前每个 polygon 与 GT 中同 label 的 instance 做最佳匹配，并显示 `GT索引 (IoU)`。 |
| **状态栏 IoU 统计** | 状态栏显示 `Shapes: 当前数/GT数 | IoU: 平均IoU`，编辑时实时更新。 |
| **平均 IoU 计算方式** | 使用 `sum(匹配到的IoU) / max(当前shape数, GT数)`，同时惩罚漏检与过分割。 |

---

## 3. 实现细节（与 Original Labelme 的区分）

### 3.1 GT 文件查找（`_load_ground_truth_overlay`）

- **Original**：无此逻辑，不加载任何 “参考标注” 文件。
- **本分支**：在加载当前图像/JSON 时，根据当前文件路径解析候选 GT 路径并加载：
  - 规则 1：若当前文件为 `xxx.json`，则查找 `xxx_gt.json`。
  - 规则 2：若当前文件名为 **COI 错误标注** 形式 `xxx_coi-<class>_iou<数字>.json`，则先尝试 `xxx_coi-<class>_gt.json`（去掉 `_iou<数字>` 后缀），再回退到 `xxx_gt.json`。
  - 仅在找到且可解析的 `*_gt.json` 存在时加载；否则不显示 GT 叠加，状态栏 IoU 为空。

这样可与 [inst seg](https://github.com/...) 中 `manage_errors.py` 生成的 `*_gt.json`、`*_coi-*_gt.json` 命名一致。

### 3.2 状态栏 IoU 标签（`status_iou`）

- **Original**：无 “IoU” 状态栏，只有 `status_left`、`status_right` 等。
- **本分支**：在 `app.py` 中增加 `self.status_iou`（绿色加粗），显示：
  - `Shapes: n_current / n_gt | IoU: avg_iou`
  - 无 GT 时该标签为空；无当前 shape 时显示 `Shapes: 0/n_gt | IoU: 0.00`。

### 3.3 每个 shape 与 GT 的匹配（`_update_ground_truth_matches`）

- **Original**：无 “当前标注 vs GT” 的匹配与 IoU 计算。
- **本分支**：
  - 将当前画布上每个 shape 转为 mask，与同 label 的 GT shape 的 mask 两两计算 IoU，取最大 IoU 的 GT 作为匹配。
  - 在 shape 上挂载 `_ground_truth_match`、`_ground_truth_annotation_text`（如 `GT2 (0.87)`）。
  - 在左侧 label 列表中，通过 `_set_label_item_text` 在每个 shape 名称后追加金色显示的 `GT索引 (IoU)`。
  - 在 `canvas.newShape`、`canvas.shapeMoved` 时调用 `_update_ground_truth_matches`，实现实时更新。

### 3.4 平均 IoU 计算（`_update_iou_statistics`）

- **Original**：无。
- **本分支**：
  - 公式：`avg_iou = sum(每个已匹配 shape 的 IoU) / max(当前 shape 数, GT 的 shape 数)`。
  - 这样既惩罚 **漏检**（当前数 < GT 数，分子小），也惩罚 **过分割**（当前数 > GT 数，分母大）。

### 3.5 GT 叠加样式（`_style_ground_truth_shape`）

- **Original**：无 “GT 叠加层”。
- **本分支**：GT 的 shape 以半透明、固定线宽等样式绘制在 canvas 上，与可编辑的当前标注区分开（仅展示，不可编辑）。

---

## 4. 涉及文件

- **仅修改/扩展**：`labelme/app.py`  
  - 新增：`_load_ground_truth_overlay`、`_style_ground_truth_shape`、`_shape_to_mask_array`、`_compute_iou`、`_update_ground_truth_matches`、`_update_iou_statistics`、`status_iou` 的创建与更新，以及 `_set_label_item_text` 中对 `_ground_truth_match` 的显示。
- **未改**：`labelme/__init__.py`（仅版本号与上游一致即可）、`labelme/_label_file.py`、其他 CLI/widget 等。  
  - `create_labelme_format_gt.py`（若在 inst seg 仓库）使用的是官方 `LabelFile` 与 `__version__`，与本分支的 GT 加载逻辑兼容。

---

## 5. 使用方式（与本分支相关）

1. **准备 GT 文件**：在同一目录下放置 `xxx_gt.json`（或 COI 场景下的 `xxx_coi-<class>_gt.json`），格式与 labelme 标准 JSON 一致。
2. **打开标注**：`labelme <图像或 xxx.json>`；若存在对应 `*_gt.json`，会自动加载并在状态栏显示 IoU。
3. **编辑**：增删改 polygon 时，状态栏与左侧列表中的 IoU 会实时更新。

可与 inst seg 仓库中的 `setup_gt_files.py`、`manage_errors.py` 配合使用，用于生成/恢复 `*_gt.json` 并在本分支 labelme 中查看与编辑。

---

## 6. 与 Original Labelme 的兼容性

- 不提供 `*_gt.json` 时，行为与官方 labelme 一致（无 GT 叠加、无 IoU 显示）。
- 标注保存格式与官方完全一致，仅增加 “加载同名 _gt 文件并显示” 的语义，便于做 instance segmentation 质量评估与 pairwise 数据制作。
