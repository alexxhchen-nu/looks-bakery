<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="looks-bakery：用可复用的外观积木烤出生图提示词。类型、风格、配色、参考四块积木拼成一段提示词。">
</p>

<p align="center">
  <a href="README.md">English</a> · <b>简体中文</b> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.es.md">Español</a>
</p>

# looks-bakery

一个 Agent Skill：把图片的“外观”存成可复用的积木，需要时按积木烤出生图提示词。换配色、主体或标题都不用重写，而且每一次修改你的库，都要经过有检查、可恢复的关卡。

## 它解决什么问题

找到喜欢的风格后，能复现它的提示词是一整段长文字。想改其中一处（一个颜色、主体、文字），只能手动重写，而且每改一次风格就偏一点。

## 它怎么工作

把它想成一家面包房。

| 面包房 | looks-bakery | 在哪里 |
| --- | --- | --- |
| 食材 | **风格**（质感、光线、清晰度）和**配色**（命名的颜色组合） | `assets/pack/src/styles`、`palettes` |
| 食谱 | **类型**：组成一段提示词的有序句子（海报、人像） | `assets/pack/src/types` |
| 成品 | **参考**：一条保存下来的外观，带自己的值和图片 | 你的个人库 |
| 烘焙 | **渲染**：把食材填进食谱 | `scripts/render.py` |

公式很简单：

```text
提示词 = 类型里的片段，按顺序排列
         每个 {{槽位}} 的值来自：风格  <  配色  <  参考
```

类型就是一个 YAML 文件，所以新增类别（产品图、界面图、图标集）只是加一个文件，不用改引擎代码。

## 示例

```bash
python scripts/render.py example-poster
python scripts/render.py example-poster --palette teal-pink
```

两次结果的开头几句（目前提示词是中文，因为 `types/*.yml` 里的片段是中文；想用别的语言，新增一个用该语言写片段的类型即可）：

```text
… 上方约 45% 是几乎空白的粉蓝色渐变背景（#7FA6D9），向下过渡为中部的淡奶油黄（#F2E6B0），再过渡到底部的蜜桃色（#F2B38F）…
… 上方约 45% 是几乎空白的青绿色渐变背景（#6CD3BF），向下过渡为中部的淡黄绿色（#D4EBA6），再过渡到底部的粉色（#F4A0AE）…
```

只换了配色。新配色会替换所有出现旧颜色的地方（背景、标题、主体）；版式、主体和措辞保持不变。

## 安装

```bash
npx skills add alexxhchen-nu/looks-bakery -g -y
```

需要 Python 3.10 或更高版本。运行时只用标准库。从 YAML 源文件重新构建内容包才需要 PyYAML，而且只在构建时需要。

## 使用

| 你想 | 运行 |
| --- | --- |
| 列出参考 | `python scripts/render.py --list` |
| 渲染一条，可换配色或风格 | `python scripts/render.py <id> [--palette 名] [--style 名]` |
| 查看某个类型需要哪些字段 | `python scripts/describe.py <类型> --style <风格>` |
| 保存、替换或删除参考和配色 | `python scripts/plan.py create / validate / apply` |
| 检查内容包、你的库和标准结果 | `python scripts/validate.py --golden` |

## 安全写入

只有 `scripts/plan.py` 会写你的库。

1. **create**：把请求变成计划，不写任何东西。
2. **validate**：dry-run。模拟计划完成后的库，显示将发生的变化，并打印计划摘要。
3. **apply**：只有带上你批准的摘要才会执行。计划在批准后被改动，就拒绝执行。

无效的计划不会写入任何内容。被覆盖或删除的内容会移到 `.trash/`，不会直接消失。进度记录在单独的运行状态文件里，所以中断后重新运行，不会重复已完成的步骤。

摘要只能证明“执行的就是批准的那份计划”，不能证明真有人批准过；Skill 里写明了 Agent 必须先问你。

## 你的个人库

你自己的数据放在仓库之外，在 `~/looks-bakery/` 下（用环境变量 `LOOKS_BAKERY_HOME` 可以改位置）：`library/` 存你保存的参考、配色和图片（只想移动它用 `LOOKS_BAKERY_LIBRARY`），`projects/` 放每个任务的项目文件夹（`LOOKS_BAKERY_PROJECTS`）。图片只会复制到那里，不会上传。库里的同名项目会覆盖内容包里的。

## 它不做什么

- 不生成图片。
- 不分析图片。请先用你自己的“图转提示词”分析，再把结果交给这个 Skill 保存。

## 状态

| | |
| --- | --- |
| 测试 | 60 个通过（渲染、校验、受控写入、断点续做） |
| 已验证环境 | Windows 11、Python 3.12 |
| 其他平台 | 未验证 |
| 触发测试和效果测试 | 已写在 `evals/`，还没有用隔离执行者运行 |
| 类型 | `poster`（标题在上、半身主体在下）和 `portrait`；人像示例是合成的 |

## 仓库结构

```text
SKILL.md              Agent 怎么使用它
scripts/              render、describe、validate、plan、build
assets/pack/src/      YAML 源文件：块、类型、风格、配色、示例
assets/pack/dist/     构建出的 pack.json（运行时读取它）
evals/                触发用例、效果用例、标准渲染结果
tests/                回归测试
```

## 扩展

引擎里没有任何地方认识海报、配色或字体。所有会变的东西都以数据登记：

| 想新增 | 怎么做 |
| --- | --- |
| 一个新类别（产品图、界面图、图标集） | 在 `assets/pack/src/types/` 加一个文件 |
| 一种新的部件（例如字体） | 在 `assets/pack/src/kinds.yml` 加几行，再建一个同名目录 |
| 一个风格、配色或参考 | 加一个文件，或用 `plan.py` 加进你的个人库 |

登记过的种类，会自动在 `render.py` 里多出 `--<ref_key>` 选项，在 `plan.py` 里多出 `add_<ref_key>` 动作。

## 开发

```bash
python -m unittest discover tests        # 全部测试
python scripts/build.py                  # 改完 YAML 后重新构建 pack.json
python scripts/build.py --check          # pack.json 过期就失败
```

YAML 里的比例、百分比和尺寸要加引号（`"1:2.00"`），否则会被解析成数字，校验器会拒绝。用 mise 的话：`mise run test`、`mise run check`。

## 许可证

[MIT](LICENSE)
