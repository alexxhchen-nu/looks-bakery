---
name: looks-bakery
description: "把图片风格、配色、版式存成可复用的参考，并按块渲染生图提示词。当用户要保存反推结果、复用已存的风格、配色或人像参考并换配色、主体、人物重新生成提示词，或列出、校验、删除、恢复已存内容时使用。不用于凭空写提示词、直接生图或反推图片。"
metadata:
  version: "0.2.1"
---

# looks-bakery

## 目标

让一种视觉风格存一次、反复用：把参考图的版式、配色、主体和质感存成结构化的“参考”，之后换配色、主体或文字都能得到一致的提示词。写入个人库前有程序校验和批准关卡。

## 概念

- **类型**：这类图怎么拼成提示词（现有海报、人像）。
- **风格**：一组外观默认值（质感、光线、清晰度）。
- **配色**：命名的配色对象，和风格分开。
- **参考**：具体一张图的字段值。
- **个人库**：用户自己的参考和配色，默认 `~/looks-bakery/library`，环境变量 `LOOKS_BAKERY_LIBRARY` 可改；`LOOKS_BAKERY_HOME` 可整体移动 `~/looks-bakery/`（它下面还有 `projects/`）。个人库不随 Skill 发布。

`<python>` 指 Python 3.10 以上：macOS 和 Linux 用 `python3`，Windows 用 `py -3`。

## 开始前（静默完成）

1. 运行 `<python> scripts/validate.py`。失败就把报错原样告诉用户，不继续。
2. 缺少 `assets/pack/dist/pack.json` 时运行 `<python> scripts/build.py`。构建需要 PyYAML，没有时用 `uv run --with pyyaml python scripts/build.py`。

## 判断用户要什么

| 用户要 | 走 |
| --- | --- |
| 用已有参考出提示词，或换配色、换风格 | 渲染（只读） |
| 保存新参考，改或删参考，新增配色 | 受控写入 |
| 新增类型、风格，或登记一种新的部件（例如字体） | 维护内容包 |

## 渲染（只读）

1. 用户没给 id 时运行 `<python> scripts/render.py --list`。
2. 运行 `<python> scripts/render.py <id> [--palette 名] [--style 名]`，把输出的整段提示词交给用户。不改写，不补细节。
3. 报错时原样转述缺什么。不自己补值。

## 受控写入（不得绕过）

只有 `scripts/plan.py` 能写个人库里的参考、部件和图片。不要手工创建、修改或删除这些文件。唯一例外是标准渲染结果 `<库>/golden/`：它是可重新生成的检查产物，由 `validate.py --update-golden` 生成，不覆盖已有文件，除非加 `--overwrite`。

1. 运行 `<python> scripts/describe.py <类型> --style <风格>` 看要填哪些字段。值只来自用户提供的内容，或图片里可见的事实；缺的字段向用户要，不编造。
2. 把请求写成 JSON，放在工作目录，不放进库。格式见 `scripts/plan.py` 文件头。
3. 运行 `plan.py create` 再 `plan.py validate`。校验失败就修改请求并重新生成，不带着错误继续。
4. 把 dry-run 报告和计划摘要告诉用户，等明确同意。覆盖和删除要说明旧版本会备份到库里的 `.trash`。没有同意不运行 apply。
5. 运行 `plan.py apply <计划> --approved-digest <摘要>`，摘要必须是用户同意的那份。计划改过就回到第 3 步。
   恢复误删或被覆盖的内容：先运行 `plan.py trash` 列出备份，再在请求里写 `{"action": "restore_<种类>", "name": "<名字>", "from": "<备份条目名>"}`，同样走 create、validate、批准、apply。备份不会被动，目标已存在时现有版本先备份。
6. 中断后用同样的命令重新运行 apply，只会继续未完成的操作。
7. 存好后运行 `validate.py --golden`。要固定新参考的标准结果，让用户看过渲染结果，再运行 `validate.py --update-golden <id>`。

## 维护内容包

改 `assets/pack/src/` 下的 YAML，然后依次运行 `build.py`、`validate.py --golden`、`<python> -m unittest discover tests`。比例、百分比、尺寸一律加引号。只有确认标准结果的变化是有意的，才用 `--overwrite` 更新。

新增一种部件不用改引擎：在 `assets/pack/src/kinds.yml` 登记一行（`ref_key`、校验器、合并顺序），再建一个同名目录放它的 YAML 文件。登记后，`--<ref_key>` 命令行选项和 `plan.py` 的 `add_<ref_key>` 动作会自动出现。新增类别（例如产品图）只需要在 `types/` 加一个文件。

版式数据：类型文件可以带 `ratios`（支持的比例，写成 宽:高，例如 `9:16`，参考的 `ratio` 要在 10% 以内）和 `regions`（区域，`bbox` 是 `[y_min, x_min, y_max, x_max]`，0–1000 网格）。`slot_defaults` 把区域换算成文字里的百分比，例如 `{{region.calm.height}}`。参考条目可以用 `regions` 只改某个区域的 `bbox`，直接写 `top_share` 之类字段仍然优先。

## 阶段完成后的下一步

最多列三条，第一条标“推荐”，用户回复编号选择。

| 刚完成 | 可提示的下一步 | 代价 |
| --- | --- | --- |
| 渲染 | 换配色重渲染（推荐）；存成新参考 | 几秒；存入需要批准 |
| 存入 | 固定标准结果；换配色再存一条 | 多一次批准 |
| 维护 | 运行全部测试 | 几秒 |

## 边界

- 不生成图片，不反推图片。反推结果作为输入由用户或其他能力提供。
- 图片只复制到个人库，不读取内容，不上传。
- 图片版权不属于本 Skill，个人库不随 Skill 发布。

## 兼容性

已验证：Windows 11、Python 3.12。其他平台未验证。运行时只用标准库，构建才需要 PyYAML。

## 资源

- `scripts/`：`render.py`、`describe.py`、`validate.py`、`plan.py`、`build.py`，用法在各文件开头。
- `assets/pack/src/`：内容包源文件，`kinds.yml` 是部件种类注册表；`assets/pack/dist/pack.json` 是构建产物。
- `evals/`：触发与效果测试，`evals/golden/` 是标准渲染结果。
- `tests/`：回归测试。
