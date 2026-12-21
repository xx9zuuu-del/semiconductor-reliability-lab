# 半导体器件可靠性测试数据管理系统

在本机管理器件可靠性试验。支持 CSV 和 XLSX 导入、样品配对、重测选用、失效确认、多阶段对比、静态参数分布分析和 Excel 报告。

## 启动

在项目根目录使用带 SQLite 的 Python 3 环境运行以下命令。

```powershell
python -m pip install -r requirements.txt
python app.py --open
```

打开 [本机页面](http://127.0.0.1:8765/)。首次访问试验列表会创建本地数据库。Windows 也可双击 `启动系统.cmd`，脚本优先使用 `D:\Anaconda\python.exe`，找不到时使用 PATH 中的 Python。使用其他虚拟环境时建议直接运行上面的命令。

Excel 导出需要能加载 `@oai/artifact-tool` 的 Node.js 环境。程序依次查找 `REPORT_NODE` 指定的可执行文件、当前用户的 Codex 桌面运行时和 PATH 中的 Node.js。该依赖未随仓库分发，缺少它时仍可使用导入、对比和画布。

## 使用

- 从“导入数据”选取文件，核对型号、批次和阶段后入库。在试验中核对编号、选用测次并确认失效。
- 从“参数分析”添加同条件的静态参数，按批次绘制，或将指定批次与历史总体比较。
- [系统使用手册](docs/系统使用手册.md) · [设计文档](docs/设计文档.md) · [验收与待办](docs/待办事项.md)

## 数据与测试

数据库默认保存在 `local/lab.sqlite`。迁移试验记录请使用系统的备份与恢复功能。仓库不包含原始数据、业务库、生成的报告和备份。

在未导入任何业务数据的环境中，可用合成数据运行画布测试。

```powershell
python -m unittest test_distribution
```

完整回归中的部分用例还需要本机原始样本、Edge、Playwright 或 Excel。练习时可运行 `python app.py --db local/practice.sqlite --port 8766 --open`，与日常试验隔离。
