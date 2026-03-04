# IVD Translation Agent - 完整版

## 功能特性

### 核心功能
- ✅ 三模型复核翻译流水线
- ✅ 词条库自动构建与管理
- ✅ 多模型API支持（OpenAI/Anthropic/Kimi）
- ✅ 增强版语义对齐词条提取

### 新增功能
- ✅ **PDF文档解析** - 自动识别说明书结构
- ✅ **批量翻译任务** - 队列管理、并发执行、结果导出
- ✅ **人工审核流程** - 词条审核、翻译审核、审核统计

## 快速开始

### 1. 安装依赖

```bash
cd ivd_translation_agent
pip install -r requirements.txt --break-system-packages
```

### 2. 配置API密钥

```bash
export OPENAI_API_KEY="sk-..."
export ANTHROPIC_API_KEY="sk-ant-..."
```

### 3. 启动专业版Web界面

```bash
python web_ui_pro.py
```

访问 http://localhost:7860

## 功能详解

### PDF文档解析

```python
from pdf_parser import PDFDocumentParser

parser = PDFDocumentParser()

# 解析PDF
doc = parser.parse_pdf("说明书.pdf")

print(f"标题: {doc.title}")
print(f"章节数: {len(doc.sections)}")

for section in doc.sections:
    print(f"{section.section_type.value}: {section.title}")
    print(section.content)
```

支持的章节类型：
- 产品名称、包装规格、预期用途
- 检验原理、主要组成成分
- 储存条件及有效期、适用仪器
- 样本要求、检验方法、检验结果的解释
- 检验方法的局限性、产品性能指标
- 注意事项、警告、参考文献、生产企业

### 批量翻译任务

```python
from batch_manager import BatchTranslationManager, TaskPriority

# 创建管理器
manager = BatchTranslationManager(pipeline_factory, max_workers=3)

# 创建批量任务
job = manager.create_batch_job(
    name="Q1说明书翻译",
    description="第一季度新产品说明书",
    source_texts=[text1, text2, text3, ...],
    target_language="en",
    regulatory_region="CE",
    priority=TaskPriority.HIGH
)

# 启动任务
manager.start_batch(job.job_id)

# 查看状态
status = manager.get_job_status(job.job_id)
print(f"进度: {status['progress']*100}%")

# 导出结果
json_result = manager.export_results(job.job_id, "json")
xlsx_file = manager.export_results(job.job_id, "xlsx")
```

### 人工审核流程

```python
from human_review import HumanReviewManager

manager = HumanReviewManager(terminology_db)

# 自动提交低置信度词条
manager.auto_submit_low_confidence_terms(entries, threshold=0.9)

# 审核词条
manager.review_terminology(
    item_id="term_review_xxx",
    reviewer="审核员A",
    action="modify",  # approve, reject, modify
    final_en="Corrected Translation",
    comment="术语应使用标准表达"
)

# 获取审核统计
stats = manager.get_statistics()
print(f"待审核: {stats['total_pending']}")
```

## Web界面功能

### 📝 单条翻译
- 输入待翻译文本
- 选择目标语言和法规区域
- 查看三模型复核过程
- 获取最终译文和详细报告

### 📄 PDF解析
- **单文档解析**: 上传PDF，自动识别章节结构
- **术语提取**: 上传中英文对照PDF，自动提取术语

### 📦 批量翻译
- **创建任务**: 批量提交多个翻译任务
- **任务管理**: 启动任务、查看进度、查看详细结果
- **结果导出**: 支持JSON/CSV/XLSX格式

### ✅ 人工审核
- **审核统计**: 实时查看待审核项统计
- **词条审核**: 审核低置信度词条（通过/拒绝/修改）
- **翻译审核**: 审核有问题的翻译结果

### 📚 词条库管理
- 查看词条列表
- 手动添加词条
- 从文档导入词条

## 项目结构

```
ivd_translation_agent/
├── ivd_translator.py          # 核心翻译逻辑
├── model_clients.py           # 多模型API客户端
├── enhanced_extractor.py      # 增强版词条提取
├── pdf_parser.py              # PDF文档解析 ⭐新增
├── batch_manager.py           # 批量任务管理 ⭐新增
├── human_review.py            # 人工审核流程 ⭐新增
├── web_ui.py                  # 基础Web界面
├── web_ui_pro.py              # 专业版Web界面 ⭐新增
├── requirements.txt           # 依赖列表
├── .env.example               # 环境变量模板
├── README.md                  # 本文件
└── examples/                  # 示例文档
```

## 支持的模型提供商

| 提供商 | 模型示例 | 用途建议 |
|--------|---------|---------|
| OpenAI | gpt-4, gpt-4-turbo | 初译/终审 |
| Anthropic | claude-3-opus, claude-3-sonnet | 校核 |
| Kimi | kimi-k2.5 | 初译/校核 |

## 工作流程

```
┌─────────────┐    ┌─────────────┐    ┌─────────────┐
│  PDF解析    │───▶│  术语提取   │───▶│  词条审核   │
└─────────────┘    └─────────────┘    └─────────────┘
                                              │
┌─────────────┐    ┌─────────────┐    ┌─────▼───────┐
│  结果导出   │◀───│  翻译审核   │◀───│  批量翻译   │
└─────────────┘    └─────────────┘    └─────────────┘
```

## 注意事项

1. **法规合规**: 本系统辅助翻译，最终译文需经专业法规人员审核
2. **人工确认**: 置信度低于0.9的词条和翻译结果建议人工确认
3. **数据安全**: 医疗文档涉及敏感信息，确保符合数据保护法规
4. **API费用**: 使用真实模型API会产生费用，批量任务请注意控制

## 许可证

MIT License
