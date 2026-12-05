<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="looks-bakery：用可重複使用的外觀積木烤出生圖提示詞。類型、風格、配色、參考四塊積木組成一段提示詞。">
</p>

<p align="center">
  <a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <b>繁體中文</b> · <a href="README.es.md">Español</a>
</p>

# looks-bakery

一個 Agent Skill：把圖片的「外觀」存成可重複使用的積木，需要時依積木烤出生圖提示詞。換配色、主體或標題都不用重寫，而且每一次修改你的資料庫，都要經過有檢查、可復原的關卡。

## 它解決什麼問題

找到喜歡的風格後，能重現它的提示詞是一整段長文字。想改其中一處（一個顏色、主體、文字），只能手動重寫，而且每改一次風格就偏一點。

## 它如何運作

把它想成一家麵包店。

| 麵包店 | looks-bakery | 位置 |
| --- | --- | --- |
| 食材 | **風格**（質感、光線、清晰度）與**配色**（命名的顏色組合） | `assets/pack/src/styles`、`palettes` |
| 食譜 | **類型**：組成一段提示詞的有序句子（海報、人像） | `assets/pack/src/types` |
| 成品 | **參考**：一筆儲存下來的外觀，附帶自己的值與圖片 | 你的個人資料庫 |
| 烘焙 | **渲染**：把食材填進食譜 | `scripts/render.py` |

公式很簡單：

```text
提示詞 = 類型裡的片段，依順序排列
         每個 {{欄位}} 的值來自：風格  <  配色  <  參考
```

類型就是一個 YAML 檔，所以新增類別（產品圖、介面圖、圖示集）只是加一個檔案，不用改引擎程式碼。

## 範例

```bash
python scripts/render.py example-poster
python scripts/render.py example-poster --palette teal-pink
```

兩次結果的開頭幾句（目前提示詞是中文，因為 `types/*.yml` 裡的片段是中文；想用別的語言，新增一個以該語言撰寫片段的類型即可）：

```text
… 上方约 45% 是几乎空白的粉蓝色渐变背景（#7FA6D9），向下过渡为中部的淡奶油黄（#F2E6B0），再过渡到底部的蜜桃色（#F2B38F）…
… 上方约 45% 是几乎空白的青绿色渐变背景（#6CD3BF），向下过渡为中部的淡黄绿色（#D4EBA6），再过渡到底部的粉色（#F4A0AE）…
```

（範例輸出是簡體中文，與引擎實際輸出一致。）

只換了配色。新配色會取代所有出現舊顏色的地方（背景、標題、主體）；版面、主體與措辭保持不變。

## 安裝

```bash
npx skills add alexxhchen-nu/looks-bakery -g -y
```

需要 Python 3.10 或更新版本。執行時只用標準函式庫。從 YAML 原始檔重新建置內容包才需要 PyYAML，而且只在建置時需要。

## 使用

| 你想 | 執行 |
| --- | --- |
| 列出參考 | `python scripts/render.py --list` |
| 渲染一筆，可更換配色或風格 | `python scripts/render.py <id> [--palette 名稱] [--style 名稱]` |
| 查看某個類型需要哪些欄位 | `python scripts/describe.py <類型> --style <風格>` |
| 儲存、取代或刪除參考與配色 | `python scripts/plan.py create / validate / apply` |
| 檢查內容包、你的資料庫與標準結果 | `python scripts/validate.py --golden` |

## 安全寫入

只有 `scripts/plan.py` 會寫入你的資料庫。

1. **create**：把請求變成計畫，不寫入任何東西。
2. **validate**：dry-run。模擬計畫完成後的資料庫，顯示將發生的變化，並印出計畫摘要。
3. **apply**：只有帶上你核准的摘要才會執行。計畫在核准後被改動，就拒絕執行。

無效的計畫不會寫入任何內容。被覆寫或刪除的內容會移到 `.trash/`，不會直接消失。進度記錄在獨立的執行狀態檔裡，所以中斷後重新執行，不會重複已完成的步驟。

摘要只能證明「執行的就是核准的那份計畫」，不能證明真有人核准過；Skill 裡寫明了 Agent 必須先問你。

## 你的個人資料庫

你自己的資料放在儲存庫之外，在 `~/looks-bakery/` 下（用環境變數 `LOOKS_BAKERY_HOME` 可以改位置）：`library/` 存你儲存的參考、配色與圖片（只想移動它用 `LOOKS_BAKERY_LIBRARY`），`projects/` 放每個任務的專案資料夾（`LOOKS_BAKERY_PROJECTS`）。圖片只會複製到那裡，不會上傳。資料庫裡的同名項目會覆蓋內容包裡的。

## 它不做什麼

- 不生成圖片。
- 不分析圖片。請先用你自己的「圖轉提示詞」分析，再把結果交給這個 Skill 儲存。

## 狀態

| | |
| --- | --- |
| 測試 | 60 個通過（渲染、驗證、受控寫入、中斷續做） |
| 已驗證環境 | Windows 11、Python 3.12 |
| 其他平台 | 未驗證 |
| 觸發測試與效果測試 | 已寫在 `evals/`，尚未用隔離執行者執行 |
| 類型 | `poster`（標題在上、半身主體在下）與 `portrait`；人像範例是合成的 |

## 儲存庫結構

```text
SKILL.md              Agent 如何使用它
scripts/              render、describe、validate、plan、build
assets/pack/src/      YAML 原始檔：區塊、類型、風格、配色、範例
assets/pack/dist/     建置出的 pack.json（執行時讀取它）
evals/                觸發案例、效果案例、標準渲染結果
tests/                迴歸測試
```

## 擴充

引擎裡沒有任何地方認識海報、配色或字型。所有會變的東西都以資料登錄：

| 想新增 | 怎麼做 |
| --- | --- |
| 一個新類別（產品圖、介面圖、圖示集） | 在 `assets/pack/src/types/` 加一個檔案 |
| 一種新的部件（例如字型） | 在 `assets/pack/src/kinds.yml` 加幾行，再建一個同名資料夾 |
| 一個風格、配色或參考 | 加一個檔案，或用 `plan.py` 加進你的個人資料庫 |

登錄過的種類，會自動在 `render.py` 多出 `--<ref_key>` 選項，在 `plan.py` 多出 `add_<ref_key>` 動作。

## 開發

```bash
python -m unittest discover tests        # 全部測試
python scripts/build.py                  # 改完 YAML 後重新建置 pack.json
python scripts/build.py --check          # pack.json 過期就失敗
```

YAML 裡的比例、百分比與尺寸要加引號（`"1:2.00"`），否則會被解析成數字，驗證器會拒絕。使用 mise 的話：`mise run test`、`mise run check`。

## 授權

[MIT](LICENSE)
