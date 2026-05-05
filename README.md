# 抖音评论分析工具

本工具用于生成抖音平台小说《十日终焉》读者反馈的PDF分析报告，支持自定义数据输入和报告输出。

## 安装

```bash
pip install -r requirements.txt
```

## 使用方法

```bash
# 使用默认配置生成报告
python main.py

# 指定输入数据和输出路径
python main.py --input data/custom_data.json --output reports/my_report.pdf
```

## 输入数据格式

需要提供符合以下结构的JSON文件（示例见`data/sample.json`）：

```json
{
  "basic_info": {
    "book_title": "十日终焉",
    "author": "杀虫队队员",
    ...
  },
  "platform_ratings": [...],
  ...
}
```

## 输出示例

成功执行后将生成PDF报告：

```
✅ 报告生成成功: reports/十日终焉读者反馈分析报告.pdf
📊 文件大小: 98.59 KB
```

## 目录结构

```
├── data/
│   └── sample.json      # 示例数据文件
├── reports/             # 自动生成的报告输出目录
├── main.py              # 主执行脚本
├── analysis.py          # 数据分析模块
├── data_loader.py       # 数据加载模块
├── report_generator.py  # PDF生成模块
└── requirements.txt     # 依赖列表
```

> **注意**：确保系统中存在苹方字体（/System/Library/Fonts/PingFang.ttc），否则将使用默认字体导致中文无法正常显示。