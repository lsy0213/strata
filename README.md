# Strata

矿井地质资料提取、人工复核和知识库问答平台。目前处于 S4，提供本地复核、证据回查和批处理入库。

## 启动

在项目根目录的 PowerShell 执行：

```powershell
python -m pip install -r requirements.txt
Push-Location web
npm ci
npm run build
Pop-Location
.\start.bat
```

在浏览器打开 http://127.0.0.1:8771/ 。选择样本、记录，回查原图、CAD 局部或表格单元格；确认依据后采纳或退回。工作台仅显示开发组。

原件、冻结清单和历史数据库默认读取与本项目同级的 agent-lab-local，可用环境变量 STRATA_DATA_DIR 指定资料目录。STRATA_OUTPUT_DIR 可指定独立输出目录，避免覆盖首次结果。两者均为绝对路径，真实数据不随代码发布。

## 命令

```powershell
python -B -X utf8 -m tools.poc.verify_s1
python -B -X utf8 -m strata.extract dev
python -B -X utf8 -m tools.verify_s4
```

OCR 另需 requirements-ocr.txt。真实输入和独立签认需本地准备。现有评测基线只能用于历史对照。

## 模块

- strata/ingest 原件登记、哈希与转档定位。
- strata/parse 文档、CAD、柱状图解析。
- strata/extract 入库编排。
- strata/validate 数据校验。
- strata/store SQLite 存储。
- strata/review 复核 API。
- strata/eval 工程评测。
- web 独立复核页面。

详见 [开发计划](docs/plan.md) 和 [验收口径](docs/s1-acceptance.md)。
