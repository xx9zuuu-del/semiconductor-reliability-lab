# 半导体器件可靠性测试数据管理系统

在本机管理器件可靠性试验。支持 CSV 和 XLSX 导入、样品配对、重测选用、失效确认、多阶段对比、静态参数分布分析、Excel 报告和按型号拼接的 Word 可靠性测试报告。

## 启动

在项目根目录使用带 SQLite 的 Python 3 环境运行以下命令。

```powershell
python -m pip install -r requirements.txt
python app.py --open
```

打开 [本机页面](http://127.0.0.1:8765/)。首次访问试验列表会创建本地数据库。Windows 也可双击 `启动系统.cmd`，脚本依次查找项目下的 `.venv\Scripts\python.exe`、`D:\Anaconda\python.exe` 和 PATH 中的 Python。依赖需安装在实际启动的环境中。

Excel 导出由 Python 的 openpyxl 直接生成，无需 Node.js 或 `@oai/artifact-tool`；导出后仍可在 Excel 中重算、筛选和打印。器件级 Word 可靠性报告由 python-docx 生成，可选趋势图使用 matplotlib，均包含在 requirements.txt 中。

## 使用

- 从“导入数据”选取文件，核对型号、批次和阶段后入库。在试验中核对编号、选用测次并确认失效。
- 从“参数分析”添加同条件的静态参数，按批次绘制，或将指定批次与历史总体比较。
- 从顶部“可靠性报告”或首页型号行的“可靠性报告”进入，按型号添加可靠性试验项目（同项目多批次合并统计），保存草稿并生成 Word 报告。
- [系统使用手册](docs/系统使用手册.md) · [设计文档](docs/设计文档.md) · [验收与待办](docs/待办事项.md)

## 数据与测试

数据库默认保存在 `local/lab.sqlite`。迁移试验记录请使用系统的备份与恢复功能。仓库不包含原始数据、业务库、生成的报告和备份。

在未导入任何业务数据的环境中，可用合成数据运行画布测试。

```powershell
python -m unittest test_distribution
```

运行 `python -m unittest test_lab test_distribution test_retest test_qual` 可验证公开版。运行 `python examples.py` 可在 `outputs/demo` 生成合成 CSV 和示例工作簿。练习时可运行 `python app.py --db local/practice.sqlite --port 8766 --open`，与日常试验隔离。
