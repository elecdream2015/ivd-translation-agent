# 增强版Web界面 - 集成PDF解析、批量任务、人工审核

import os
import json
import gradio as gr
from typing import List, Dict, Optional
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ivd_translator import (
    TerminologyDatabase, TermEntry, TermType, TranslationPipeline
)
from enhanced_extractor import EnhancedTerminologyExtractor
from model_clients import ModelClientFactory
from pdf_parser import PDFDocumentParser, DocumentBatchProcessor
from batch_manager import BatchTranslationManager, TaskPriority
from human_review import HumanReviewManager, ReviewStatus

# 全局状态
DB_PATH = "terminology_db.json"
db = TerminologyDatabase(DB_PATH)
review_manager = HumanReviewManager(db)

# 模型配置
MODEL_CONFIGS = {
    "model_a": {"provider": "openai", "model": "gpt-4", "api_key": os.getenv("OPENAI_API_KEY", "")},
    "model_b": {"provider": "anthropic", "model": "claude-3-opus-20240229", "api_key": os.getenv("ANTHROPIC_API_KEY", "")},
    "model_c": {"provider": "openai", "model": "gpt-4", "api_key": os.getenv("OPENAI_API_KEY", "")},
}

# 批量任务管理器
def create_pipeline_factory():
    """创建流水线工厂"""
    def factory():
        from web_ui import RealModelA_Translator, RealModelB_Reviewer, RealModelC_FinalReviewer
        pipeline = TranslationPipeline(db)
        
        if MODEL_CONFIGS["model_a"]["api_key"]:
            pipeline.model_a = RealModelA_Translator(MODEL_CONFIGS["model_a"])
        if MODEL_CONFIGS["model_b"]["api_key"]:
            pipeline.model_b = RealModelB_Reviewer(MODEL_CONFIGS["model_b"])
        if MODEL_CONFIGS["model_c"]["api_key"]:
            pipeline.model_c = RealModelC_FinalReviewer(MODEL_CONFIGS["model_c"])
        
        return pipeline
    return factory

batch_manager = BatchTranslationManager(create_pipeline_factory(), max_workers=2)

# ==================== PDF解析功能 ====================

def parse_pdf_file(file_obj, language: str = "auto"):
    """解析PDF文件"""
    if file_obj is None:
        return "请先上传PDF文件", ""
    
    try:
        parser = PDFDocumentParser()
        
        # 保存上传的文件
        if hasattr(file_obj, 'name'):
            file_path = file_obj.name
        else:
            return "文件格式错误", ""
        
        doc = parser.parse_pdf(file_path)
        
        # 格式化输出
        output = f"""## 解析结果

**文档标题**: {doc.title}
**检测语言**: {parser.language}
**章节数**: {len(doc.sections)}

### 元数据
```json
{json.dumps(doc.metadata, ensure_ascii=False, indent=2)}
```

### 章节列表
"""
        for section in doc.sections:
            output += f"\n**{section.section_type.value}**: {section.title}\n"
            output += f"```\n{section.content[:200]}...\n```\n"
        
        # 返回结构化数据供后续使用
        structured_data = json.dumps({
            "title": doc.title,
            "sections": [
                {"type": s.section_type.value, "title": s.title, "content": s.content}
                for s in doc.sections
            ],
            "metadata": doc.metadata
        }, ensure_ascii=False)
        
        return output, structured_data
    
    except Exception as e:
        return f"解析错误: {str(e)}", ""

def extract_terms_from_pdf(cn_file, en_file):
    """从PDF提取术语"""
    if cn_file is None or en_file is None:
        return "请上传中英文PDF文件"
    
    try:
        parser = PDFDocumentParser()
        extractor = EnhancedTerminologyExtractor(db)
        processor = DocumentBatchProcessor(parser)
        
        cn_path = cn_file.name if hasattr(cn_file, 'name') else ""
        en_path = en_file.name if hasattr(en_file, 'name') else ""
        
        terms = processor.extract_terminology_from_batch(
            [cn_path], [en_path], extractor
        )
        
        # 添加到词条库
        added = 0
        for term in terms:
            if not db.get_term_by_cn(term.source_cn):
                db.add_term(term)
                added += 1
        db.save()
        
        # 自动提交低置信度词条审核
        low_conf_terms = review_manager.auto_submit_low_confidence_terms(
            [t.to_dict() for t in terms]
        )
        
        output = f"""## 提取结果

- 识别术语: {len(terms)} 个
- 新增词条: {added} 个
- 提交审核: {len(low_conf_terms)} 个（低置信度）

### 提取的术语
"""
        for term in terms[:20]:  # 显示前20个
            status = "✓" if term.verified else "?"
            output += f"{status} **{term.source_cn}** -> {term.target_en} ({term.term_type.value}, 置信度:{term.confidence:.2f})\n"
        
        if len(terms) > 20:
            output += f"\n... 还有 {len(terms) - 20} 个术语"
        
        return output
    
    except Exception as e:
        return f"提取错误: {str(e)}"

# ==================== 批量任务功能 ====================

def create_batch_job(name: str, description: str, texts: str,
                    target_lang: str, regulatory: str, priority: str):
    """创建批量翻译任务"""
    if not name or not texts:
        return "请输入任务名称和待翻译文本", None
    
    try:
        text_list = [t.strip() for t in texts.split("\n---\n") if t.strip()]
        
        priority_map = {
            "普通": TaskPriority.NORMAL,
            "高": TaskPriority.HIGH,
            "紧急": TaskPriority.URGENT,
            "低": TaskPriority.LOW
        }
        
        job = batch_manager.create_batch_job(
            name=name,
            description=description,
            source_texts=text_list,
            target_language=target_lang,
            regulatory_region=regulatory,
            priority=priority_map.get(priority, TaskPriority.NORMAL)
        )
        
        return f"✓ 批量任务创建成功\n- 任务ID: {job.job_id}\n- 任务数: {job.total_tasks}", job.job_id
    
    except Exception as e:
        return f"创建失败: {str(e)}", None

def start_batch_job(job_id: str):
    """启动批量任务"""
    if not job_id:
        return "请输入任务ID"
    
    try:
        success = batch_manager.start_batch(job_id)
        if success:
            return f"✓ 任务 {job_id} 已启动"
        else:
            return f"✗ 任务启动失败，请检查任务ID和状态"
    except Exception as e:
        return f"启动错误: {str(e)}"

def get_batch_status(job_id: str):
    """获取批量任务状态"""
    if not job_id:
        return "请输入任务ID", ""
    
    try:
        status = batch_manager.get_job_status(job_id)
        if not status:
            return "任务不存在", ""
        
        output = f"""## 任务状态

**任务ID**: {status['job_id']}
**名称**: {status['name']}
**状态**: {status['status']}
**进度**: {status['progress']*100:.1f}%

**统计**:
- 总任务: {status['total_tasks']}
- 已完成: {status['completed_tasks']}
- 失败: {status['failed_tasks']}

**时间**:
- 创建: {status['created_at']}
- 开始: {status.get('started_at', 'N/A')}
- 完成: {status.get('completed_at', 'N/A')}
"""
        
        # 获取详细结果
        results = batch_manager.get_job_results(job_id)
        results_json = json.dumps(results, ensure_ascii=False, indent=2)
        
        return output, results_json
    
    except Exception as e:
        return f"查询错误: {str(e)}", ""

def export_batch_results(job_id: str, format: str):
    """导出批量任务结果"""
    if not job_id:
        return "请输入任务ID"
    
    try:
        result = batch_manager.export_results(job_id, format.lower())
        
        if format == "XLSX":
            return f"✓ 结果已导出到: {result}"
        else:
            return result
    
    except Exception as e:
        return f"导出错误: {str(e)}"

# ==================== 人工审核功能 ====================

def get_review_statistics():
    """获取审核统计"""
    stats = review_manager.get_statistics()
    
    output = f"""## 审核统计

### 词条审核
- 待审核: {stats['terminology']['pending']}
- 已通过: {stats['terminology']['approved']}
- 已拒绝: {stats['terminology']['rejected']}
- 已修改: {stats['terminology']['modified']}

### 翻译审核
- 待审核: {stats['translation']['pending']}
- 已通过: {stats['translation']['approved']}
- 已拒绝: {stats['translation']['rejected']}
- 已修改: {stats['translation']['modified']}

### 总计
**待审核项**: {stats['total_pending']}
"""
    
    return output

def get_terminology_review_queue():
    """获取词条审核队列"""
    items = review_manager.get_terminology_review_queue(ReviewStatus.PENDING)
    
    if not items:
        return "暂无待审核词条", []
    
    output = f"## 待审核词条 ({len(items)} 个)\n\n"
    table_data = []
    
    for item in items[:10]:  # 显示前10个
        output += f"**{item.source_cn}** -> {item.proposed_en}\n"
        output += f"- 类型: {item.term_type}, 置信度: {item.confidence:.2f}\n"
        output += f"- ID: {item.item_id}\n\n"
        
        table_data.append([
            item.item_id,
            item.source_cn,
            item.proposed_en,
            item.term_type,
            f"{item.confidence:.2f}",
            item.context[:50] + "..." if len(item.context) > 50 else item.context
        ])
    
    return output, table_data

def review_terminology(item_id: str, reviewer: str, action: str,
                      final_text: str, comment: str):
    """审核词条"""
    if not item_id or not reviewer:
        return "请输入审核项ID和审核人"
    
    try:
        success = review_manager.review_terminology(
            item_id=item_id,
            reviewer=reviewer,
            action=action.lower(),
            final_en=final_text if action == "修改" else None,
            comment=comment
        )
        
        if success:
            return f"✓ 词条审核完成: {action}"
        else:
            return "✗ 审核失败，请检查ID"
    
    except Exception as e:
        return f"审核错误: {str(e)}"

def get_translation_review_queue():
    """获取翻译审核队列"""
    items = review_manager.get_translation_review_queue(ReviewStatus.PENDING)
    
    if not items:
        return "暂无待审核翻译", []
    
    output = f"## 待审核翻译 ({len(items)} 个)\n\n"
    table_data = []
    
    for item in items[:5]:  # 显示前5个
        output += f"**任务**: {item.job_id}\n"
        output += f"- 原文: {item.source_text[:100]}...\n"
        output += f"- 译文: {item.translated_text[:100]}...\n"
        output += f"- ID: {item.item_id}\n\n"
        
        table_data.append([
            item.item_id,
            item.job_id,
            item.source_text[:50] + "...",
            item.translated_text[:50] + "...",
            ", ".join(item.issues) if item.issues else "无"
        ])
    
    return output, table_data

def review_translation(item_id: str, reviewer: str, action: str,
                      final_text: str, comment: str):
    """审核翻译"""
    if not item_id or not reviewer:
        return "请输入审核项ID和审核人"
    
    try:
        success = review_manager.review_translation(
            item_id=item_id,
            reviewer=reviewer,
            action=action.lower(),
            final_text=final_text if action == "修改" else None,
            comment=comment
        )
        
        if success:
            return f"✓ 翻译审核完成: {action}"
        else:
            return "✗ 审核失败，请检查ID"
    
    except Exception as e:
        return f"审核错误: {str(e)}"

# ==================== Gradio界面 ====================

def create_enhanced_ui():
    """创建增强版界面"""
    
    with gr.Blocks(title="IVD Translation Agent Pro") as app:
        gr.Markdown("""
        # 🏥 IVD医疗器械说明书翻译系统 Pro
        
        集成PDF解析、批量翻译、人工审核的专业翻译平台
        """)
        
        with gr.Tabs():
            # ========== 单条翻译 ==========
            with gr.TabItem("📝 单条翻译"):
                with gr.Row():
                    with gr.Column(scale=2):
                        source_input = gr.Textbox(
                            label="待翻译文本（中文）",
                            placeholder="请输入IVD说明书内容...",
                            lines=15
                        )
                        
                        with gr.Row():
                            target_lang = gr.Dropdown(
                                choices=["en", "es", "fr", "de", "ja"],
                                value="en",
                                label="目标语言"
                            )
                            regulatory_region = gr.Dropdown(
                                choices=["CE", "FDA", "NMPA"],
                                value="CE",
                                label="法规区域"
                            )
                        
                        translate_btn = gr.Button("🚀 开始翻译", variant="primary")
                    
                    with gr.Column(scale=2):
                        report_output = gr.Markdown(label="翻译报告")
                        translation_output = gr.Textbox(
                            label="最终译文",
                            lines=10
                        )
                        json_output = gr.JSON(label="详细数据")
                
                # 导入原web_ui的翻译函数
                from web_ui import run_translation
                translate_btn.click(
                    fn=run_translation,
                    inputs=[source_input, target_lang, regulatory_region],
                    outputs=[report_output, translation_output, json_output]
                )
            
            # ========== PDF解析 ==========
            with gr.TabItem("📄 PDF解析"):
                with gr.Tabs():
                    with gr.TabItem("单文档解析"):
                        with gr.Row():
                            with gr.Column():
                                pdf_input = gr.File(
                                    label="上传PDF文件",
                                    file_types=[".pdf"]
                                )
                                lang_select = gr.Dropdown(
                                    choices=["auto", "zh", "en"],
                                    value="auto",
                                    label="文档语言"
                                )
                                parse_btn = gr.Button("🔍 解析文档", variant="primary")
                            
                            with gr.Column():
                                parse_output = gr.Markdown(label="解析结果")
                                parse_json = gr.Textbox(label="结构化数据", lines=10)
                        
                        parse_btn.click(
                            fn=parse_pdf_file,
                            inputs=[pdf_input, lang_select],
                            outputs=[parse_output, parse_json]
                        )
                    
                    with gr.TabItem("术语提取"):
                        gr.Markdown("上传中英文对照的PDF文档，自动提取术语")
                        
                        with gr.Row():
                            cn_pdf = gr.File(label="中文PDF", file_types=[".pdf"])
                            en_pdf = gr.File(label="英文PDF", file_types=[".pdf"])
                        
                        extract_btn = gr.Button("📥 提取术语", variant="primary")
                        extract_output = gr.Markdown(label="提取结果")
                        
                        extract_btn.click(
                            fn=extract_terms_from_pdf,
                            inputs=[cn_pdf, en_pdf],
                            outputs=extract_output
                        )
            
            # ========== 批量翻译 ==========
            with gr.TabItem("📦 批量翻译"):
                with gr.Tabs():
                    with gr.TabItem("创建任务"):
                        with gr.Row():
                            with gr.Column():
                                batch_name = gr.Textbox(label="任务名称", placeholder="输入任务名称...")
                                batch_desc = gr.Textbox(label="任务描述", lines=2)
                                batch_texts = gr.Textbox(
                                    label="待翻译文本",
                                    placeholder="用 --- 分隔多个文本...",
                                    lines=10
                                )
                            
                            with gr.Column():
                                batch_lang = gr.Dropdown(
                                    choices=["en", "es", "fr", "de", "ja"],
                                    value="en",
                                    label="目标语言"
                                )
                                batch_regulatory = gr.Dropdown(
                                    choices=["CE", "FDA", "NMPA"],
                                    value="CE",
                                    label="法规区域"
                                )
                                batch_priority = gr.Dropdown(
                                    choices=["普通", "高", "紧急", "低"],
                                    value="普通",
                                    label="优先级"
                                )
                                create_batch_btn = gr.Button("➕ 创建任务", variant="primary")
                                batch_create_result = gr.Textbox(label="创建结果")
                                batch_id_output = gr.Textbox(label="任务ID")
                        
                        create_batch_btn.click(
                            fn=create_batch_job,
                            inputs=[batch_name, batch_desc, batch_texts, batch_lang, batch_regulatory, batch_priority],
                            outputs=[batch_create_result, batch_id_output]
                        )
                    
                    with gr.TabItem("任务管理"):
                        with gr.Row():
                            manage_job_id = gr.Textbox(label="任务ID")
                            with gr.Column():
                                start_btn = gr.Button("▶️ 启动任务")
                                status_btn = gr.Button("📊 查看状态")
                        
                        batch_status_output = gr.Markdown(label="任务状态")
                        batch_results_json = gr.JSON(label="详细结果")
                        
                        start_btn.click(
                            fn=start_batch_job,
                            inputs=manage_job_id,
                            outputs=batch_create_result
                        )
                        
                        status_btn.click(
                            fn=get_batch_status,
                            inputs=manage_job_id,
                            outputs=[batch_status_output, batch_results_json]
                        )
                    
                    with gr.TabItem("结果导出"):
                        export_job_id = gr.Textbox(label="任务ID")
                        export_format = gr.Dropdown(
                            choices=["JSON", "CSV", "XLSX"],
                            value="JSON",
                            label="导出格式"
                        )
                        export_btn = gr.Button("📥 导出结果", variant="primary")
                        export_output = gr.Textbox(label="导出结果", lines=20)
                        
                        export_btn.click(
                            fn=export_batch_results,
                            inputs=[export_job_id, export_format],
                            outputs=export_output
                        )
            
            # ========== 人工审核 ==========
            with gr.TabItem("✅ 人工审核"):
                with gr.Tabs():
                    with gr.TabItem("审核统计"):
                        refresh_stats_btn = gr.Button("🔄 刷新统计")
                        stats_output = gr.Markdown(label="统计信息")
                        
                        refresh_stats_btn.click(
                            fn=get_review_statistics,
                            outputs=stats_output
                        )
                        
                        # 初始加载
                        app.load(fn=get_review_statistics, outputs=stats_output)
                    
                    with gr.TabItem("词条审核"):
                        with gr.Row():
                            with gr.Column():
                                refresh_term_btn = gr.Button("🔄 刷新队列")
                                term_queue_output = gr.Markdown(label="待审核词条")
                                term_queue_table = gr.Dataframe(
                                    headers=["ID", "中文", "英文", "类型", "置信度", "上下文"],
                                    label="词条列表"
                                )
                            
                            with gr.Column():
                                term_item_id = gr.Textbox(label="审核项ID")
                                term_reviewer = gr.Textbox(label="审核人")
                                term_action = gr.Dropdown(
                                    choices=["通过", "拒绝", "修改"],
                                    label="审核操作"
                                )
                                term_final = gr.Textbox(label="修改后的译文（如选择修改）")
                                term_comment = gr.Textbox(label="审核意见", lines=3)
                                term_review_btn = gr.Button("✓ 提交审核", variant="primary")
                                term_review_result = gr.Textbox(label="审核结果")
                        
                        refresh_term_btn.click(
                            fn=get_terminology_review_queue,
                            outputs=[term_queue_output, term_queue_table]
                        )
                        
                        term_review_btn.click(
                            fn=review_terminology,
                            inputs=[term_item_id, term_reviewer, term_action, term_final, term_comment],
                            outputs=term_review_result
                        )
                    
                    with gr.TabItem("翻译审核"):
                        with gr.Row():
                            with gr.Column():
                                refresh_trans_btn = gr.Button("🔄 刷新队列")
                                trans_queue_output = gr.Markdown(label="待审核翻译")
                                trans_queue_table = gr.Dataframe(
                                    headers=["ID", "任务ID", "原文", "译文", "问题"],
                                    label="翻译列表"
                                )
                            
                            with gr.Column():
                                trans_item_id = gr.Textbox(label="审核项ID")
                                trans_reviewer = gr.Textbox(label="审核人")
                                trans_action = gr.Dropdown(
                                    choices=["通过", "拒绝", "修改"],
                                    label="审核操作"
                                )
                                trans_final = gr.Textbox(label="修改后的译文（如选择修改）", lines=5)
                                trans_comment = gr.Textbox(label="审核意见", lines=3)
                                trans_review_btn = gr.Button("✓ 提交审核", variant="primary")
                                trans_review_result = gr.Textbox(label="审核结果")
                        
                        refresh_trans_btn.click(
                            fn=get_translation_review_queue,
                            outputs=[trans_queue_output, trans_queue_table]
                        )
                        
                        trans_review_btn.click(
                            fn=review_translation,
                            inputs=[trans_item_id, trans_reviewer, trans_action, trans_final, trans_comment],
                            outputs=trans_review_result
                        )
            
            # ========== 词条库管理 ==========
            with gr.TabItem("📚 词条库"):
                # 导入原web_ui的词条库功能
                gr.Markdown("词条库管理功能")
                
                with gr.Row():
                    refresh_db_btn = gr.Button("🔄 刷新")
                    db_stats = gr.Textbox(label="词条统计")
                
                def get_db_stats():
                    total = len(db.get_all_terms())
                    verified = len([t for t in db.get_all_terms() if t.verified])
                    return f"总词条: {total} | 已确认: {verified}"
                
                refresh_db_btn.click(fn=get_db_stats, outputs=db_stats)
                app.load(fn=get_db_stats, outputs=db_stats)
    
    return app

# ==================== 启动 ====================

def main():
    """主入口"""
    print("=" * 60)
    print("IVD Translation Agent Pro - Web界面")
    print("=" * 60)
    print(f"词条库: {len(db.get_all_terms())} 条术语")
    print(f"待审核词条: {review_manager.get_statistics()['terminology']['pending']}")
    print(f"待审核翻译: {review_manager.get_statistics()['translation']['pending']}")
    print("=" * 60)
    
    app = create_enhanced_ui()
    app.launch(
        server_name="0.0.0.0",
        server_port=7860,
        share=False,
        show_error=True
    )

if __name__ == "__main__":
    main()
